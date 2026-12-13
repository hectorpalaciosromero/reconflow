"""Explicit projection. Never serialize an Invoice, token, raw log or attachment for a model."""
from decimal import Decimal
from typing import Literal
from uuid import UUID

from pydantic import BaseModel, ConfigDict, Field
from sqlalchemy import select
from sqlalchemy.orm import Session, selectinload

from app.config import Settings
from app.errors import NotFoundError, StateConflictError
from app.models import Invoice, PurchaseOrder
from app.schemas import LineMatchDetail
from app.services.allocations import allocated, recorded_tax
from app.services.hmac_tokens import required_role_for_amount
from app.services.reconciliation import _aggregate_received_quantities


class Receipt(BaseModel):
    number: str
    quantities: dict[str, Decimal]


class CaseLine(BaseModel):
    sku: str
    allocated_elsewhere: Decimal = Decimal(0)
    ordered: Decimal
    received: Decimal
    billed: Decimal
    pending: Decimal
    unit_price: Decimal
    flags: list[str]


class CaseFile(BaseModel):
    id: UUID
    invoice: str
    order: str
    status: str
    currency: str
    order_currency: str
    total: Decimal
    order_total: Decimal
    limit: Decimal
    required_role: str | None
    lines: list[CaseLine]
    receipts: list[Receipt]
    flags: list[str]
    history: list[dict[str, str]]
    receipts_changed: bool


class Note(BaseModel):
    model_config = ConfigDict(extra="forbid", str_strip_whitespace=True)
    author: Literal["supplier", "warehouse", "purchasing"]
    text: str = Field(min_length=1, max_length=1200)
    order: str = Field(min_length=1, max_length=64)
    sku: str = Field(min_length=1, max_length=64)


class Investigation(BaseModel):
    model_config = ConfigDict(extra="forbid")
    notes: list[Note] = Field(default_factory=list, max_length=6)
    use_ai: bool = False


def load_case(db: Session, invoice_id: UUID, settings: Settings) -> CaseFile:
    inv = db.scalar(select(Invoice).options(selectinload(Invoice.audit_entries))
                    .where(Invoice.id == invoice_id))
    if inv is None:
        raise NotFoundError("Invoice", str(invoice_id))
    match = inv.match_breakdown or {}
    if not match.get("lines") or inv.computed_total is None or inv.status in {"INGESTED", "FAILED"}:
        raise StateConflictError("A successful three-way match is required before investigation.")
    order = db.scalar(select(PurchaseOrder).options(selectinload(PurchaseOrder.receipts))
                      .where(PurchaseOrder.po_number == inv.po_number))
    if order is None:
        raise NotFoundError("PurchaseOrder", inv.po_number or "")
    received = _aggregate_received_quantities(order.receipts)
    balance = allocated(db, order.po_number, inv.id)
    used = balance.quantities
    lines: list[CaseLine] = []
    changed = False
    seen: set[str] = set()
    for raw in match["lines"]:
        item = LineMatchDetail.model_validate(raw)
        if item.sku in seen:
            raise StateConflictError("Legacy split lines require a fresh reconciliation.")
        seen.add(item.sku)
        consumed = used.get(item.sku, Decimal(0))
        qty = max(Decimal(0), received.get(item.sku, Decimal(0)) - consumed)
        changed |= qty != item.received_qty
        flags = [code for code in item.discrepancies if code != "QTY_EXCEEDS_GOODS_RECEIPT"]
        lines.append(CaseLine(
            sku=item.sku, ordered=item.po_qty, billed=item.billed_qty, received=qty,
            allocated_elsewhere=consumed,
            pending=max(Decimal(0), item.billed_qty - qty), unit_price=item.billed_unit_price,
            flags=flags,
        ))
    limit = Decimal(str(match.get("effective_auto_limit",
                                  min(settings.auto_approve_max_amount, order.auto_approve_limit))))
    # Match-level messages can include tax IDs. Only expose allowlisted codes.
    flags = [code.partition(":")[0] for code in match["discrepancies"]
             if code.partition(":")[0] in {"SUPPLIER_TAX_MISMATCH", "CURRENCY_MISMATCH"}]
    if inv.status == "NEEDS_REVIEW" and inv.currency == order.currency.upper():
        flags.extend(balance.conflicts(order, inv.computed_total, recorded_tax(inv.extracted_payload)))
    if "effective_auto_limit" not in match:
        # Older matches only recorded the exact threshold when the amount exceeded it.
        for code in match["discrepancies"]:
            if code.startswith("AMOUNT_ABOVE_AUTO_LIMIT: ") and " > " in code:
                limit = Decimal(code.rsplit(" > ", 1)[1])
                break
    history = [{"stage": e.stage, "action": e.action, "at": e.created_at.isoformat()}
               for e in inv.audit_entries]
    return CaseFile(
        id=inv.id, invoice=inv.invoice_number or str(inv.id), order=order.po_number,
        status=inv.status, currency=inv.currency or order.currency, total=inv.computed_total,
        order_currency=match.get("order_currency", order.currency.upper()),
        order_total=Decimal(match["expected_total"]), limit=limit, flags=flags,
        required_role=required_role_for_amount(inv.computed_total)[0]
        if inv.status == "NEEDS_REVIEW" else None,
        receipts=[Receipt(number=r.receipt_number, quantities=_aggregate_received_quantities([r]))
                  for r in sorted(order.receipts, key=lambda r: r.receipt_number)],
        lines=lines, history=history, receipts_changed=changed,
    )
