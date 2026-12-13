from datetime import datetime, timezone
import uuid

from fastapi import APIRouter, Depends
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.access import operator
from app.config import Settings, get_settings
from app.database import get_db
from app.errors import NotFoundError
from app.models import DeadLetterEvent
from app.schemas import DLQCreateRequest, DLQEventOut
from app.services.n8n_dispatcher import dispatch_to_n8n
from app.services.reconciliation import record_audit

router = APIRouter(prefix="/api/v1/dlq", tags=["Dead Letter Queue"])


@router.get("", response_model=list[DLQEventOut], dependencies=[Depends(operator)])
def list_dlq_events(db: Session = Depends(get_db)) -> list[DeadLetterEvent]:
    return list(db.scalars(select(DeadLetterEvent).order_by(DeadLetterEvent.created_at.desc())))


@router.post("", response_model=DLQEventOut, status_code=201)
def record_dlq_event(
    payload: DLQCreateRequest,
    db: Session = Depends(get_db),
) -> DeadLetterEvent:
    event = DeadLetterEvent(
        invoice_id=payload.invoice_id,
        correlation_id=payload.correlation_id,
        workflow_name=payload.workflow_name,
        failed_node=payload.failed_node,
        error_message=payload.error_message,
        raw_payload=payload.raw_payload,
    )
    db.add(event)
    if payload.invoice_id is not None:
        record_audit(
            db,
            invoice_id=payload.invoice_id,
            stage="DLQ",
            actor="SYSTEM:N8N_ERROR_TRIGGER",
            action="SENT_TO_DLQ",
            details={
                "workflow_name": payload.workflow_name,
                "failed_node": payload.failed_node,
                "error_message": payload.error_message,
            },
            correlation_id=payload.correlation_id,
        )
    db.commit()
    db.refresh(event)
    return event


@router.post("/{event_id}/replay", response_model=DLQEventOut, dependencies=[Depends(operator)])
async def replay_dlq_event(
    event_id: uuid.UUID,
    db: Session = Depends(get_db),
    settings: Settings = Depends(get_settings),
) -> DLQEventOut:
    event = db.get(DeadLetterEvent, event_id)
    if event is None:
        raise NotFoundError("DeadLetterEvent", str(event_id))

    event.replay_count += 1
    dispatched = await dispatch_to_n8n(
        settings=settings,
        payload={
            "dlq_event_id": str(event.id),
            "replay_count": event.replay_count,
            "correlation_id": event.correlation_id,
            **event.raw_payload,
        },
        correlation_id=event.correlation_id,
    )
    if dispatched or not settings.n8n_webhook_base_url.strip():
        event.resolved_at = datetime.now(timezone.utc)

    if event.invoice_id is not None:
        record_audit(
            db,
            invoice_id=event.invoice_id,
            stage="DLQ",
            actor="OPERATOR:CONSOLE",
            action="DLQ_REPLAY_TRIGGERED",
            details={
                "dlq_event_id": str(event.id),
                "replay_count": event.replay_count,
                "n8n_dispatched": dispatched,
            },
            correlation_id=event.correlation_id,
        )

    db.commit()
    db.refresh(event)
    return event
