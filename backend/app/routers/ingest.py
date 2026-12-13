import hashlib
from pathlib import Path
import uuid

from fastapi import APIRouter, Depends, File, Form, UploadFile
from sqlalchemy import select
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session

from app.config import Settings, get_settings
from app.database import get_db
from app.deps import get_dedup, get_storage
from app.errors import DomainError, DuplicateInvoiceError
from app.logging_config import correlation_id_var
from app.models import Invoice
from app.ports.dedup import DedupPort
from app.ports.storage import StoragePort
from app.schemas import IngestResponse
from app.services.n8n_dispatcher import dispatch_to_n8n
from app.services.allocations import lock_invoice
from app.services.incidents import report_failure
from app.services.reconciliation import record_audit

router = APIRouter(prefix="/api/v1", tags=["Ingestion"])

MAX_UPLOAD_BYTES = 10 * 1024 * 1024  # 10 MB


@router.post("/ingest", response_model=IngestResponse, status_code=201)
async def ingest_document(
    file: UploadFile = File(...),
    dispatch_workflow: bool = Form(default=True),
    db: Session = Depends(get_db),
    storage: StoragePort = Depends(get_storage),
    dedup: DedupPort = Depends(get_dedup),
    settings: Settings = Depends(get_settings),
) -> IngestResponse:
    content = await file.read(MAX_UPLOAD_BYTES + 1)
    if not content:
        raise DomainError(
            status_code=400,
            error_type="https://reconflow.dev/errors/empty-file",
            title="Empty File Uploaded",
            detail="Uploaded invoice document is empty.",
        )
    if len(content) > MAX_UPLOAD_BYTES:
        raise DomainError(
            status_code=413,
            error_type="https://reconflow.dev/errors/payload-too-large",
            title="File Size Limit Exceeded",
            detail=f"Maximum upload size is {MAX_UPLOAD_BYTES} bytes.",
        )

    file_hash = hashlib.sha256(content).hexdigest()
    correlation_id = correlation_id_var.get()

    existing = db.scalar(select(Invoice).where(Invoice.file_hash == file_hash))
    if existing is not None:
        raise DuplicateInvoiceError(file_hash=file_hash, existing_invoice_id=str(existing.id))

    if not dedup.acquire_hash_lock(file_hash):
        raise DuplicateInvoiceError(file_hash=file_hash, existing_invoice_id="in-flight")

    safe_name = Path(file.filename or "invoice.bin").name
    content_type = file.content_type or "application/octet-stream"
    storage_key = f"invoices/{file_hash}/{safe_name}"

    try:
        storage_uri = storage.put_object(storage_key, content, content_type)
        invoice = Invoice(
            id=uuid.uuid4(),
            file_hash=file_hash,
            filename=safe_name,
            content_type=content_type,
            storage_uri=storage_uri,
            status="INGESTED",
            correlation_id=correlation_id,
        )
        db.add(invoice)
        db.flush()
        record_audit(
            db,
            invoice_id=invoice.id,
            stage="INGESTION",
            actor="SYSTEM:INGEST_GATEWAY",
            action="CLAIM_CHECK_STORED",
            details={
                "file_hash": file_hash,
                "storage_uri": storage_uri,
                "size_bytes": len(content),
                "content_type": content_type,
            },
            correlation_id=correlation_id,
        )
        db.commit()
    except IntegrityError as exc:
        db.rollback()
        dedup.release_hash_lock(file_hash)
        existing_after = db.scalar(select(Invoice).where(Invoice.file_hash == file_hash))
        raise DuplicateInvoiceError(
            file_hash=file_hash,
            existing_invoice_id=str(existing_after.id) if existing_after else "unknown",
        ) from exc
    except Exception:
        db.rollback()
        dedup.release_hash_lock(file_hash)
        raise

    n8n_dispatched = False
    if dispatch_workflow and settings.n8n_webhook_base_url.strip():
        uid = invoice.id
        # Do not keep a connection checked out while the worker calls back into this API.
        db.expunge(invoice)
        db.rollback()
        n8n_dispatched = await dispatch_to_n8n(
            settings=settings,
            payload={
                "invoice_id": str(invoice.id),
                "file_hash": file_hash,
                "storage_uri": storage_uri,
                "filename": safe_name,
                "content_type": content_type,
                "correlation_id": correlation_id,
            },
            correlation_id=correlation_id,
        )

        invoice = lock_invoice(db, uid)
        if not n8n_dispatched and invoice.status in {"INGESTED", "FAILED"}:
            report_failure(db, invoice, message="Workflow dispatch failed. Check n8n connectivity.",
                           retryable=True, workflow="01-invoice-ingestion", node="Dispatch")
            db.commit()
            db.refresh(invoice)

    return IngestResponse(
        invoice_id=invoice.id,
        file_hash=file_hash,
        storage_uri=storage_uri,
        status=invoice.status,
        correlation_id=correlation_id,
        n8n_dispatched=n8n_dispatched,
        workflow_configured=bool(settings.n8n_webhook_base_url.strip()),
    )
