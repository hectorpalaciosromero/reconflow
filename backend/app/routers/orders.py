from decimal import Decimal
import uuid

from fastapi import APIRouter, Depends, Query
from sqlalchemy import select
from sqlalchemy.orm import Session, selectinload

from app.access import Actor, invoice_access, reviewer
from app.database import get_db
from app.errors import NotFoundError
from app.models import GoodsReceipt, Invoice, PurchaseOrder
from app.schemas import InvoiceDetailOut, InvoiceSummaryOut, PurchaseOrderOut

router = APIRouter(prefix="/api/v1", tags=["Orders & Invoices"])


@router.get("/purchase-orders", response_model=list[PurchaseOrderOut])
def list_purchase_orders(db: Session = Depends(get_db),
                         actor: Actor = Depends(reviewer)) -> list[PurchaseOrderOut]:
    orders = list(
        db.scalars(
            select(PurchaseOrder)
            .where(PurchaseOrder.po_number.in_(actor.user.orders) if actor.restricted else True)
            .options(selectinload(PurchaseOrder.receipts))
            .order_by(PurchaseOrder.po_number)
        )
    )
    results: list[PurchaseOrderOut] = []
    for po in orders:
        received_summary: dict[str, Decimal] = {}
        for receipt in po.receipts:
            for item in receipt.received_items:
                sku = str(item["sku"])
                qty = Decimal(str(item["quantity"]))
                received_summary[sku] = received_summary.get(sku, Decimal("0")) + qty

        results.append(
            PurchaseOrderOut(
                id=po.id,
                po_number=po.po_number,
                supplier_name=po.supplier_name,
                supplier_tax_id=po.supplier_tax_id,
                currency=po.currency,
                expected_items=po.expected_items,
                subtotal_amount=po.subtotal_amount,
                tax_amount=po.tax_amount,
                total_amount=po.total_amount,
                auto_approve_limit=po.auto_approve_limit,
                received_summary=received_summary,
            )
        )
    return results


@router.get("/invoices", response_model=list[InvoiceSummaryOut])
def list_invoices(
    status: str | None = Query(default=None),
    correlation_id: str | None = Query(default=None),
    actor: Actor = Depends(reviewer),
    db: Session = Depends(get_db),
) -> list[Invoice]:
    stmt = select(Invoice).order_by(Invoice.created_at.desc())
    if actor.restricted:
        stmt = stmt.where(Invoice.po_number.in_(actor.user.orders))
    if status:
        stmt = stmt.where(Invoice.status == status)
    if correlation_id:
        stmt = stmt.where(Invoice.correlation_id == correlation_id)
    return list(db.scalars(stmt))


@router.get("/invoices/{invoice_id}", response_model=InvoiceDetailOut, dependencies=[Depends(invoice_access)])
def get_invoice_detail(
    invoice_id: uuid.UUID,
    db: Session = Depends(get_db),
) -> Invoice:
    invoice = db.scalar(
        select(Invoice)
        .options(selectinload(Invoice.audit_entries))
        .where(Invoice.id == invoice_id)
    )
    if invoice is None:
        raise NotFoundError("Invoice", str(invoice_id))
    return invoice
