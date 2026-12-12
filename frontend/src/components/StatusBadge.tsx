import type { InvoiceStatus } from "@/lib/types";

const STATUS_STYLES: Record<string, string> = {
  AUTO_APPROVED: "border-emerald-500/30 bg-emerald-500/10 text-emerald-300",
  APPROVED_EXCEPTION: "border-emerald-500/30 bg-emerald-500/10 text-emerald-300",
  NEEDS_REVIEW: "border-amber-500/35 bg-amber-500/12 text-amber-300",
  REJECTED: "border-rose-500/35 bg-rose-500/12 text-rose-300",
  FAILED: "border-rose-500/35 bg-rose-500/12 text-rose-300",
  INGESTED: "border-sky-500/30 bg-sky-500/10 text-sky-300",
};

interface StatusBadgeProps {
  status: InvoiceStatus | string;
}

export function StatusBadge({ status }: StatusBadgeProps) {
  const classes =
    STATUS_STYLES[status] ?? "border-slate-600/40 bg-slate-800/60 text-slate-300";

  return (
    <span
      className={`inline-flex items-center gap-1.5 rounded border px-2 py-0.5 font-mono text-[11px] font-medium tracking-tight ${classes}`}
    >
      <span className="h-1.5 w-1.5 rounded-full bg-current" aria-hidden="true" />
      {status}
    </span>
  );
}
