"""Serialize business identity and receipt allocation in the reconciliation transaction."""
from collections import defaultdict
from dataclasses import dataclass, field
from decimal import Decimal, ROUND_HALF_UP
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


@dataclass
class Allocation:
    quantities: dict[str, Decimal] = field(default_factory=lambda: defaultdict(Decimal))
    total: Decimal = Decimal(0)
    tax: Decimal = Decimal(0)

    def conflicts(self, order: PurchaseOrder, total: Decimal, tax: Decimal) -> list[str]:
        flags = []
        if self.total + total > order.total_amount:
            flags.append("TOTAL_EXCEEDS_ORDER_BALANCE")
        if self.tax + tax.quantize(Decimal("0.01"), rounding=ROUND_HALF_UP) > order.tax_amount:
            flags.append("TAX_EXCEEDS_ORDER_BALANCE")
        return flags


def recorded_tax(payload: dict | None) -> Decimal:
    if not payload or payload.get("tax_amount") is None:
        raise StateConflictError("Check the tax amount on an earlier invoice before continuing.")
    return Decimal(str(payload["tax_amount"])).quantize(Decimal("0.01"), rounding=ROUND_HALF_UP)


def allocated(db: Session, order: str, exclude: UUID) -> Allocation:
    """Approved invoice lines are the ledger, including invoices from earlier releases."""
    used = Allocation()
    rows = db.execute(select(Invoice.match_breakdown, Invoice.computed_total, Invoice.extracted_payload)
                      .where(Invoice.po_number == order, Invoice.id != exclude, Invoice.status.in_(APPROVED)))
    for match, total, payload in rows:
        if not match or not match.get("lines") or total is None:
            raise StateConflictError("An earlier approval needs a manual balance check.")
        used.total += total
        used.tax += recorded_tax(payload)
        for row in match["lines"]:
            used.quantities[row["sku"]] += Decimal(str(row["billed_qty"]))
    return used
