"""Warehouse postings are explicit operator actions outside the read-only Copilot."""
from decimal import Decimal
from uuid import UUID

from fastapi import APIRouter, Depends, HTTPException
from pydantic import BaseModel, ConfigDict, Field
from sqlalchemy import select
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session

from app.access import Actor, reviewer
from app.database import get_db
from app.errors import StateConflictError
from app.models import GoodsReceipt
from app.services.allocations import allocated, lock_invoice, lock_order
from app.services.reconciliation import _aggregate_received_quantities, _index_po_items, record_audit

router = APIRouter(prefix="/api/v1/invoices", tags=["Warehouse"])


class Posting(BaseModel):
    model_config = ConfigDict(extra="forbid", str_strip_whitespace=True)
    number: str = Field(min_length=1, max_length=64)
    warehouse: str = Field(min_length=1, max_length=80)
    sku: str = Field(min_length=1, max_length=64)
    quantity: Decimal = Field(gt=0, max_digits=15, decimal_places=4)


@router.post("/{invoice_id}/receipts", status_code=201)
def post_receipt(invoice_id: UUID, posting: Posting, actor: Actor = Depends(reviewer),
                 db: Session = Depends(get_db)) -> dict[str, str]:
    if actor.user and not actor.user.can_receive:
        raise HTTPException(403, "Warehouse posting permission is required")
    invoice = lock_invoice(db, invoice_id)
    if invoice.status != "NEEDS_REVIEW":
        raise StateConflictError("This invoice has no open review.")
    order = lock_order(db, invoice.po_number or "")
    if (invoice.supplier_tax_id != order.supplier_tax_id.strip()
            or invoice.currency != order.currency.upper()):
        raise StateConflictError("Check the supplier and currency before posting a receipt.")
    line = _index_po_items(order)[0].get(posting.sku)
    billed = sum((Decimal(str(item["billed_qty"])) for item in (invoice.match_breakdown or {}).get("lines", [])
                  if item["sku"] == posting.sku), Decimal(0))
    receipts = list(db.scalars(select(GoodsReceipt).where(GoodsReceipt.po_id == order.id)))
    posted = _aggregate_received_quantities(receipts).get(posting.sku, Decimal(0))
    used = allocated(db, order.po_number, invoice.id).quantities.get(posting.sku, Decimal(0))
    available = max(Decimal(0), posted - used)
    if not line or posting.quantity + posted > line["quantity"] or posting.quantity + available > billed:
        raise StateConflictError("Quantity exceeds the outstanding item or purchase order balance.")
    values = posting.model_dump(mode="json")
    values["number"] = posting.number.upper()
    db.add(GoodsReceipt(po_id=order.id, receipt_number=values["number"], warehouse_location=posting.warehouse,
                        received_items=[{"sku": posting.sku, "quantity": str(posting.quantity)}]))
    record_audit(db, invoice_id=invoice_id, stage="WAREHOUSE", action="RECEIPT_POSTED",
                 actor=actor.name, details=values, correlation_id=invoice.correlation_id)
    try:
        db.commit()
    except IntegrityError as exc:
        db.rollback()
        raise StateConflictError("Receipt number already registered.") from exc
    return values
