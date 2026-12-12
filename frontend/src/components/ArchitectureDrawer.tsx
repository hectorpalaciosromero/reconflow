"use client";

import { useEffect } from "react";
import { X } from "lucide-react";

interface ArchitectureDrawerProps {
  open: boolean;
  onClose: () => void;
}

const TRADE_OFFS = [
  {
    title: "1. Killed Long-Lived n8n Wait Nodes",
    decision:
      "n8n executions run short and exit cleanly. Pending invoices persist as NEEDS_REVIEW in PostgreSQL; human callbacks trigger a separate atomic transition (UPDATE ... WHERE status = 'NEEDS_REVIEW').",
  },
  {
    title: "2. XML First — LLM Strictly as Fallback",
    decision:
      "Electronic UBL 2.1 XML invoices are parsed deterministically with defusedxml at $0 LLM cost. Gemini Structured Output runs only on unstructured PDFs/scans, and FastAPI audits every line with Decimal math.",
  },
  {
    title: "3. Signed HITL Callbacks (HMAC + Nonce + Role Ceiling)",
    decision:
      "Approval buttons embed an HMAC-SHA256 payload, TTL expiration, and single-use database nonce, enforced against approver spending ceilings (Analyst $5k / Manager $50k / CFO).",
  },
  {
    title: "4. Claim-Check StoragePort Without Choking Redis",
    decision:
      "Raw binaries write immediately to Local Disk (dev) or MinIO S3 (--profile prod) behind StoragePort. Only SHA-256 hashes and storage URIs travel across n8n Queue Mode and Redis.",
  },
];

export function ArchitectureDrawer({ open, onClose }: ArchitectureDrawerProps) {
  useEffect(() => {
    if (!open) return;
    const handleKey = (e: KeyboardEvent) => {
      if (e.key === "Escape") onClose();
    };
    window.addEventListener("keydown", handleKey);
    return () => window.removeEventListener("keydown", handleKey);
  }, [open, onClose]);

  if (!open) return null;

  return (
    <div
      className="fixed inset-0 z-50 flex items-center justify-center bg-black/75 p-4"
      role="dialog"
      aria-modal="true"
      aria-labelledby="arch-dialog-title"
    >
      <div className="max-h-[90vh] w-full max-w-3xl overflow-y-auto rounded-lg border border-[#263244] bg-[#0D1117] p-5 sm:p-6">
        <div className="flex items-start justify-between gap-4 border-b border-[#1F2733] pb-4">
          <div>
            <h2 id="arch-dialog-title" className="text-base font-semibold text-white">
              ReconFlow Architecture & Engineering Trade-offs
            </h2>
            <p className="mt-1 text-xs text-[#8B98A9]">
              Separation of concerns between orchestration, extraction, and deterministic accounting.
            </p>
          </div>
          <button
            type="button"
            onClick={onClose}
            aria-label="Close architecture modal"
            className="rounded p-1.5 text-[#8B98A9] hover:bg-[#1A212C] hover:text-white"
          >
            <X className="h-4 w-4" />
          </button>
        </div>

        <pre className="mt-4 overflow-x-auto rounded border border-[#1F2733] bg-[#090B0F] p-3.5 font-mono text-[11px] leading-relaxed text-[#CBD5E1]">
{`[Next.js 16 BFF / External Channel]
         │  multipart + X-Correlation-ID
         ▼
[FastAPI Ingest Gateway] ──► StoragePort (Local dev | MinIO S3 prod)
         │  SHA-256 dedup + Claim-Check URI
         ▼
[n8n Queue Mode: main + Redis + worker]
   ├─► 01-invoice-ingestion    ──► UBL XML ($0) | Gemini PDF Fallback
   ├─► 02-three-way-match      ──► PO vs Goods Receipt vs Invoice (Decimal)
   ├─► 03-hitl-decision        ──► HMAC + Nonce + Role Ceiling -> Atomic UPDATE
   └─► 04-dlq-error-handler    ──► Error Trigger -> dead_letter_events + Replay`}
        </pre>

        <div className="mt-5 grid gap-3 sm:grid-cols-2">
          {TRADE_OFFS.map((item) => (
            <div
              key={item.title}
              className="rounded-md border border-[#1F2733] bg-[#10141B] p-3.5"
            >
              <h3 className="text-xs font-semibold text-[#E6EDF3]">{item.title}</h3>
              <p className="mt-1.5 text-xs leading-relaxed text-[#94A3B8]">{item.decision}</p>
            </div>
          ))}
        </div>
      </div>
    </div>
  );
}
