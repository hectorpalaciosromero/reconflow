import uuid

from fastapi import APIRouter, Body, Depends, HTTPException
from sqlalchemy.orm import Session

from app.config import Settings, get_settings
from app.database import get_db
from app.deps import get_extractor, get_storage
from app.errors import DomainError, NotFoundError, StateConflictError
from app.models import Invoice
from app.services.allocations import lock_invoice
from app.services.incidents import report_failure
from app.ports.storage import StoragePort
from app.schemas import ExtractedInvoicePayload, ReconcileResult
from app.services.gemini_extractor import DocumentExtractorPort
from app.services.reconciliation import reconcile_invoice, record_audit
from app.services.xml_parser import parse_ubl_invoice

router = APIRouter(prefix="/api/v1", tags=["Reconciliation"])


def _is_xml_document(invoice: Invoice, raw_bytes: bytes) -> bool:
    if invoice.filename.lower().endswith(".xml"):
        return True
    if "xml" in invoice.content_type.lower():
        return True
    return raw_bytes.lstrip().startswith(b"<")


@router.post("/reconcile/{invoice_id}", response_model=ReconcileResult)
async def run_reconciliation(
    invoice_id: uuid.UUID,
    structured_override: ExtractedInvoicePayload | None = Body(default=None),
    db: Session = Depends(get_db),
    storage: StoragePort = Depends(get_storage),
    extractor: DocumentExtractorPort = Depends(get_extractor),
    settings: Settings = Depends(get_settings),
) -> ReconcileResult:
    if structured_override is not None and not settings.local_demo:
        raise HTTPException(403, "Structured demo inputs are disabled for authenticated deployments")
    invoice = db.get(Invoice, invoice_id)
    if invoice is None:
        raise NotFoundError("Invoice", str(invoice_id))
    if invoice.status not in {"INGESTED", "FAILED"}:
        raise StateConflictError("This invoice has already been matched.")

    try:
        if structured_override is not None:
            payload = structured_override
        else:
            raw_bytes = storage.get_object(invoice.storage_uri)
            if _is_xml_document(invoice, raw_bytes):
                payload = parse_ubl_invoice(raw_bytes)
            else:
                content_type = invoice.content_type
                db.rollback()
                payload = await extractor.extract_from_binary(raw_bytes, content_type)

        invoice = lock_invoice(db, invoice_id)
        if invoice.status not in {"INGESTED", "FAILED"}:
            raise StateConflictError("This invoice has already been matched.")
        record_audit(
            db,
            invoice_id=invoice.id,
            stage="EXTRACTION",
            actor=f"SYSTEM:{payload.extraction_source}",
            action="PAYLOAD_EXTRACTED",
            details={
                "extraction_source": payload.extraction_source,
                "po_number": payload.po_number,
                "reported_total": str(payload.total_amount),
            },
            correlation_id=invoice.correlation_id,
        )
        return reconcile_invoice(db, invoice=invoice, payload=payload, settings=settings)
    except DomainError as exc:
        invoice = lock_invoice(db, invoice_id)
        if invoice.status not in {"INGESTED", "FAILED"}:
            db.rollback()
            raise
        invoice.status = "FAILED"
        report_failure(db, invoice, message=exc.detail, retryable=exc.status_code >= 500,
                       node="FastAPI 3-Way Reconcile")
        record_audit(
            db,
            invoice_id=invoice.id,
            stage="VALIDATION",
            actor="SYSTEM:RECON_ENGINE",
            action="RECONCILIATION_FAILED",
            details={"error_type": exc.error_type, "detail": exc.detail},
            correlation_id=invoice.correlation_id,
        )
        db.commit()
        raise
