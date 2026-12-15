from datetime import datetime, timezone
from time import time
import uuid

from fastapi import APIRouter, Depends, HTTPException
from sqlalchemy import select, update
from sqlalchemy.orm import Session

from app.access import Actor, operator
from app.config import Settings, get_settings
from app.database import get_db
from app.errors import NotFoundError, StateConflictError
from app.models import DeadLetterEvent, Invoice
from app.schemas import DLQCreateRequest, DLQEventOut
from app.services.allocations import lock_invoice
from app.services.incidents import report_failure
from app.services.n8n_dispatcher import dispatch_to_n8n
from app.services.reconciliation import record_audit

router = APIRouter(prefix="/api/v1/dlq", tags=["Dead Letter Queue"])


@router.get("", response_model=list[DLQEventOut], dependencies=[Depends(operator)])
def list_dlq_events(db: Session = Depends(get_db)) -> list[DeadLetterEvent]:
    return list(db.scalars(select(DeadLetterEvent).order_by(DeadLetterEvent.created_at.desc())))


@router.post("", response_model=DLQEventOut, status_code=201)
def record_dlq_event(payload: DLQCreateRequest, db: Session = Depends(get_db)) -> DeadLetterEvent:
    execution = str(payload.raw_payload.get("execution_id") or "")[:100]
    if payload.invoice_id:
        invoice = lock_invoice(db, payload.invoice_id)
        if invoice.status not in {"INGESTED", "FAILED"}:
            raise StateConflictError("Invoice already processed.")
        event = report_failure(db, invoice, message=payload.error_message, retryable=True,
                               node=payload.failed_node, workflow=payload.workflow_name,
                               execution_id=execution)
    else:
        # Infrastructure incidents without a document require operator investigation.
        event = DeadLetterEvent(
            correlation_id=payload.correlation_id, workflow_name=payload.workflow_name,
            failed_node=payload.failed_node, error_message=payload.error_message,
            raw_payload={"execution_id": execution, "retryable": False},
        )
        db.add(event)
    db.commit()
    db.refresh(event)
    return event


@router.post("/{event_id}/replay", response_model=DLQEventOut)
async def replay_dlq_event(event_id: uuid.UUID, actor: Actor = Depends(operator),
                           db: Session = Depends(get_db),
                           settings: Settings = Depends(get_settings)) -> DeadLetterEvent:
    if db.get_bind().dialect.name == "sqlite":
        db.execute(update(DeadLetterEvent).where(DeadLetterEvent.id == event_id).values(id=DeadLetterEvent.id))
    event = db.get(DeadLetterEvent, event_id, with_for_update=True, populate_existing=True)
    if event is None:
        raise NotFoundError("DeadLetterEvent", str(event_id))
    if event.resolved_at or not event.invoice_id or event.raw_payload.get("retryable") is not True:
        raise StateConflictError("Review the incident and correct the document before retrying.")
    if event.raw_payload.get("lease_until", 0) > time():
        raise StateConflictError("A retry is in progress.")
    if not settings.n8n_webhook_base_url.strip():
        raise HTTPException(503, "Configure n8n to retry this incident.")
    invoice = db.get(Invoice, event.invoice_id)
    if invoice is None or invoice.status not in {"INGESTED", "FAILED"}:
        raise StateConflictError("No unprocessed invoice for this event.")
    invoice_id = invoice.id
    correlation = invoice.correlation_id
    event.replay_count += 1
    event.raw_payload = {**event.raw_payload, "lease_until": int(time()) + 120}
    payload = {"invoice_id": str(invoice_id), "correlation_id": correlation,
               "storage_uri": invoice.storage_uri, "file_hash": invoice.file_hash,
               "filename": invoice.filename, "content_type": invoice.content_type}
    # Release the lock before n8n calls back into FastAPI.
    db.commit()
    dispatched = await dispatch_to_n8n(settings=settings, payload=payload, correlation_id=correlation)
    current = lock_invoice(db, invoice_id)
    event = db.get(DeadLetterEvent, event_id, with_for_update=True, populate_existing=True)
    event.raw_payload = {k: v for k, v in event.raw_payload.items() if k != "lease_until"}
    if current.status in {"AUTO_APPROVED", "NEEDS_REVIEW", "APPROVED_EXCEPTION", "REJECTED"}:
        event.resolved_at = event.resolved_at or datetime.now(timezone.utc)
    record_audit(db, invoice_id=invoice_id, stage="DLQ", actor=actor.name,
                 action="DLQ_REPLAY_TRIGGERED", correlation_id=correlation,
                 details={"dlq_event_id": str(event.id), "replay_count": event.replay_count,
                          "n8n_dispatched": dispatched, "resolved": bool(event.resolved_at)})
    db.commit()
    db.refresh(event)
    return event
