"use client";

import { useCallback, useEffect, useMemo, useState } from "react";
import { AlertCircle, CheckCircle2, Info, TriangleAlert } from "lucide-react";
import {
  applySandboxDecision,
  createInitialSandboxInvoices,
  runSandboxScenario,
  SANDBOX_PURCHASE_ORDERS,
} from "@/lib/sandbox-engine";
import type {
  ApproverRole,
  ConsoleMode,
  DLQEvent,
  InvoiceDetail,
  PurchaseOrderSummary,
  ScenarioId,
  ToastNotice,
} from "@/lib/types";
import { fetchBackend, setReviewerKey } from "@/lib/backend";
import { ArchitectureDrawer } from "./ArchitectureDrawer";
import { CopilotDialog } from "./CopilotDialog";
import { DlqPanel } from "./DlqPanel";
import { InvoiceLedgerTable } from "./InvoiceLedgerTable";
import { TopCommandBar } from "./TopCommandBar";
import { TraceabilityInspector } from "./TraceabilityInspector";

const SAMPLE_CLEAN_XML = `<?xml version="1.0" encoding="UTF-8"?>
<Invoice xmlns="urn:oasis:names:specification:ubl:schema:xsd:Invoice-2"
         xmlns:cac="urn:oasis:names:specification:ubl:schema:xsd:CommonAggregateComponents-2"
         xmlns:cbc="urn:oasis:names:specification:ubl:schema:xsd:CommonBasicComponents-2">
  <cbc:ID>F001-LIVE-001</cbc:ID>
  <cbc:DocumentCurrencyCode>USD</cbc:DocumentCurrencyCode>
  <cac:OrderReference><cbc:ID>PO-2026-1001</cbc:ID></cac:OrderReference>
  <cac:AccountingSupplierParty>
    <cac:Party><cac:PartyTaxScheme><cbc:CompanyID>20601234567</cbc:CompanyID></cac:PartyTaxScheme></cac:Party>
  </cac:AccountingSupplierParty>
  <cac:TaxTotal><cbc:TaxAmount currencyID="USD">441.00</cbc:TaxAmount></cac:TaxTotal>
  <cac:LegalMonetaryTotal>
    <cbc:LineExtensionAmount currencyID="USD">2450.00</cbc:LineExtensionAmount>
    <cbc:PayableAmount currencyID="USD">2891.00</cbc:PayableAmount>
  </cac:LegalMonetaryTotal>
  <cac:InvoiceLine>
    <cbc:ID>1</cbc:ID>
    <cbc:InvoicedQuantity unitCode="NIU">50</cbc:InvoicedQuantity>
    <cbc:LineExtensionAmount currencyID="USD">1750.00</cbc:LineExtensionAmount>
    <cac:Item><cbc:Name>Industrial Steel Bearing 12mm</cbc:Name><cac:SellersItemIdentification><cbc:ID>SKU-BEARING-12</cbc:ID></cac:SellersItemIdentification></cac:Item>
    <cac:Price><cbc:PriceAmount currencyID="USD">35.00</cbc:PriceAmount></cac:Price>
  </cac:InvoiceLine>
  <cac:InvoiceLine>
    <cbc:ID>2</cbc:ID>
    <cbc:InvoicedQuantity unitCode="NIU">20</cbc:InvoicedQuantity>
    <cbc:LineExtensionAmount currencyID="USD">700.00</cbc:LineExtensionAmount>
    <cac:Item><cbc:Name>High-Pressure Hydraulic Seal</cbc:Name><cac:SellersItemIdentification><cbc:ID>SKU-SEAL-08</cbc:ID></cac:SellersItemIdentification></cac:Item>
    <cac:Price><cbc:PriceAmount currencyID="USD">35.00</cbc:PriceAmount></cac:Price>
  </cac:InvoiceLine>
</Invoice>`;

export function ReconFlowConsole({ initialDemo = false }: { initialDemo?: boolean }) {
  const [mode, setMode] = useState<ConsoleMode>("sandbox");
  const [requiresAuth, setRequiresAuth] = useState(false);
  const [account, setAccount] = useState<{
    name: string; role: ApproverRole; restricted: boolean; can_receive: boolean;
  } | null>(null);
  const [backendReachable, setBackendReachable] = useState(false);
  const [invoices, setInvoices] = useState<InvoiceDetail[]>(() =>
    createInitialSandboxInvoices()
  );
  const [dlqEvents, setDlqEvents] = useState<DLQEvent[]>([]);
  const [purchaseOrders, setPurchaseOrders] = useState<PurchaseOrderSummary[]>(
    SANDBOX_PURCHASE_ORDERS
  );
  const [selectedId, setSelectedId] = useState<string | null>("inv-seed-1001");
  const [activeTab, setActiveTab] = useState<"invoices" | "dlq" | "orders">("invoices");
  const [searchQuery, setSearchQuery] = useState("");
  const [archOpen, setArchOpen] = useState(false);
  const [investigation, setInvestigation] = useState<InvoiceDetail | "demo" | null>(
    initialDemo ? "demo" : null
  );
  const [busy, setBusy] = useState(false);
  const [notice, setNotice] = useState<ToastNotice | null>(null);

  const pushNotice = useCallback((next: Omit<ToastNotice, "id">) => {
    setNotice({ id: String(Date.now()), ...next });
  }, []);

  const loadLiveState = useCallback(async () => {
    const [invRes, dlqRes, poRes] = await Promise.all([
      fetchBackend("/api/reconflow/invoices", { cache: "no-store" }),
      fetchBackend("/api/reconflow/dlq", { cache: "no-store" }),
      fetchBackend("/api/reconflow/purchase-orders", { cache: "no-store" }),
    ]);

    if (!invRes.ok || !poRes.ok) throw new Error("Unable to load the ledger");
    if (invRes.ok) {
      const list = (await invRes.json()) as InvoiceDetail[];
      const detailed = await Promise.all(
        list.slice(0, 20).map(async (row) => {
          const detailRes = await fetchBackend(`/api/reconflow/invoices/${row.id}`, {
            cache: "no-store",
          });
          return detailRes.ok ? ((await detailRes.json()) as InvoiceDetail) : row;
        })
      );
      setInvoices(detailed);
      setSelectedId((prev) => prev ?? detailed[0]?.id ?? null);
    }
    if (dlqRes.ok) {
      setDlqEvents((await dlqRes.json()) as DLQEvent[]);
    } else setDlqEvents([]);
    if (poRes.ok) {
      setPurchaseOrders((await poRes.json()) as PurchaseOrderSummary[]);
    }
  }, []);

  useEffect(() => {
    let active = true;
    async function probe() {
      try {
        const res = await fetch("/api/health", { cache: "no-store" });
        if (!res.ok || !active) return;
        const data = (await res.json()) as { mode?: ConsoleMode; backendReachable?: boolean; requiresAuth?: boolean };
        const reachable = Boolean(data.backendReachable);
        setBackendReachable(reachable);
        setRequiresAuth(Boolean(data.requiresAuth));
        if (reachable && !initialDemo && !data.requiresAuth) {
          setMode("live");
          await loadLiveState();
        }
      } catch {
        setBackendReachable(false);
      }
    }
    void probe();
    return () => {
      active = false;
    };
  }, [initialDemo, loadLiveState]);

  const handleModeChange = useCallback(
    async (nextMode: ConsoleMode) => {
      if (nextMode === "live" && requiresAuth && !account) {
        pushNotice({ tone: "info", title: "Sign in to Live API", detail: "Use your reviewer access key below." });
        return;
      }
      setMode(nextMode);
      if (nextMode === "live") {
        await loadLiveState();
        pushNotice({
          tone: "info",
          title: "Connected to Live FastAPI Backend",
          detail: "Requests now execute against PostgreSQL, StoragePort, and n8n Queue Mode.",
        });
      } else {
        setReviewerKey("");
        setAccount(null);
        setSearchQuery("");
        setInvestigation(null);
        const seeded = createInitialSandboxInvoices();
        setInvoices(seeded);
        setDlqEvents([]);
        setPurchaseOrders(SANDBOX_PURCHASE_ORDERS);
        setSelectedId(seeded[0]?.id ?? null);
        pushNotice({
          tone: "info",
          title: "Switched to Deterministic Sandbox",
          detail: "All 4 scenarios run in-browser with zero backend setup required.",
        });
      }
    },
    [account, requiresAuth, loadLiveState, pushNotice]
  );

  async function login(form: HTMLFormElement) {
    setReviewerKey(String(new FormData(form).get("key") ?? ""));
    form.reset();
    setBusy(true);
    try {
      const response = await fetchBackend("/api/reconflow/me");
      if (!response.ok) throw new Error("Access denied");
      const user = await response.json();
      if (!user.role) throw new Error("Missing role");
      await loadLiveState();
      setAccount(user);
      setMode("live");
      setNotice(null);
    } catch {
      setReviewerKey("");
      pushNotice({ tone: "error", title: "Unable to sign in", detail: "Check your reviewer key and the API connection." });
    } finally {
      setBusy(false);
    }
  }

  const runLiveIngestAndReconcile = useCallback(
    async (
      file: File,
      correlationId: string,
      structuredOverride?: Record<string, unknown>,
      useQueue = false
    ) => {
      const form = new FormData();
      form.append("file", file);
      form.append("dispatch_workflow", String(useQueue));

      const ingestRes = await fetchBackend("/api/reconflow/ingest", {
        method: "POST",
        headers: { "X-Correlation-ID": correlationId },
        body: form,
      });

      const ingestBody = (await ingestRes.json()) as Record<string, unknown>;
      if (!ingestRes.ok) {
        pushNotice({
          tone: "error",
          title: `${ingestRes.status} ${String(ingestBody.title ?? "Ingestion Rejected")}`,
          detail: String(ingestBody.detail ?? "Ingestion failed"),
          correlationId,
        });
        await loadLiveState();
        return;
      }

      const invoiceId = String(ingestBody.invoice_id);
      if (useQueue && ingestBody.workflow_configured) {
        const state = String(ingestBody.status);
        pushNotice({
          tone: state === "AUTO_APPROVED" ? "success" : state === "FAILED" ? "error" : "warning",
          title: `Invoice · ${state}`,
          detail: state === "INGESTED" || state === "FAILED"
            ? "Check the processing queue and the invoice history." : "Processed by the local workflow.",
          correlationId,
        });
        await loadLiveState();
        setSelectedId(invoiceId);
        return;
      }
      const reconRes = await fetchBackend(`/api/reconflow/reconcile/${invoiceId}`, {
        method: "POST",
        headers: {
          "X-Correlation-ID": correlationId,
          ...(structuredOverride ? { "Content-Type": "application/json" } : {}),
        },
        body: structuredOverride ? JSON.stringify(structuredOverride) : undefined,
      });

      const reconBody = (await reconRes.json()) as Record<string, unknown>;
      if (!reconRes.ok) {
        pushNotice({
          tone: "error",
          title: `${reconRes.status} ${String(reconBody.title ?? "Validation Rejected")}`,
          detail: `${String(reconBody.detail ?? "Failed")}`,
          correlationId,
        });
      } else {
        const status = String(reconBody.status);
        pushNotice({
          tone: status === "AUTO_APPROVED" ? "success" : "warning",
          title: `Reconciled: ${status}`,
          detail: `Source ${String(reconBody.extraction_source)} · Variance ${String(reconBody.variance_amount)}`,
          correlationId,
        });
      }
      await loadLiveState();
      setSelectedId(invoiceId);
    },
    [loadLiveState, pushNotice]
  );

  const handleTriggerScenario = useCallback(
    async (scenario: ScenarioId) => {
      if (mode === "sandbox") {
        const outcome = runSandboxScenario(scenario, invoices, dlqEvents);
        setInvoices(outcome.invoices);
        setDlqEvents(outcome.dlqEvents);
        if (outcome.selectedInvoiceId) setSelectedId(outcome.selectedInvoiceId);
        setActiveTab("invoices");
        setSearchQuery("");
        pushNotice({
          tone: outcome.noticeTone,
          title: outcome.noticeTitle,
          detail: outcome.noticeDetail,
          correlationId: outcome.correlationId,
        });
        return;
      }

      setBusy(true);
      const corrId = `rf-live-${Date.now().toString(16).slice(-6)}`;
      try {
        if (scenario === "clean-xml") {
          const xmlUnique = SAMPLE_CLEAN_XML.replace(
            "F001-LIVE-001",
            `F001-${Math.floor(1000 + Math.random() * 8999)}`
          );
          const file = new File([xmlUnique], "clean_invoice.xml", { type: "application/xml" });
          await runLiveIngestAndReconcile(file, corrId);
        } else if (scenario === "duplicate-hash") {
          const dupFile = new File([SAMPLE_CLEAN_XML], "duplicate_clean.xml", {
            type: "application/xml",
          });
          await runLiveIngestAndReconcile(dupFile, corrId);
        } else if (scenario === "qty-mismatch") {
          const pdf = new File([`%PDF-1.4\n%Mismatch ${corrId}`], "02_qty_mismatch.pdf", {
            type: "application/pdf",
          });
          await runLiveIngestAndReconcile(pdf, corrId, {
            invoice_number: `F002-${Math.floor(1000 + Math.random() * 8999)}`,
            po_number: "PO-2026-1002",
            supplier_tax_id: "20559876543",
            currency: "USD",
            items: [
              {
                sku: "SKU-VALVE-40",
                description: "Pneumatic Control Valve 40mm",
                quantity: "100",
                unit_price: "45.00",
                line_total: "4500.00",
              },
            ],
            subtotal_amount: "4500.00",
            tax_amount: "810.00",
            total_amount: "5310.00",
            extraction_source: "STRUCTURED_PAYLOAD",
          });
        } else {
          const badPdf = new File([`%PDF-1.4\n%Halluc ${corrId}`], "03_math_error.pdf", {
            type: "application/pdf",
          });
          await runLiveIngestAndReconcile(badPdf, corrId, {
            invoice_number: "F002-HALLUC-99",
            po_number: "PO-2026-1002",
            supplier_tax_id: "20559876543",
            currency: "USD",
            items: [
              {
                sku: "SKU-VALVE-40",
                description: "Pneumatic Control Valve 40mm",
                quantity: "100",
                unit_price: "45.00",
                line_total: "4500.00",
              },
            ],
            subtotal_amount: "4500.00",
            tax_amount: "810.00",
            total_amount: "5999.00",
            extraction_source: "STRUCTURED_PAYLOAD",
          });
        }
      } finally {
        setBusy(false);
      }
    },
    [dlqEvents, invoices, mode, pushNotice, runLiveIngestAndReconcile]
  );

  const handleUploadFile = useCallback(
    async (file: File) => {
      const corrId = `rf-up-${Date.now().toString(16).slice(-6)}`;
      if (mode === "live") {
        setBusy(true);
        try {
          await runLiveIngestAndReconcile(file, corrId, undefined, true);
        } finally {
          setBusy(false);
        }
        return;
      }

      const bytes = await file.arrayBuffer();
      const digest = await crypto.subtle.digest("SHA-256", bytes);
      const hashHex = Array.from(new Uint8Array(digest))
        .map((b) => b.toString(16).padStart(2, "0"))
        .join("");

      const duplicate = invoices.find((inv) => inv.file_hash === hashHex);
      if (duplicate) {
        setSelectedId(duplicate.id);
        pushNotice({
          tone: "error",
          title: "409 Conflict: Duplicate SHA-256 Blocked",
          detail: `Uploaded file matches existing hash ${hashHex.slice(0, 14)}...`,
          correlationId: corrId,
        });
        return;
      }

      const isXml = file.name.toLowerCase().endsWith(".xml");
      const now = new Date().toISOString();
      const uploaded: InvoiceDetail = {
        id: `inv-${Date.now().toString(16)}`,
        file_hash: hashHex,
        filename: file.name,
        invoice_number: isXml ? "UBL-UPLOAD" : "PDF-UPLOAD",
        po_number: "PO-2026-1001",
        supplier_tax_id: "20601234567",
        currency: "USD",
        extraction_source: isXml ? "XML_UBL" : "GEMINI_FALLBACK",
        computed_total: "2891.00",
        variance_amount: "0.00",
        status: isXml ? "AUTO_APPROVED" : "NEEDS_REVIEW",
        correlation_id: corrId,
        storage_uri: `local://invoices/${hashHex}/${file.name}`,
        required_role: isXml ? null : "FINANCE_ANALYST",
        extracted_payload: { filename: file.name, size_bytes: file.size },
        match_breakdown: null,
        audit_entries: [
          {
            id: `aud-${Date.now()}`,
            stage: "INGESTION",
            actor: "SYSTEM:INGEST_GATEWAY",
            action: "CLAIM_CHECK_STORED",
            details: { file_hash: hashHex, size_bytes: file.size },
            correlation_id: corrId,
            created_at: now,
          },
        ],
        created_at: now,
        updated_at: now,
      };
      setInvoices((prev) => [uploaded, ...prev]);
      setSelectedId(uploaded.id);
      pushNotice({
        tone: "info",
        title: `Ingested ${file.name}`,
        detail: `Computed SHA-256 ${hashHex.slice(0, 16)}... in Sandbox.`,
        correlationId: corrId,
      });
    },
    [invoices, mode, pushNotice, runLiveIngestAndReconcile]
  );

  async function recordReceipt(invoiceId: string, data: FormData): Promise<boolean> {
    if (mode !== "live" || busy) return false;
    setBusy(true);
    try {
      const response = await fetchBackend(`/api/reconflow/invoices/${invoiceId}/receipts`, {
        method: "POST",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify(Object.fromEntries(data)),
      });
      const result = await response.json();
      if (!response.ok) {
        pushNotice({ tone: "error", title: "Receipt not posted", detail: result.detail ?? "Verify the receipt." });
        return false;
      }
      await loadLiveState();
      pushNotice({ tone: "success", title: `Receipt ${result.number} recorded`,
        detail: "Open Copilot to see the current balance. The original match is preserved." });
      return true;
    } catch {
      pushNotice({ tone: "error", title: "Check receipt history", detail: "Verify the record before submitting again." });
      return false;
    } finally {
      setBusy(false);
    }
  }

  const handleDecision = useCallback(
    async (
      invoiceId: string,
      decision: "APPROVE" | "REJECT",
      role: ApproverRole,
      comment: string
    ) => {
      const target = invoices.find((inv) => inv.id === invoiceId);
      if (!target) return;

      if (mode === "sandbox") {
        const res = applySandboxDecision(target, decision, role, comment);
        if (res.error) {
          pushNotice({
            tone: "error",
            title: "Authorization / State Rejected",
            detail: res.error,
            correlationId: target.correlation_id,
          });
          return;
        }
        if (res.updated) {
          setInvoices((prev) =>
            prev.map((row) => (row.id === invoiceId ? res.updated! : row))
          );
          pushNotice({
            tone: decision === "APPROVE" ? "success" : "warning",
            title: `HITL ${res.updated.status}`,
            detail: `Atomic state transition signed by ${role}. Nonce consumed.`,
            correlationId: target.correlation_id,
          });
        }
        return;
      }

      setBusy(true);
      try {
        const tokRes = await fetchBackend(`/api/reconflow/invoices/${invoiceId}/${account ? "review-token" : "sandbox-token"}`, {
          method: "POST",
        });
        const tokData = (await tokRes.json()) as { token?: string; detail?: string };
        if (!tokRes.ok || !tokData.token) {
          pushNotice({
            tone: "error",
            title: "Unable to start review",
            detail: tokData.detail ?? "Check invoice status",
            correlationId: target.correlation_id,
          });
          return;
        }

        const decRes = await fetchBackend(`/api/reconflow/invoices/${invoiceId}/decision`, {
          method: "POST",
          headers: {
            "Content-Type": "application/json",
            "X-Correlation-ID": target.correlation_id,
          },
          body: JSON.stringify({
            token: tokData.token,
            decision,
            approver_id: "console-operator",
            approver_role: role,
            comment,
          }),
        });
        const decData = (await decRes.json()) as { status?: string; detail?: string };
        if (!decRes.ok) {
          pushNotice({
            tone: "error",
            title: `${decRes.status} Decision Rejected`,
            detail: decData.detail ?? "HMAC or role validation failed",
            correlationId: target.correlation_id,
          });
        } else {
          pushNotice({
            tone: decision === "APPROVE" ? "success" : "warning",
            title: `HITL ${decData.status}`,
            detail: `Atomic decision committed by ${role}`,
            correlationId: target.correlation_id,
          });
          await loadLiveState();
        }
      } finally {
        setBusy(false);
      }
    },
    [account, invoices, loadLiveState, mode, pushNotice]
  );

  const handleReplayDlq = useCallback(
    async (eventId: string) => {
      if (mode === "sandbox") {
        const now = new Date().toISOString();
        setDlqEvents((prev) =>
          prev.map((ev) =>
            ev.id === eventId
              ? { ...ev, replay_count: ev.replay_count + 1, resolved_at: now }
              : ev
          )
        );
        pushNotice({
          tone: "success",
          title: "DLQ Replay Dispatched",
          detail: "Event re-queued to n8n worker and marked resolved.",
        });
        return;
      }

      setBusy(true);
      try {
        const res = await fetchBackend(`/api/reconflow/dlq/${eventId}/replay`, {
          method: "POST",
        });
        const data = await res.json();
        pushNotice({
          tone: !res.ok ? "error" : data.resolved_at ? "success" : "warning",
          title: data.resolved_at ? "Invoice processed" : "Incident is still open",
          detail: data.detail ?? (data.resolved_at ? "Confirmed against the invoice record." : "Review the workflow status before retrying."),
        });
        await loadLiveState();
      } finally {
        setBusy(false);
      }
    },
    [loadLiveState, mode, pushNotice]
  );

  const filteredInvoices = useMemo(() => {
    const q = searchQuery.trim().toLowerCase();
    if (!q) return invoices;
    return invoices.filter(
      (inv) =>
        inv.correlation_id.toLowerCase().includes(q) ||
        (inv.po_number ?? "").toLowerCase().includes(q) ||
        (inv.invoice_number ?? "").toLowerCase().includes(q) ||
        inv.file_hash.toLowerCase().includes(q) ||
        inv.status.toLowerCase().includes(q)
    );
  }, [invoices, searchQuery]);

  const selectedInvoice = useMemo(
    () => filteredInvoices.find((inv) => inv.id === selectedId) ?? filteredInvoices[0] ?? null,
    [filteredInvoices, selectedId]
  );

  const kpis = useMemo(() => {
    const auto = invoices.filter((i) => i.status === "AUTO_APPROVED").length;
    const review = invoices.filter((i) => i.status === "NEEDS_REVIEW").length;
    const xmlCount = invoices.filter((i) => i.extraction_source === "XML_UBL").length;
    return { total: invoices.length, auto, review, xmlCount, dlq: dlqEvents.length };
  }, [dlqEvents.length, invoices]);

  return (
    <div className="min-h-screen bg-[#090B0F] text-[#E6EDF3]">
      <TopCommandBar
        mode={mode}
        backendReachable={backendReachable}
        authenticated={Boolean(account)}
        restricted={Boolean(account?.restricted)}
        onModeChange={handleModeChange}
        searchQuery={searchQuery}
        onSearchChange={setSearchQuery}
        onTriggerScenario={handleTriggerScenario}
        onUploadFile={handleUploadFile}
        onOpenArchitecture={() => setArchOpen(true)}
        onOpenDemo={() => setInvestigation("demo")}
        busy={busy}
      />

      <main className="mx-auto max-w-[1440px] space-y-5 px-4 py-5 sm:px-6">
        {requiresAuth && (
          <div className="flex flex-wrap items-center justify-between gap-3 rounded-lg border border-slate-700 bg-slate-900 px-4 py-3 text-sm">
            {account ? <>
              <span>Signed in as {account.name} · {account.role}</span>
              <button type="button" className="text-teal-300" disabled={busy} onClick={() => handleModeChange("sandbox")}>Sign out</button>
            </> : <>
              <span>Sign in for live records. The sandbox uses sample data.</span>
              <form className="flex flex-wrap gap-3" onSubmit={(e) => { e.preventDefault(); void login(e.currentTarget); }}>
                <input type="password" name="key" autoComplete="off" required placeholder="Reviewer access key" aria-label="Reviewer access key"
                  className="rounded border border-slate-600 bg-slate-950 px-3 py-2"/>
                <button type="submit" disabled={busy} className="text-teal-300">Sign in</button>
              </form>
            </>}
          </div>
        )}
        {notice && (
          <div
            role="status"
            className={`flex items-start justify-between gap-3 rounded-md border px-4 py-3 text-xs ${
              notice.tone === "success"
                ? "border-emerald-500/35 bg-emerald-500/10 text-emerald-200"
                : notice.tone === "warning"
                ? "border-amber-500/35 bg-amber-500/10 text-amber-200"
                : notice.tone === "error"
                ? "border-rose-500/35 bg-rose-500/10 text-rose-200"
                : "border-blue-500/35 bg-blue-500/10 text-blue-200"
            }`}
          >
            <div className="flex items-start gap-2.5">
              {notice.tone === "success" && <CheckCircle2 className="mt-0.5 h-4 w-4 shrink-0" />}
              {notice.tone === "warning" && <TriangleAlert className="mt-0.5 h-4 w-4 shrink-0" />}
              {notice.tone === "error" && <AlertCircle className="mt-0.5 h-4 w-4 shrink-0" />}
              {notice.tone === "info" && <Info className="mt-0.5 h-4 w-4 shrink-0" />}
              <div>
                <div className="font-semibold">{notice.title}</div>
                <div className="mt-0.5 opacity-90">{notice.detail}</div>
              </div>
            </div>
            {notice.correlationId && (
              <span className="shrink-0 font-mono text-[11px] opacity-85">
                {notice.correlationId}
              </span>
            )}
          </div>
        )}

        {/* Compact KPI Strip */}
        <section
          aria-label="Reconciliation metrics"
          className="grid grid-cols-2 gap-3 sm:grid-cols-4"
        >
          <div className="rounded-lg border border-[#1F2733] bg-[#10141B] px-4 py-3">
            <div className="font-mono text-[11px] uppercase text-[#7D8B9D]">Processed Docs</div>
            <div className="mt-1 font-mono text-xl font-semibold tabular-nums text-white">
              {kpis.total}
            </div>
          </div>
          <div className="rounded-lg border border-[#1F2733] bg-[#10141B] px-4 py-3">
            <div className="font-mono text-[11px] uppercase text-[#7D8B9D]">Auto-Approved</div>
            <div className="mt-1 font-mono text-xl font-semibold tabular-nums text-emerald-300">
              {kpis.auto}
            </div>
          </div>
          <div className="rounded-lg border border-[#1F2733] bg-[#10141B] px-4 py-3">
            <div className="font-mono text-[11px] uppercase text-[#7D8B9D]">Pending HITL</div>
            <div className="mt-1 font-mono text-xl font-semibold tabular-nums text-amber-300">
              {kpis.review}
            </div>
          </div>
          <div className="rounded-lg border border-[#1F2733] bg-[#10141B] px-4 py-3">
            <div className="font-mono text-[11px] uppercase text-[#7D8B9D]">
              $0 XML / DLQ
            </div>
            <div className="mt-1 font-mono text-xl font-semibold tabular-nums text-[#E6EDF3]">
              {kpis.xmlCount} <span className="text-sm text-[#6E7C8F]">/</span>{" "}
              <span className={kpis.dlq > 0 ? "text-rose-300" : "text-[#8B98A9]"}>
                {kpis.dlq}
              </span>
            </div>
          </div>
        </section>

        {/* Sub-navigation Tabs */}
        <div className="flex flex-wrap items-center gap-2 border-b border-[#1F2733]">
          <button
            type="button"
            onClick={() => setActiveTab("invoices")}
            className={`border-b-2 px-3 py-2 font-mono text-xs transition ${
              activeTab === "invoices"
                ? "border-[#3B82F6] text-white"
                : "border-transparent text-[#8B98A9] hover:text-white"
            }`}
          >
            Invoice Ledger ({filteredInvoices.length})
          </button>
          <button
            type="button"
            onClick={() => setActiveTab("dlq")}
            className={`border-b-2 px-3 py-2 font-mono text-xs transition ${
              activeTab === "dlq"
                ? "border-[#3B82F6] text-white"
                : "border-transparent text-[#8B98A9] hover:text-white"
            }`}
          >
            Dead Letter Queue ({dlqEvents.length})
          </button>
          <button
            type="button"
            onClick={() => setActiveTab("orders")}
            className={`border-b-2 px-3 py-2 font-mono text-xs transition ${
              activeTab === "orders"
                ? "border-[#3B82F6] text-white"
                : "border-transparent text-[#8B98A9] hover:text-white"
            }`}
          >
            Reference POs & Receipts ({purchaseOrders.length})
          </button>
        </div>

        {activeTab === "invoices" && (
          <div className="grid gap-5 lg:grid-cols-12">
            <div className="min-w-0 lg:col-span-7">
              <InvoiceLedgerTable
                invoices={filteredInvoices}
                selectedId={selectedInvoice?.id ?? null}
                onSelect={setSelectedId}
              />
            </div>
            <div className="min-w-0 lg:col-span-5">
              <TraceabilityInspector
                key={selectedInvoice?.id}
                invoice={selectedInvoice}
                onInvestigate={mode === "live" && selectedInvoice?.match_breakdown?.lines?.length
                  ? () => setInvestigation(selectedInvoice)
                  : mode === "sandbox" && selectedInvoice?.invoice_number === "F002-000881"
                    && selectedInvoice.status === "NEEDS_REVIEW" ? () => setInvestigation("demo") : undefined}
                verifiedRole={account?.role}
                onReceive={mode === "live" && (!account || account.can_receive) ? recordReceipt : undefined}
                onDecision={handleDecision}
                busy={busy}
              />
            </div>
          </div>
        )}

        {activeTab === "dlq" && (
          <DlqPanel events={dlqEvents} onReplay={handleReplayDlq} busy={busy} />
        )}

        {activeTab === "orders" && (
          <div className="grid gap-3 md:grid-cols-3">
            {purchaseOrders.map((po) => (
              <div
                key={po.id}
                className="rounded-lg border border-[#1F2733] bg-[#10141B] p-4 font-mono text-xs"
              >
                <div className="flex items-center justify-between">
                  <span className="font-semibold text-white">{po.po_number}</span>
                  <span className="text-[#8B98A9]">{po.currency} {po.total_amount}</span>
                </div>
                <div className="mt-1 font-sans text-xs text-[#CBD5E1]">{po.supplier_name}</div>
                <div className="mt-0.5 text-[11px] text-[#7D8B9D]">Tax ID: {po.supplier_tax_id}</div>
                <div className="mt-3 border-t border-[#1A212C] pt-2.5 text-[11px] text-[#94A3B8]">
                  <div>Warehouse Goods Receipt:</div>
                  <pre className="mt-1 text-[#CBD5E1]">
                    {JSON.stringify(po.received_summary, null, 2)}
                  </pre>
                </div>
              </div>
            ))}
          </div>
        )}
      </main>

      <ArchitectureDrawer open={archOpen} onClose={() => setArchOpen(false)} />
      {investigation && (
        <CopilotDialog invoice={investigation} onClose={() => setInvestigation(null)} />
      )}
    </div>
  );
}
