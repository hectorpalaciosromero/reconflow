"""Serialize business identity and receipt allocation in the reconciliation transaction."""
from collections import defaultdict
from decimal import Decimal
from hashlib import sha256
from uuid import UUID

from sqlalchemy import func, select, text, update
from sqlalchemy.orm import Session

from app.errors import NotFoundError, StateConflictError
from app.models import Invoice, PurchaseOrder

APPROVED = ("AUTO_APPROVED", "APPROVED_EXCEPTION")


def lock_invoice(db: Session, invoice_id: UUID) -> Invoice:
    # SQLite lacks FOR UPDATE. Acquire its writer lock before reading any balance.
    if db.get_bind().dialect.name == "sqlite":
        db.execute(update(Invoice).where(Invoice.id == invoice_id).values(id=Invoice.id, updated_at=Invoice.updated_at))
    invoice = db.get(Invoice, invoice_id, with_for_update=True, populate_existing=True)
    if invoice is None:
        raise NotFoundError("Invoice", str(invoice_id))
    return invoice


def lock_order(db: Session, number: str) -> PurchaseOrder:
    order = db.scalar(select(PurchaseOrder).where(PurchaseOrder.po_number == number)
                      .with_for_update().execution_options(populate_existing=True))
    if order is None:
        raise NotFoundError("PurchaseOrder", number)
    return order


def check_identity(db: Session, invoice_id: UUID, supplier: str, number: str) -> None:
    # The same invoice may be presented under two orders. Lock the business identity first.
    supplier, number = supplier.strip().upper(), number.strip().upper()
    if not supplier or not number:
        raise StateConflictError("Supplier and invoice number are required.")
    if db.get_bind().dialect.name == "postgresql":
        digest = sha256(f"{supplier}|{number}".encode()).digest()
        db.execute(text("SELECT pg_advisory_xact_lock(:key)"),
                   {"key": int.from_bytes(digest[:8], "big", signed=True)})
    prior = db.scalar(select(Invoice.id).where(
        Invoice.id != invoice_id,
        Invoice.status.in_((*APPROVED, "NEEDS_REVIEW")),
        func.upper(func.trim(Invoice.supplier_tax_id)) == supplier,
        func.upper(func.trim(Invoice.invoice_number)) == number,
    ).limit(1))
    if prior:
        raise StateConflictError("This supplier invoice is already approved or awaiting review.")


def allocated(db: Session, order: str, exclude: UUID) -> dict[str, Decimal]:
    """Approved invoice lines are the ledger, including invoices from earlier releases."""
    quantities: dict[str, Decimal] = defaultdict(Decimal)
    for match in db.scalars(select(Invoice.match_breakdown).where(
            Invoice.po_number == order, Invoice.id != exclude, Invoice.status.in_(APPROVED))):
        if not match or not match.get("lines"):
            raise StateConflictError("An earlier approval needs a manual quantity check.")
        for row in match["lines"]:
            quantities[row["sku"]] += Decimal(str(row["billed_qty"]))
    return dict(quantities)
