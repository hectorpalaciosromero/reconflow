export type InvoiceStatus =
  | "INGESTED"
  | "AUTO_APPROVED"
  | "NEEDS_REVIEW"
  | "APPROVED_EXCEPTION"
  | "REJECTED"
  | "FAILED";

export type ExtractionSource = "XML_UBL" | "GEMINI_FALLBACK" | "STRUCTURED_PAYLOAD";

export type ApproverRole = "FINANCE_ANALYST" | "FINANCE_MANAGER" | "CFO";

export interface LineMatchDetail {
  sku: string;
  po_qty: string;
  received_qty: string;
  billed_qty: string;
  po_unit_price: string;
  billed_unit_price: string;
  variance_amount: string;
  discrepancies: string[];
}

export interface AuditEntry {
  id: string;
  stage: string;
  actor: string;
  action: string;
  details: Record<string, unknown>;
  correlation_id: string;
  created_at: string;
}

export interface InvoiceMatchBreakdown {
  po_number: string;
  expected_total: string;
  discrepancies: string[];
  lines: LineMatchDetail[];
}

export interface InvoiceDetail {
  id: string;
  file_hash: string;
  filename: string;
  invoice_number: string | null;
  po_number: string | null;
  supplier_tax_id: string | null;
  currency: string | null;
  extraction_source: ExtractionSource | string | null;
  computed_total: string | null;
  variance_amount: string | null;
  status: InvoiceStatus | string;
  correlation_id: string;
  storage_uri: string;
  extracted_payload: Record<string, unknown> | null;
  match_breakdown: InvoiceMatchBreakdown | null;
  pending_approval_token?: string | null;
  required_role?: ApproverRole | null;
  audit_entries: AuditEntry[];
  created_at: string;
  updated_at: string;
}

export interface DLQEvent {
  id: string;
  invoice_id: string | null;
  correlation_id: string;
  workflow_name: string;
  failed_node: string;
  error_message: string;
  raw_payload: Record<string, unknown>;
  replay_count: number;
  resolved_at: string | null;
  created_at: string;
}

export interface PurchaseOrderSummary {
  id: string;
  po_number: string;
  supplier_name: string;
  supplier_tax_id: string;
  currency: string;
  total_amount: string;
  auto_approve_limit: string;
  received_summary: Record<string, string>;
}

export type ScenarioId =
  | "clean-xml"
  | "qty-mismatch"
  | "duplicate-hash"
  | "math-hallucination";

export type ConsoleMode = "live" | "sandbox";

export interface ToastNotice {
  id: string;
  tone: "success" | "warning" | "error" | "info";
  title: string;
  detail: string;
  correlationId?: string;
}
