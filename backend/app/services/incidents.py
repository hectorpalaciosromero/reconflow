"""Record one open processing incident under the same invoice lock as reconciliation."""
from datetime import datetime, timezone

from sqlalchemy import select
from sqlalchemy.orm import Session

from app.models import DeadLetterEvent, Invoice, ReconciliationAudit


def open_incident(db: Session, invoice: Invoice) -> DeadLetterEvent | None:
    return db.scalar(select(DeadLetterEvent).where(
        DeadLetterEvent.invoice_id == invoice.id, DeadLetterEvent.resolved_at.is_(None),
    ).order_by(DeadLetterEvent.created_at.desc()).limit(1))


def report_failure(db: Session, invoice: Invoice, *, message: str, retryable: bool,
                   node: str, workflow: str = "02-three-way-match-notify",
                   execution_id: str | None = None) -> DeadLetterEvent:
    event = open_incident(db, invoice)
    if event is None:
        event = DeadLetterEvent(
            invoice_id=invoice.id, correlation_id=invoice.correlation_id, workflow_name=workflow,
            failed_node=node, error_message=message,
            raw_payload={"invoice_id": str(invoice.id), "retryable": retryable},
        )
        db.add(event)
        db.add(ReconciliationAudit(
            invoice_id=invoice.id, stage="DLQ", actor="SYSTEM:RECONFLOW", action="SENT_TO_DLQ",
            details={"workflow_name": workflow, "failed_node": node, "retryable": retryable},
            correlation_id=invoice.correlation_id,
        ))
    elif not retryable:
        # A precise business error wins over the transport failure seen by the parent workflow.
        event.error_message = message
        event.failed_node = node
        event.raw_payload = {**event.raw_payload, "retryable": False}
    if execution_id:
        event.raw_payload = {**event.raw_payload, "execution_id": execution_id[:100]}
    return event


def close_incident(db: Session, invoice: Invoice) -> None:
    event = open_incident(db, invoice)
    if event:
        event.resolved_at = datetime.now(timezone.utc)
        event.raw_payload = {k: v for k, v in event.raw_payload.items() if k != "lease_until"}
