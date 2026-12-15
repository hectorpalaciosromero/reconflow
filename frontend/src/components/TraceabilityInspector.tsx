"use client";

import { useState } from "react";
import {
  CheckCircle2,
  Clock,
  Lock,
  Send,
  ShieldCheck,
  Sparkles,
  Terminal,
  XCircle,
} from "lucide-react";
import type { ApproverRole, InvoiceDetail } from "@/lib/types";
import { StatusBadge } from "./StatusBadge";

interface TraceabilityInspectorProps {
  verifiedRole?: ApproverRole;
  onReceive?: (invoiceId: string, data: FormData) => Promise<boolean>;
  invoice: InvoiceDetail | null;
  onInvestigate?: () => void;
  onDecision: (
    invoiceId: string,
    decision: "APPROVE" | "REJECT",
    role: ApproverRole,
    comment: string
  ) => Promise<void>;
  busy: boolean;
}

export function TraceabilityInspector({
  verifiedRole,
  onReceive,
  invoice,
  onInvestigate,
  onDecision,
  busy,
}: TraceabilityInspectorProps) {
  const [selectedRole, setSelectedRole] = useState<ApproverRole>("FINANCE_MANAGER");
  const [comment, setComment] = useState("");
  const [showRawJson, setShowRawJson] = useState(false);

  if (!invoice) {
    return (
      <aside className="rounded-lg border border-[#1F2733] bg-[#10141B] p-6 text-center">
        <p className="text-xs text-[#8B98A9]">
          Select an invoice from the ledger to inspect its 3-way match breakdown and correlation trace.
        </p>
      </aside>
    );
  }

  const breakdown = invoice.match_breakdown;

  return (
    <aside className="flex flex-col gap-4 rounded-lg border border-[#1F2733] bg-[#10141B] p-4 sm:p-5">
      <div className="flex flex-wrap items-start justify-between gap-2 border-b border-[#1F2733] pb-3.5">
        <div>
          <div className="flex items-center gap-2">
            <h2 className="font-mono text-sm font-semibold text-white">
              {invoice.invoice_number ?? invoice.filename}
            </h2>
            <StatusBadge status={invoice.status} />
          </div>
          <p className="mt-1 font-mono text-[11px] text-[#8B98A9]">
            X-Correlation-ID: <span className="text-[#CBD5E1]">{invoice.correlation_id}</span>
          </p>
        </div>
        <div className="text-right font-mono text-[11px] text-[#7D8B9D]">
          <div>Claim-Check URI</div>
          <div className="max-w-[210px] truncate text-[#CBD5E1]" title={invoice.storage_uri}>
            {invoice.storage_uri}
          </div>
        </div>
      </div>

      {/* 3-Way Match Matrix */}
      <section aria-label="3-Way Match Matrix">
        <h3 className="mb-2 font-mono text-[11px] uppercase tracking-wider text-[#8B98A9]">
          3-Way Match Matrix ({invoice.po_number ?? "No PO"})
        </h3>
        {breakdown && breakdown.lines.length > 0 ? (
          <div className="overflow-x-auto rounded border border-[#1F2733] bg-[#0B0E14]">
            <table className="w-full border-collapse text-left font-mono text-[11px]">
              <thead>
                <tr className="border-b border-[#1F2733] text-[#7D8B9D]">
                  <th className="px-2.5 py-2 font-medium">SKU</th>
                  <th className="px-2 py-2 text-right font-medium">PO</th>
                  <th className="px-2 py-2 text-right font-medium">Rec&apos;d</th>
                  <th className="px-2 py-2 text-right font-medium">Billed</th>
                  <th className="px-2.5 py-2 text-right font-medium">vs. received</th>
                </tr>
              </thead>
              <tbody className="divide-y divide-[#171D27] tabular-nums">
                {breakdown.lines.map((line) => {
                  const hasIssue = line.discrepancies.length > 0;
                  return (
                    <tr key={line.sku}>
                      <td className="px-2.5 py-2 text-[#E6EDF3]">
                        <div>{line.sku}</div>
                        {hasIssue && (
                          <div className="mt-0.5 text-[10px] text-amber-300">
                            {line.discrepancies.join(", ")}
                          </div>
                        )}
                      </td>
                      <td className="px-2.5 py-2 text-right text-[#94A3B8]">{line.po_qty}</td>
                      <td
                        className={`px-2.5 py-2 text-right ${
                          Number(line.billed_qty) > Number(line.received_qty)
                            ? "font-semibold text-amber-300"
                            : "text-emerald-300"
                        }`}
                      >
                        {line.received_qty}
                      </td>
                      <td className="px-2.5 py-2 text-right text-[#E6EDF3]">{line.billed_qty}</td>
                      <td
                        className={`px-2.5 py-2 text-right ${
                          Number(line.variance_amount) !== 0 ? "text-amber-300" : "text-[#94A3B8]"
                        }`}
                      >
                        {invoice.currency} {Number(line.variance_amount).toFixed(2)}
                      </td>
                    </tr>
                  );
                })}
              </tbody>
            </table>
          </div>
        ) : (
          <div className="rounded border border-[#1F2733] bg-[#0B0E14] px-3 py-2.5 font-mono text-[11px] text-[#7D8B9D]">
            No line-item breakdown available (halted prior to 3-way match).
          </div>
        )}
      </section>

      {onInvestigate && (
        <button type="button" onClick={onInvestigate} disabled={busy}
          className="flex min-h-11 items-center justify-center gap-2 rounded-md border border-teal-300/30 bg-teal-400/10 px-3 text-sm font-medium text-teal-200 hover:bg-teal-400/20 disabled:opacity-50">
          <Sparkles size={16} /> Investigate with Copilot
        </button>
      )}

      {onReceive && invoice.status === "NEEDS_REVIEW" && invoice.match_breakdown?.lines.some(
        line => Number(line.billed_qty) > Number(line.received_qty)
      ) && (
        <details className="rounded-lg border border-slate-700 bg-slate-900 px-3 text-sm">
          <summary className="cursor-pointer py-3 text-teal-200">Record a warehouse receipt</summary>
          <p className="mb-3 text-xs text-slate-400">
            Enter a verified delivery. Posting updates the receiving log and leaves the review open.
          </p>
          <form onSubmit={async (e) => {
            e.preventDefault();
            const form = e.currentTarget;
            if (await onReceive(invoice.id, new FormData(form))) form.reset();
          }}>
            <fieldset disabled={busy} className="mb-3 grid gap-3 text-xs text-slate-300 sm:grid-cols-2">
              <label>Item
                <select name="sku" required className="mt-1 w-full rounded border border-slate-700 bg-slate-950 p-2">
                  {invoice.match_breakdown.lines.filter(line => Number(line.billed_qty) > Number(line.received_qty))
                    .map(line => <option key={line.sku}>{line.sku}</option>)}
                </select>
              </label>
              <label>Quantity received
                <input type="number" name="quantity" step="0.0001" min="0.0001" required
                  className="mt-1 w-full rounded border border-slate-700 bg-slate-950 p-2" />
              </label>
              <label>Receipt number
                <input name="number" maxLength={64} required
                  className="mt-1 w-full rounded border border-slate-700 bg-slate-950 p-2" />
              </label>
              <label>Warehouse
                <input name="warehouse" maxLength={80} required
                  className="mt-1 w-full rounded border border-slate-700 bg-slate-950 p-2" />
              </label>
              <button type="submit" className="rounded-md bg-teal-300 px-3 py-2 font-medium text-slate-950">
                Post receipt
              </button>
            </fieldset>
          </form>
        </details>
      )}

      {invoice.status === "NEEDS_REVIEW" && (
        <section
          aria-label="Human-in-the-Loop Approval"
          className="rounded-md border border-amber-500/35 bg-[#15130E] p-3.5"
        >
          <div className="flex items-center justify-between gap-2">
            <div className="flex items-center gap-1.5 text-xs font-semibold text-amber-200">
              <Send className="h-3.5 w-3.5 text-amber-300" />
              {verifiedRole ? "Signed review" : "Signed HITL Callback (Telegram Simulation)"}
            </div>
            <span className="inline-flex items-center gap-1 rounded border border-amber-500/30 bg-amber-500/10 px-1.5 py-0.5 font-mono text-[10px] text-amber-300">
              <Lock className="h-2.5 w-2.5" />
              HMAC-SHA256 + Nonce
            </span>
          </div>

          <p className="mt-1.5 text-[11px] leading-relaxed text-[#D8CFC0]">
            {verifiedRole ? "The server checks your assigned role and current receipt balance."
              : "Choose a simulated role to test a signed decision."}
          </p>

          <div className="mt-3 grid gap-2 sm:grid-cols-2">
            <label className="flex flex-col gap-1 text-[11px] text-[#B8C2CF]">
              Approver Role
              <select
                disabled={Boolean(verifiedRole)}
                value={verifiedRole ?? selectedRole}
                onChange={(e) => setSelectedRole(e.target.value as ApproverRole)}
                className="h-8 rounded border border-[#2B3340] bg-[#0B0E14] px-2 font-mono text-[11px] text-white focus:border-[#3B82F6] focus:outline-none"
              >
                <option value="FINANCE_ANALYST">FINANCE_ANALYST (max $5,000)</option>
                <option value="FINANCE_MANAGER">FINANCE_MANAGER (max $50,000)</option>
                <option value="CFO">CFO (unlimited)</option>
              </select>
            </label>
            <label className="flex flex-col gap-1 text-[11px] text-[#B8C2CF]">
              Audit Note
              <input
                type="text"
                value={comment}
                placeholder="Add a verified observation"
                onChange={(e) => setComment(e.target.value)}
                className="h-8 rounded border border-[#2B3340] bg-[#0B0E14] px-2 text-xs text-white focus:border-[#3B82F6] focus:outline-none"
              />
            </label>
          </div>

          <div className="mt-3 flex flex-wrap gap-2">
            <button
              type="button"
              disabled={busy}
              onClick={() => onDecision(invoice.id, "APPROVE", verifiedRole ?? selectedRole, comment)}
              className="inline-flex min-h-[34px] items-center gap-1.5 rounded bg-emerald-600 px-3 py-1.5 text-xs font-medium text-white transition hover:bg-emerald-500 disabled:opacity-50"
            >
              <CheckCircle2 className="h-3.5 w-3.5" />
              Approve Exception
            </button>
            <button
              type="button"
              disabled={busy}
              onClick={() => onDecision(invoice.id, "REJECT", verifiedRole ?? selectedRole, comment)}
              className="inline-flex min-h-[34px] items-center gap-1.5 rounded border border-rose-500/40 bg-rose-500/15 px-3 py-1.5 text-xs font-medium text-rose-200 transition hover:bg-rose-500/25 disabled:opacity-50"
            >
              <XCircle className="h-3.5 w-3.5" />
              Reject invoice
            </button>
          </div>
        </section>
      )}

      {/* Audit Timeline */}
      <section aria-label="Audit Timeline">
        <div className="mb-2 flex items-center justify-between">
          <h3 className="font-mono text-[11px] uppercase tracking-wider text-[#8B98A9]">
            Immutable Audit Timeline
          </h3>
          <span className="inline-flex items-center gap-1 font-mono text-[10px] text-[#7D8B9D]">
            <ShieldCheck className="h-3 w-3 text-[#3B82F6]" />
            {invoice.audit_entries.length} events
          </span>
        </div>
        <ol className="space-y-2 border-l border-[#232D3B] pl-3">
          {invoice.audit_entries.map((entry) => (
            <li key={entry.id} className="relative text-xs">
              <span
                className="absolute top-1.5 -left-[16.5px] h-2 w-2 rounded-full border border-[#3B82F6] bg-[#090B0F]"
                aria-hidden="true"
              />
              <div className="flex flex-wrap items-center justify-between gap-2">
                <span className="font-mono text-[11px] font-medium text-[#E6EDF3]">
                  {entry.stage} · {entry.action}
                </span>
                <span className="inline-flex items-center gap-1 font-mono text-[10px] text-[#6E7C8F]">
                  <Clock className="h-2.5 w-2.5" />
                  <time dateTime={entry.created_at}>
                    {entry.created_at.endsWith("Z")
                      ? entry.created_at.slice(11, 19) + " UTC"
                      : new Date(entry.created_at).toLocaleTimeString()}
                  </time>
                </span>
              </div>
              <div className="font-mono text-[10px] text-[#7D8B9D]">{entry.actor}</div>
              <pre className="mt-1 overflow-x-auto rounded bg-[#0B0E14] px-2 py-1 font-mono text-[10px] text-[#9FB0C4]">
                {JSON.stringify(entry.details)}
              </pre>
            </li>
          ))}
        </ol>
      </section>

      {/* Structured Payload Toggle */}
      <div>
        <button
          type="button"
          onClick={() => setShowRawJson((prev) => !prev)}
          className="inline-flex items-center gap-1.5 font-mono text-[11px] text-[#8B98A9] hover:text-white"
        >
          <Terminal className="h-3.5 w-3.5 text-[#3B82F6]" />
          {showRawJson ? "Hide" : "Inspect"} Structured JSON Log & Payload
        </button>
        {showRawJson && (
          <pre className="mt-2 max-h-56 overflow-auto rounded border border-[#1F2733] bg-[#0B0E14] p-3 font-mono text-[11px] text-[#B7C5D6]">
            {JSON.stringify(
              {
                correlation_id: invoice.correlation_id,
                file_hash: invoice.file_hash,
                extraction_source: invoice.extraction_source,
                extracted_payload: invoice.extracted_payload,
              },
              null,
              2
            )}
          </pre>
        )}
      </div>
    </aside>
  );
}
