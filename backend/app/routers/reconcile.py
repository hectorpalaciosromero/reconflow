import uuid

from fastapi import APIRouter, Body, Depends
from sqlalchemy.orm import Session

from app.config import Settings, get_settings
from app.database import get_db
from app.deps import get_extractor, get_storage
from app.errors import DomainError, NotFoundError
from app.models import Invoice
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
    invoice = db.get(Invoice, invoice_id)
    if invoice is None:
        raise NotFoundError("Invoice", str(invoice_id))

    try:
        if structured_override is not None:
            payload = structured_override
        else:
            raw_bytes = storage.get_object(invoice.storage_uri)
            if _is_xml_document(invoice, raw_bytes):
                payload = parse_ubl_invoice(raw_bytes)
            else:
                payload = await extractor.extract_from_binary(raw_bytes, invoice.content_type)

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
        invoice.status = "FAILED"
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
