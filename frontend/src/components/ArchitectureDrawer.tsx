"use client";

import { useEffect } from "react";
import { X } from "lucide-react";

interface ArchitectureDrawerProps {
  open: boolean;
  onClose: () => void;
}

const TRADE_OFFS = [
  {
    title: "1. Short workflow runs",
    decision:
      "PostgreSQL stores pending invoices as NEEDS_REVIEW. A separate workflow applies the reviewer’s decision only if that status still holds.",
  },
  {
    title: "2. Extraction and verification",
    decision:
      "ReconFlow parses UBL XML locally and can use Gemini for PDF or image extraction. FastAPI checks line totals with Decimal and groups split lines by SKU before comparing quantities.",
  },
  {
    title: "3. Signed HITL Callbacks (HMAC + Nonce + Role Ceiling)",
    decision:
      "Approval buttons embed an HMAC-SHA256 payload, TTL expiration, and single-use database nonce, enforced against approver spending ceilings (Analyst $5k / Manager $50k / CFO).",
  },
  {
    title: "4. Document storage",
    decision:
      "Raw binaries write immediately to Local Disk (dev) or MinIO S3 (--profile prod) behind StoragePort. Only SHA-256 hashes and storage URIs travel across n8n Queue Mode and Redis.",
  },
  {
    title: "5. Copilot and evidence",
    decision:
      "Copilot compares the latest receipts with the original match. It links each finding to its sources and can ask Gemini to classify statements. Only posted receipts count toward the received quantity.",
  },
  {
    title: "6. Read-only MCP tools",
    decision:
      "A separate terminal agent can query one invoice, its order, receipts, event history, document references and policies. It checks citations against the tools used. Reviewers keep control of approvals.",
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
   └─► 04-dlq-error-handler    ──► Error Trigger -> dead_letter_events + Replay

[Copilot console] ──► FastAPI investigation ──► Case + policies + optional note review
[Terminal agent]  ──► Local MCP over stdio ──► Demo fixture or one local API case`}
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
