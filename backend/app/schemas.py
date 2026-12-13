from datetime import datetime
from decimal import Decimal
from typing import Any, Literal
import uuid

from pydantic import BaseModel, ConfigDict, Field


class InvoiceLineItem(BaseModel):
    sku: str = Field(min_length=1, max_length=64)
    description: str = Field(default="", max_length=255)
    quantity: Decimal = Field(gt=Decimal("0"))
    unit_price: Decimal = Field(ge=Decimal("0"))
    line_total: Decimal = Field(ge=Decimal("0"))


class ExtractedInvoicePayload(BaseModel):
    invoice_number: str = Field(min_length=1, max_length=64)
    po_number: str = Field(min_length=1, max_length=64)
    supplier_tax_id: str = Field(min_length=3, max_length=32)
    currency: str = Field(default="USD", min_length=3, max_length=8)
    items: list[InvoiceLineItem] = Field(min_length=1)
    subtotal_amount: Decimal = Field(ge=Decimal("0"))
    tax_amount: Decimal = Field(ge=Decimal("0"))
    total_amount: Decimal = Field(gt=Decimal("0"))
    extraction_source: Literal["XML_UBL", "GEMINI_FALLBACK", "STRUCTURED_PAYLOAD"] = "STRUCTURED_PAYLOAD"


class IngestResponse(BaseModel):
    invoice_id: uuid.UUID
    file_hash: str
    storage_uri: str
    status: str
    correlation_id: str
    n8n_dispatched: bool
    workflow_configured: bool = False


class LineMatchDetail(BaseModel):
    sku: str
    po_qty: Decimal
    received_qty: Decimal
    billed_qty: Decimal
    po_unit_price: Decimal
    billed_unit_price: Decimal
    variance_amount: Decimal
    discrepancies: list[str]


class ReconcileResult(BaseModel):
    invoice_id: uuid.UUID
    status: str
    extraction_source: str
    computed_total: Decimal
    expected_total: Decimal
    variance_amount: Decimal
    discrepancies: list[str]
    line_breakdown: list[LineMatchDetail]
    approval_callback_token: str | None = None
    telegram_actions: dict[str, str] | None = None
    required_role: str | None = None
    correlation_id: str


class SignedDecisionRequest(BaseModel):
    token: str = Field(min_length=16)
    decision: Literal["APPROVE", "REJECT"]
    approver_id: str = Field(min_length=2, max_length=120)
    approver_role: Literal["FINANCE_ANALYST", "FINANCE_MANAGER", "CFO"]
    comment: str = Field(default="", max_length=500)


class DecisionResponse(BaseModel):
    invoice_id: uuid.UUID
    status: str
    actor: str
    decision: str
    correlation_id: str


class DLQCreateRequest(BaseModel):
    invoice_id: uuid.UUID | None = None
    correlation_id: str = Field(min_length=3, max_length=64)
    workflow_name: str = Field(min_length=1, max_length=120)
    failed_node: str = Field(min_length=1, max_length=120)
    error_message: str = Field(min_length=1)
    raw_payload: dict[str, Any] = Field(default_factory=dict)


class DLQEventOut(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: uuid.UUID
    invoice_id: uuid.UUID | None
    correlation_id: str
    workflow_name: str
    failed_node: str
    error_message: str
    raw_payload: dict[str, Any]
    replay_count: int
    resolved_at: datetime | None
    created_at: datetime


class AuditEntryOut(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: uuid.UUID
    stage: str
    actor: str
    action: str
    details: dict[str, Any]
    correlation_id: str
    created_at: datetime


class InvoiceSummaryOut(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: uuid.UUID
    file_hash: str
    filename: str
    invoice_number: str | None
    po_number: str | None
    supplier_tax_id: str | None
    currency: str | None
    extraction_source: str | None
    computed_total: Decimal | None
    variance_amount: Decimal | None
    status: str
    correlation_id: str
    created_at: datetime
    updated_at: datetime


class InvoiceDetailOut(InvoiceSummaryOut):
    storage_uri: str
    extracted_payload: dict[str, Any] | None
    match_breakdown: dict[str, Any] | None
    pending_approval_token: str | None = None
    audit_entries: list[AuditEntryOut] = Field(default_factory=list)


class PurchaseOrderOut(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: uuid.UUID
    po_number: str
    supplier_name: str
    supplier_tax_id: str
    currency: str
    expected_items: list[dict[str, Any]]
    subtotal_amount: Decimal
    tax_amount: Decimal
    total_amount: Decimal
    auto_approve_limit: Decimal
    received_summary: dict[str, Decimal] = Field(default_factory=dict)
