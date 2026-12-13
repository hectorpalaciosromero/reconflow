from datetime import datetime, timezone
from decimal import Decimal, ROUND_HALF_UP
from typing import Any
import uuid

from sqlalchemy import select, update
from sqlalchemy.orm import Session

from app.config import Settings
from app.errors import (
    InvalidApprovalTokenError,
    MathValidationError,
    StateConflictError,
)
from app.logging_config import correlation_id_var
from app.models import (
    ApprovalToken,
    GoodsReceipt,
    Invoice,
    PurchaseOrder,
    ReconciliationAudit,
)
from app.schemas import (
    DecisionResponse,
    ExtractedInvoicePayload,
    InvoiceLineItem,
    LineMatchDetail,
    ReconcileResult,
    SignedDecisionRequest,
)
from app.services.allocations import allocated, check_identity, lock_invoice, lock_order, recorded_tax
from app.services.incidents import close_incident
from app.services.hmac_tokens import (
    assert_role_authorized,
    callback_button,
    create_signed_token,
    verify_signed_token,
)

CENT = Decimal("0.01")


def _q(value: Decimal) -> Decimal:
    return value.quantize(CENT, rounding=ROUND_HALF_UP)


def verify_invoice_math(payload: ExtractedInvoicePayload) -> None:
    """Reject LLM math hallucinations or malformed invoices before 3-way matching."""
    computed_subtotal = Decimal("0.00")
    for item in payload.items:
        expected_line = _q(item.quantity * item.unit_price)
        reported_line = _q(item.line_total)
        if abs(expected_line - reported_line) > CENT:
            raise MathValidationError(
                detail=(
                    f"Line item '{item.sku}' math mismatch: "
                    f"{item.quantity} x {item.unit_price} = {expected_line}, reported {reported_line}"
                ),
                expected=str(expected_line),
                reported=str(reported_line),
            )
        computed_subtotal += reported_line

    computed_subtotal = _q(computed_subtotal)
    reported_subtotal = _q(payload.subtotal_amount)
    if abs(computed_subtotal - reported_subtotal) > CENT:
        raise MathValidationError(
            detail=f"Invoice subtotal mismatch: sum of lines is {computed_subtotal}, reported {reported_subtotal}",
            expected=str(computed_subtotal),
            reported=str(reported_subtotal),
        )

    expected_total = _q(computed_subtotal + _q(payload.tax_amount))
    reported_total = _q(payload.total_amount)
    if abs(expected_total - reported_total) > CENT:
        raise MathValidationError(
            detail=f"Invoice total mismatch: subtotal + tax = {expected_total}, reported {reported_total}",
            expected=str(expected_total),
            reported=str(reported_total),
        )


def _aggregate_received_quantities(receipts: list[GoodsReceipt]) -> dict[str, Decimal]:
    totals: dict[str, Decimal] = {}
    for receipt in receipts:
        for entry in receipt.received_items:
            sku = str(entry["sku"])
            qty = Decimal(str(entry["quantity"]))
            totals[sku] = totals.get(sku, Decimal("0")) + qty
    return totals


def _index_po_items(po: PurchaseOrder) -> tuple[dict[str, dict[str, Decimal]], set[str]]:
    indexed: dict[str, dict[str, Decimal]] = {}
    mixed_prices: set[str] = set()
    for entry in po.expected_items:
        sku = str(entry["sku"])
        price = Decimal(str(entry["unit_price"]))
        row = indexed.setdefault(sku, {"quantity": Decimal(0), "unit_price": price})
        row["quantity"] += Decimal(str(entry["quantity"]))
        if row["unit_price"] != price:
            mixed_prices.add(sku)
    return indexed, mixed_prices


def record_audit(
    db: Session,
    *,
    invoice_id: uuid.UUID,
    stage: str,
    actor: str,
    action: str,
    details: dict[str, Any],
    correlation_id: str | None = None,
) -> None:
    entry = ReconciliationAudit(
        invoice_id=invoice_id,
        correlation_id=correlation_id or correlation_id_var.get(),
        stage=stage,
        actor=actor,
        action=action,
        details=details,
    )
    db.add(entry)


def reconcile_invoice(
    db: Session,
    *,
    invoice: Invoice,
    payload: ExtractedInvoicePayload,
    settings: Settings,
) -> ReconcileResult:
    verify_invoice_math(payload)

    check_identity(db, invoice.id, payload.supplier_tax_id, payload.invoice_number)
    po = lock_order(db, payload.po_number)
    balance = allocated(db, po.po_number, invoice.id)
    used = balance.quantities

    receipts = list(db.scalars(select(GoodsReceipt).where(GoodsReceipt.po_id == po.id)))
    received_by_sku = _aggregate_received_quantities(receipts)
    po_items, mixed_po_prices = _index_po_items(po)

    discrepancies: list[str] = []
    if po.supplier_tax_id.strip() != payload.supplier_tax_id.strip():
        discrepancies.append(
            f"SUPPLIER_TAX_MISMATCH: expected {po.supplier_tax_id}, billed {payload.supplier_tax_id}"
        )
    if po.currency.upper() != payload.currency.upper():
        discrepancies.append(f"CURRENCY_MISMATCH: expected {po.currency}, billed {payload.currency}")

    line_breakdown: list[LineMatchDetail] = []
    tolerance_ratio = settings.reconciliation_tolerance_pct / Decimal("100")

    # Match each receipt once per SKU, even if a supplier splits a line by lot.
    groups: dict[str, list[InvoiceLineItem]] = {}
    for item in payload.items:
        groups.setdefault(item.sku, []).append(item)
    for sku, items in groups.items():
        billed_qty = sum((item.quantity for item in items), Decimal(0))
        billed_total = sum((_q(item.line_total) for item in items), Decimal(0))
        prices = {item.unit_price for item in items}
        line_issues: list[str] = []
        if sku in mixed_po_prices or len(prices) > 1:
            line_issues.append("MULTIPLE_UNIT_PRICES")
        po_line = po_items.get(sku)
        po_qty = po_line["quantity"] if po_line else Decimal("0")
        po_price = po_line["unit_price"] if po_line else Decimal("0.00")
        consumed = used.get(sku, Decimal(0))
        received_qty = max(Decimal(0), received_by_sku.get(sku, Decimal(0)) - consumed)

        if po_line is None:
            line_issues.append("UNKNOWN_SKU")
        else:
            if billed_qty + consumed > po_qty:
                line_issues.append("QTY_EXCEEDS_PO")
            if billed_qty > received_qty:
                line_issues.append("QTY_EXCEEDS_GOODS_RECEIPT")
            if any(abs(price - po_price) > po_price * tolerance_ratio for price in prices):
                line_issues.append("PRICE_VARIANCE_EXCEEDED")

        expected_line_total = _q(received_qty * po_price)
        line_variance = _q(billed_total - expected_line_total)
        discrepancies.extend(f"{sku}:{code}" for code in line_issues)

        line_breakdown.append(
            LineMatchDetail(
                sku=sku,
                po_qty=po_qty,
                received_qty=received_qty,
                billed_qty=billed_qty,
                po_unit_price=po_price,
                billed_unit_price=items[0].unit_price if len(prices) == 1 else _q(billed_total / billed_qty),
                variance_amount=line_variance,
                discrepancies=line_issues,
            )
        )

    computed_total = _q(payload.total_amount)
    expected_total = _q(po.total_amount)
    variance_amount = _q(computed_total - expected_total)
    if po.currency.upper() == payload.currency.upper():
        discrepancies.extend(balance.conflicts(po, computed_total, payload.tax_amount))

    effective_auto_limit = min(settings.auto_approve_max_amount, po.auto_approve_limit)
    if computed_total > effective_auto_limit:
        discrepancies.append(
            f"AMOUNT_ABOVE_AUTO_LIMIT: {computed_total} > {effective_auto_limit}"
        )

    invoice.invoice_number = payload.invoice_number.strip()
    invoice.po_number = payload.po_number
    invoice.supplier_tax_id = payload.supplier_tax_id.strip()
    invoice.currency = payload.currency.upper()
    invoice.extraction_source = payload.extraction_source
    invoice.extracted_payload = payload.model_dump(mode="json")
    invoice.computed_total = computed_total
    invoice.variance_amount = variance_amount
    invoice.match_breakdown = {
        "po_number": po.po_number,
        "allocated_elsewhere": {sku: str(qty) for sku, qty in used.items()},
        "order_currency": po.currency.upper(),
        "effective_auto_limit": str(effective_auto_limit),
        "expected_total": str(expected_total),
        "discrepancies": discrepancies,
        "lines": [line.model_dump(mode="json") for line in line_breakdown],
    }

    approval_token_str: str | None = None
    telegram_actions = None
    required_role: str | None = None

    if not discrepancies:
        invoice.status = "AUTO_APPROVED"
        record_audit(
            db,
            invoice_id=invoice.id,
            stage="3WAY_MATCH",
            actor="SYSTEM:RECON_ENGINE",
            action="AUTO_APPROVED",
            details={
                "extraction_source": payload.extraction_source,
                "computed_total": str(computed_total),
                "variance_amount": str(variance_amount),
            },
            correlation_id=invoice.correlation_id,
        )
    else:
        invoice.status = "NEEDS_REVIEW"
        approval_token_str, claims, expires_at = create_signed_token(
            invoice_id=str(invoice.id),
            amount=computed_total,
            secret=settings.hmac_secret,
            ttl_seconds=settings.hmac_ttl_seconds,
        )
        required_role = claims.required_role
        if (settings.telegram_chat_id and len(settings.telegram_webhook_secret) >= 32
                and not settings.hmac_secret.startswith("changeme")
                and any(u.telegram_id for u in settings.reviewers.values())):
            telegram_actions = {
                "approve": callback_button("A", claims.nonce, settings.hmac_secret),
                "reject": callback_button("R", claims.nonce, settings.hmac_secret),
            }
        db.add(
            ApprovalToken(
                invoice_id=invoice.id,
                nonce=claims.nonce,
                required_role=claims.required_role,
                max_amount=claims.max_amount,
                expires_at=expires_at,
            )
        )
        record_audit(
            db,
            invoice_id=invoice.id,
            stage="3WAY_MATCH",
            actor="SYSTEM:RECON_ENGINE",
            action="FLAGGED_FOR_HITL",
            details={
                "extraction_source": payload.extraction_source,
                "discrepancies": discrepancies,
                "required_role": claims.required_role,
                "variance_amount": str(variance_amount),
            },
            correlation_id=invoice.correlation_id,
        )

    close_incident(db, invoice)
    db.commit()
    db.refresh(invoice)

    return ReconcileResult(
        invoice_id=invoice.id,
        status=invoice.status,
        extraction_source=payload.extraction_source,
        computed_total=computed_total,
        expected_total=expected_total,
        variance_amount=variance_amount,
        discrepancies=discrepancies,
        line_breakdown=line_breakdown,
        approval_callback_token=approval_token_str if settings.local_demo else None,
        telegram_actions=telegram_actions,
        required_role=required_role,
        correlation_id=invoice.correlation_id,
    )


def apply_signed_decision(
    db: Session,
    *,
    invoice_id: uuid.UUID,
    request: SignedDecisionRequest,
    settings: Settings,
) -> DecisionResponse:
    claims = verify_signed_token(request.token, settings.hmac_secret)
    if claims.invoice_id != str(invoice_id):
        raise InvalidApprovalTokenError("Approval token does not match target invoice")

    invoice = lock_invoice(db, invoice_id)
    if invoice.status != "NEEDS_REVIEW":
        raise StateConflictError("Invoice is no longer in NEEDS_REVIEW state")

    invoice_amount = invoice.computed_total or Decimal("0.00")
    assert_role_authorized(request.approver_role, claims.required_role, invoice_amount)

    if request.decision == "APPROVE":
        check_identity(db, invoice.id, invoice.supplier_tax_id or "", invoice.invoice_number or "")
        order = lock_order(db, invoice.po_number or "")
        posted = _aggregate_received_quantities(list(db.scalars(
            select(GoodsReceipt).where(GoodsReceipt.po_id == order.id))))
        balance = allocated(db, order.po_number, invoice.id)
        used = balance.quantities
        quantities = _index_po_items(order)[0]
        match = invoice.match_breakdown or {}
        if not match.get("lines") or invoice.currency != order.currency.upper():
            raise StateConflictError("Verify the currency and order lines before approval.")
        if (invoice.supplier_tax_id or "").strip() != order.supplier_tax_id.strip():
            raise StateConflictError("Verify the supplier against the order before approval.")
        if balance.conflicts(order, invoice_amount, recorded_tax(invoice.extracted_payload)):
            raise StateConflictError("The total or tax exceeds the remaining purchase order balance.")
        for line in match["lines"]:
            sku = line["sku"]
            used[sku] = used.get(sku, Decimal(0)) + Decimal(str(line["billed_qty"]))
            if (sku not in quantities or used[sku] > quantities[sku]["quantity"]
                    or used[sku] > posted.get(sku, Decimal(0))):
                raise StateConflictError("Insufficient order or receipt balance. Check the latest records.")

    now = datetime.now(timezone.utc)
    actor = f"{request.approver_role}:{request.approver_id}"

    # Consume single-use nonce atomically before transitioning invoice state.
    nonce_result = db.execute(
        update(ApprovalToken)
        .where(
            ApprovalToken.invoice_id == invoice_id,
            ApprovalToken.nonce == claims.nonce,
            ApprovalToken.used_at.is_(None),
        )
        .values(used_at=now, used_by=actor)
    )
    if nonce_result.rowcount != 1:
        db.rollback()
        raise StateConflictError("Approval token nonce has already been consumed or is invalid")

    target_status = "APPROVED_EXCEPTION" if request.decision == "APPROVE" else "REJECTED"
    invoice_result = db.execute(
        update(Invoice)
        .where(Invoice.id == invoice_id, Invoice.status == "NEEDS_REVIEW")
        .values(status=target_status, updated_at=now)
    )
    if invoice_result.rowcount != 1:
        db.rollback()
        raise StateConflictError("Invoice is no longer in NEEDS_REVIEW state")

    record_audit(
        db,
        invoice_id=invoice_id,
        stage="HITL_DECISION",
        actor=actor,
        action=target_status,
        details={
            "decision": request.decision,
            "comment": request.comment,
            "nonce": claims.nonce,
        },
        correlation_id=invoice.correlation_id,
    )
    db.commit()

    return DecisionResponse(
        invoice_id=invoice_id,
        status=target_status,
        actor=actor,
        decision=request.decision,
        correlation_id=invoice.correlation_id,
    )
