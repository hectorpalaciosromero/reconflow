import type {
  ApproverRole,
  DLQEvent,
  InvoiceDetail,
  PurchaseOrderSummary,
  ScenarioId,
} from "./types";

const CLEAN_XML_HASH = "8c6e4f29a1b04d3c9f72e54a183b721094c8e2b60a7183c5910b6a2c44f7e112";
const MISMATCH_PDF_HASH = "3b91f84d20c49a77e12d603f8a4c51b299d04e7f2a8c31650b9e7a1462d8c901";
const HALLUC_PDF_HASH = "e714a22c99f083d166b47c2e190f53a871b6c4028d593e1274a0c5f69b28d340";

const ROLE_LIMITS: Record<ApproverRole, number> = {
  FINANCE_ANALYST: 5000,
  FINANCE_MANAGER: 50000,
  CFO: 999999999,
};

const ROLE_RANK: Record<ApproverRole, number> = {
  FINANCE_ANALYST: 1,
  FINANCE_MANAGER: 2,
  CFO: 3,
};

export const SANDBOX_PURCHASE_ORDERS: PurchaseOrderSummary[] = [
  {
    id: "po-1001",
    po_number: "PO-2026-1001",
    supplier_name: "Andes Industrial S.A.C.",
    supplier_tax_id: "20601234567",
    currency: "USD",
    total_amount: "2891.00",
    auto_approve_limit: "5000.00",
    received_summary: { "SKU-BEARING-12": "50", "SKU-SEAL-08": "20" },
  },
  {
    id: "po-1002",
    po_number: "PO-2026-1002",
    supplier_name: "Pacific Logistics Corp.",
    supplier_tax_id: "20559876543",
    currency: "USD",
    total_amount: "5310.00",
    auto_approve_limit: "5000.00",
    received_summary: { "SKU-VALVE-40": "80" },
  },
  {
    id: "po-1003",
    po_number: "PO-2026-1003",
    supplier_name: "Nordic Precision Equipment",
    supplier_tax_id: "20441122334",
    currency: "USD",
    total_amount: "11800.00",
    auto_approve_limit: "5000.00",
    received_summary: { "SKU-PLC-MOD9": "10" },
  },
];

function uid(prefix: string): string {
  return `${prefix}-${Math.random().toString(16).slice(2, 10)}`;
}

export function createInitialSandboxInvoices(): InvoiceDetail[] {
  // Keep the seed identical in statically generated HTML and the hydrated client.
  const now = "2026-05-12T14:30:00.000Z";
  return [
    {
      id: "inv-seed-1001",
      file_hash: CLEAN_XML_HASH,
      filename: "01_clean_invoice.xml",
      invoice_number: "F001-000123",
      po_number: "PO-2026-1001",
      supplier_tax_id: "20601234567",
      currency: "USD",
      extraction_source: "XML_UBL",
      computed_total: "2891.00",
      variance_amount: "0.00",
      status: "AUTO_APPROVED",
      correlation_id: "rf-demo-1001a8",
      storage_uri: `local://invoices/${CLEAN_XML_HASH}/01_clean_invoice.xml`,
      extracted_payload: {
        invoice_number: "F001-000123",
        po_number: "PO-2026-1001",
        subtotal_amount: "2450.00",
        tax_amount: "441.00",
        total_amount: "2891.00",
        extraction_source: "XML_UBL",
      },
      match_breakdown: {
        po_number: "PO-2026-1001",
        expected_total: "2891.00",
        discrepancies: [],
        lines: [
          {
            sku: "SKU-BEARING-12",
            po_qty: "50",
            received_qty: "50",
            billed_qty: "50",
            po_unit_price: "35.00",
            billed_unit_price: "35.00",
            variance_amount: "0.00",
            discrepancies: [],
          },
          {
            sku: "SKU-SEAL-08",
            po_qty: "20",
            received_qty: "20",
            billed_qty: "20",
            po_unit_price: "35.00",
            billed_unit_price: "35.00",
            variance_amount: "0.00",
            discrepancies: [],
          },
        ],
      },
      audit_entries: [
        {
          id: "aud-1",
          stage: "INGESTION",
          actor: "SYSTEM:INGEST_GATEWAY",
          action: "CLAIM_CHECK_STORED",
          details: { file_hash: CLEAN_XML_HASH, size_bytes: 1624 },
          correlation_id: "rf-demo-1001a8",
          created_at: now,
        },
        {
          id: "aud-2",
          stage: "EXTRACTION",
          actor: "SYSTEM:XML_UBL",
          action: "PAYLOAD_EXTRACTED",
          details: { llm_tokens_used: 0, parser: "defusedxml_ubl_2_1" },
          correlation_id: "rf-demo-1001a8",
          created_at: now,
        },
        {
          id: "aud-3",
          stage: "3WAY_MATCH",
          actor: "SYSTEM:RECON_ENGINE",
          action: "AUTO_APPROVED",
          details: { variance_amount: "0.00", threshold: "5000.00" },
          correlation_id: "rf-demo-1001a8",
          created_at: now,
        },
      ],
      created_at: now,
      updated_at: now,
    },
  ];
}

export interface SandboxSimulationOutcome {
  invoices: InvoiceDetail[];
  dlqEvents: DLQEvent[];
  selectedInvoiceId?: string;
  noticeTone: "success" | "warning" | "error";
  noticeTitle: string;
  noticeDetail: string;
  correlationId: string;
}

export function runSandboxScenario(
  scenario: ScenarioId,
  currentInvoices: InvoiceDetail[],
  currentDlq: DLQEvent[]
): SandboxSimulationOutcome {
  const now = new Date().toISOString();
  const correlationId = uid("rf-sim");

  if (scenario === "clean-xml") {
    const uniqueHash = uid("hash").padEnd(64, "a");
    const newInv: InvoiceDetail = {
      id: uid("inv"),
      file_hash: uniqueHash,
      filename: "01_clean_invoice.xml",
      invoice_number: `F001-${Math.floor(1000 + Math.random() * 8999)}`,
      po_number: "PO-2026-1001",
      supplier_tax_id: "20601234567",
      currency: "USD",
      extraction_source: "XML_UBL",
      computed_total: "2891.00",
      variance_amount: "0.00",
      status: "AUTO_APPROVED",
      correlation_id: correlationId,
      storage_uri: `local://invoices/${uniqueHash}/01_clean_invoice.xml`,
      extracted_payload: {
        po_number: "PO-2026-1001",
        subtotal_amount: "2450.00",
        tax_amount: "441.00",
        total_amount: "2891.00",
        extraction_source: "XML_UBL",
      },
      match_breakdown: {
        po_number: "PO-2026-1001",
        expected_total: "2891.00",
        discrepancies: [],
        lines: [
          {
            sku: "SKU-BEARING-12",
            po_qty: "50",
            received_qty: "50",
            billed_qty: "50",
            po_unit_price: "35.00",
            billed_unit_price: "35.00",
            variance_amount: "0.00",
            discrepancies: [],
          },
          {
            sku: "SKU-SEAL-08",
            po_qty: "20",
            received_qty: "20",
            billed_qty: "20",
            po_unit_price: "35.00",
            billed_unit_price: "35.00",
            variance_amount: "0.00",
            discrepancies: [],
          },
        ],
      },
      audit_entries: [
        {
          id: uid("aud"),
          stage: "INGESTION",
          actor: "SYSTEM:INGEST_GATEWAY",
          action: "CLAIM_CHECK_STORED",
          details: { file_hash: uniqueHash },
          correlation_id: correlationId,
          created_at: now,
        },
        {
          id: uid("aud"),
          stage: "EXTRACTION",
          actor: "SYSTEM:XML_UBL",
          action: "PAYLOAD_EXTRACTED",
          details: { llm_tokens_used: 0, deterministic: true },
          correlation_id: correlationId,
          created_at: now,
        },
        {
          id: uid("aud"),
          stage: "3WAY_MATCH",
          actor: "SYSTEM:RECON_ENGINE",
          action: "AUTO_APPROVED",
          details: { variance_amount: "0.00" },
          correlation_id: correlationId,
          created_at: now,
        },
      ],
      created_at: now,
      updated_at: now,
    };

    return {
      invoices: [newInv, ...currentInvoices],
      dlqEvents: currentDlq,
      selectedInvoiceId: newInv.id,
      noticeTone: "success",
      noticeTitle: "XML UBL Auto-Approved ($0 LLM Cost)",
      noticeDetail: "Deterministic XML parser matched PO-2026-1001 & GR-2026-1001 with $0.00 variance.",
      correlationId,
    };
  }

  if (scenario === "qty-mismatch") {
    const newInv: InvoiceDetail = {
      id: uid("inv"),
      file_hash: MISMATCH_PDF_HASH,
      filename: "02_qty_mismatch_invoice.pdf",
      invoice_number: "F002-000881",
      po_number: "PO-2026-1002",
      supplier_tax_id: "20559876543",
      currency: "USD",
      extraction_source: "GEMINI_FALLBACK",
      computed_total: "5310.00",
      variance_amount: "0.00",
      status: "NEEDS_REVIEW",
      correlation_id: correlationId,
      storage_uri: `s3://reconflow-invoices/${MISMATCH_PDF_HASH}/02_qty_mismatch_invoice.pdf`,
      required_role: "FINANCE_MANAGER",
      pending_approval_token: `hmac-v1.${uid("nonce")}.signed`,
      extracted_payload: {
        invoice_number: "F002-000881",
        po_number: "PO-2026-1002",
        subtotal_amount: "4500.00",
        tax_amount: "810.00",
        total_amount: "5310.00",
        extraction_source: "GEMINI_FALLBACK",
      },
      match_breakdown: {
        po_number: "PO-2026-1002",
        expected_total: "5310.00",
        discrepancies: [
          "SKU-VALVE-40:QTY_EXCEEDS_GOODS_RECEIPT",
          "AMOUNT_ABOVE_AUTO_LIMIT: 5310.00 > 5000.00",
        ],
        lines: [
          {
            sku: "SKU-VALVE-40",
            po_qty: "100",
            received_qty: "80",
            billed_qty: "100",
            po_unit_price: "45.00",
            billed_unit_price: "45.00",
            variance_amount: "900.00",
            discrepancies: ["QTY_EXCEEDS_GOODS_RECEIPT"],
          },
        ],
      },
      audit_entries: [
        {
          id: uid("aud"),
          stage: "INGESTION",
          actor: "SYSTEM:INGEST_GATEWAY",
          action: "CLAIM_CHECK_STORED",
          details: { file_hash: MISMATCH_PDF_HASH, storage: "s3://reconflow-invoices" },
          correlation_id: correlationId,
          created_at: now,
        },
        {
          id: uid("aud"),
          stage: "EXTRACTION",
          actor: "SYSTEM:GEMINI_FALLBACK",
          action: "PAYLOAD_EXTRACTED",
          details: { simulation: true, schema_validated: true },
          correlation_id: correlationId,
          created_at: now,
        },
        {
          id: uid("aud"),
          stage: "3WAY_MATCH",
          actor: "SYSTEM:RECON_ENGINE",
          action: "FLAGGED_FOR_HITL",
          details: {
            discrepancies: ["SKU-VALVE-40:QTY_EXCEEDS_GOODS_RECEIPT"],
            required_role: "FINANCE_MANAGER",
          },
          correlation_id: correlationId,
          created_at: now,
        },
      ],
      created_at: now,
      updated_at: now,
    };

    return {
      invoices: [newInv, ...currentInvoices],
      dlqEvents: currentDlq,
      selectedInvoiceId: newInv.id,
      noticeTone: "warning",
      noticeTitle: "3-Way Match Exception -> Sent to HITL",
      noticeDetail:
        "Supplier billed 100 units of SKU-VALVE-40, but GR-2026-1002 only received 80. Signed Telegram card issued.",
      correlationId,
    };
  }

  if (scenario === "duplicate-hash") {
    const existing = currentInvoices[0];
    return {
      invoices: currentInvoices,
      dlqEvents: currentDlq,
      selectedInvoiceId: existing?.id,
      noticeTone: "error",
      noticeTitle: "409 Conflict: Duplicate SHA-256 Blocked",
      noticeDetail: `Hash ${CLEAN_XML_HASH.slice(0, 16)}... already ingested (${existing?.filename ?? "01_clean_invoice.xml"}). Zero LLM tokens spent.`,
      correlationId,
    };
  }

  // math-hallucination -> 422 + DLQ entry
  const failedInv: InvoiceDetail = {
    id: uid("inv"),
    file_hash: HALLUC_PDF_HASH,
    filename: "03_math_hallucination.pdf",
    invoice_number: "F002-HALLUC-99",
    po_number: "PO-2026-1002",
    supplier_tax_id: "20559876543",
    currency: "USD",
    extraction_source: "GEMINI_FALLBACK",
    computed_total: "5999.00",
    variance_amount: null,
    status: "FAILED",
    correlation_id: correlationId,
    storage_uri: `local://invoices/${HALLUC_PDF_HASH}/03_math_hallucination.pdf`,
    extracted_payload: {
      subtotal_amount: "4500.00",
      tax_amount: "810.00",
      reported_total_amount: "5999.00",
      expected_total_amount: "5310.00",
    },
    match_breakdown: null,
    audit_entries: [
      {
        id: uid("aud"),
        stage: "INGESTION",
        actor: "SYSTEM:INGEST_GATEWAY",
        action: "CLAIM_CHECK_STORED",
        details: { file_hash: HALLUC_PDF_HASH },
        correlation_id: correlationId,
        created_at: now,
      },
      {
        id: uid("aud"),
        stage: "VALIDATION",
        actor: "SYSTEM:RECON_ENGINE",
        action: "RECONCILIATION_FAILED",
        details: {
          error: "subtotal + tax = 5310.00, model reported 5999.00",
          http_status: 422,
        },
        correlation_id: correlationId,
        created_at: now,
      },
      {
        id: uid("aud"),
        stage: "DLQ",
        actor: "SYSTEM:N8N_ERROR_TRIGGER",
        action: "SENT_TO_DLQ",
        details: { workflow: "02-three-way-match-notify", node: "FastAPI 3-Way Reconcile" },
        correlation_id: correlationId,
        created_at: now,
      },
    ],
    created_at: now,
    updated_at: now,
  };

  const dlqItem: DLQEvent = {
    id: uid("dlq"),
    invoice_id: failedInv.id,
    correlation_id: correlationId,
    workflow_name: "02-three-way-match-notify",
    failed_node: "FastAPI 3-Way Reconcile",
    error_message:
      "RFC 9457 (422): Invoice total mismatch — Decimal audit rejected LLM output (expected 5310.00, reported 5999.00)",
    raw_payload: { invoice_id: failedInv.id, filename: failedInv.filename, retryable: false },
    replay_count: 0,
    resolved_at: null,
    created_at: now,
  };

  return {
    invoices: [failedInv, ...currentInvoices],
    dlqEvents: [dlqItem, ...currentDlq],
    selectedInvoiceId: failedInv.id,
    noticeTone: "error",
    noticeTitle: "422 Decimal Audit Rejected LLM Math -> Routed to DLQ",
    noticeDetail: "Decimal verifier caught 5310.00 vs 5999.00 mismatch before matching. Event persisted in DLQ.",
    correlationId,
  };
}

export function applySandboxDecision(
  invoice: InvoiceDetail,
  decision: "APPROVE" | "REJECT",
  role: ApproverRole,
  comment: string
): { updated?: InvoiceDetail; error?: string } {
  if (invoice.status !== "NEEDS_REVIEW") {
    return { error: "409 Conflict: Invoice nonce already consumed or state is no longer NEEDS_REVIEW." };
  }
  const amount = Number(invoice.computed_total ?? "0");
  const requiredRole = invoice.required_role ?? "FINANCE_ANALYST";

  if (ROLE_RANK[role] < ROLE_RANK[requiredRole] || amount > ROLE_LIMITS[role]) {
    return {
      error: `403 Forbidden: Role ${role} ceiling ($${ROLE_LIMITS[role].toLocaleString()}) cannot authorize $${amount.toLocaleString()} (requires ${requiredRole}).`,
    };
  }

  if (decision === "APPROVE" && invoice.match_breakdown?.lines.some(
    line => Number(line.billed_qty) > Math.min(Number(line.received_qty), Number(line.po_qty))
  )) {
    return { error: "409 Conflict: A posted receipt must cover every billed item." };
  }
  const now = new Date().toISOString();
  const nextStatus = decision === "APPROVE" ? "APPROVED_EXCEPTION" : "REJECTED";
  const updated: InvoiceDetail = {
    ...invoice,
    status: nextStatus,
    pending_approval_token: null,
    updated_at: now,
    audit_entries: [
      ...invoice.audit_entries,
      {
        id: uid("aud"),
        stage: "HITL_DECISION",
        actor: `${role}:tg-demo-operator`,
        action: nextStatus,
        details: { decision, comment, hmac_verified: true, nonce_consumed: true },
        correlation_id: invoice.correlation_id,
        created_at: now,
      },
    ],
  };
  return { updated };
}
