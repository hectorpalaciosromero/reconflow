"use client";

import type { InvoiceDetail } from "@/lib/types";
import { StatusBadge } from "./StatusBadge";

interface InvoiceLedgerTableProps {
  invoices: InvoiceDetail[];
  selectedId: string | null;
  onSelect: (id: string) => void;
}

export function InvoiceLedgerTable({
  invoices,
  selectedId,
  onSelect,
}: InvoiceLedgerTableProps) {
  if (invoices.length === 0) {
    return (
      <div className="rounded-lg border border-[#1F2733] bg-[#10141B] p-10 text-center">
        <p className="text-sm font-medium text-[#D2DCE8]">No matching invoices in ledger</p>
        <p className="mt-1 text-xs text-[#7D8B9D]">
          Run one of the 4 scenarios above or clear your correlation filter.
        </p>
      </div>
    );
  }

  return (
    <div className="overflow-hidden rounded-lg border border-[#1F2733] bg-[#10141B]">
      <div className="overflow-x-auto">
        <table className="w-full border-collapse text-left text-xs">
          <thead>
            <tr className="border-b border-[#1F2733] bg-[#0D1117] font-mono text-[11px] uppercase tracking-wider text-[#7D8B9D]">
              <th className="px-4 py-3 font-medium">Invoice / File</th>
              <th className="px-3 py-3 font-medium">PO Ref</th>
              <th className="px-3 py-3 font-medium">Extractor</th>
              <th className="px-3 py-3 text-right font-medium">Total</th>
              <th className="px-3 py-3 text-right font-medium">vs. PO</th>
              <th className="px-3 py-3 font-medium">Status</th>
              <th className="px-4 py-3 font-medium">X-Correlation-ID</th>
            </tr>
          </thead>
          <tbody className="divide-y divide-[#1A212C]">
            {invoices.map((inv) => {
              const isSelected = inv.id === selectedId;
              const varianceNum = Number(inv.variance_amount ?? "0");
              return (
                <tr
                  key={inv.id}
                  onClick={() => onSelect(inv.id)}
                  className={`cursor-pointer transition ${
                    isSelected
                      ? "bg-[#162032]"
                      : "hover:bg-[#141A23]"
                  }`}
                >
                  <td className="px-4 py-3">
                    <button type="button" aria-pressed={isSelected} onClick={(event) => {
                      event.stopPropagation();
                      onSelect(inv.id);
                    }} className="font-medium text-[#E6EDF3] hover:underline">
                      {inv.invoice_number ?? inv.filename}
                    </button>
                    <div className="font-mono text-[11px] text-[#7D8B9D]">
                      sha256:{inv.file_hash.slice(0, 12)}...
                    </div>
                  </td>
                  <td className="px-3 py-3 font-mono text-[#CBD5E1]">
                    {inv.po_number ?? "—"}
                  </td>
                  <td className="px-3 py-3">
                    <span
                      className={`inline-block rounded border px-1.5 py-0.5 font-mono text-[10px] ${
                        inv.extraction_source === "XML_UBL"
                          ? "border-emerald-500/30 bg-emerald-500/10 text-emerald-300"
                          : "border-violet-500/30 bg-violet-500/10 text-violet-300"
                      }`}
                    >
                      {inv.extraction_source ?? "PENDING"}
                    </span>
                  </td>
                  <td className="px-3 py-3 text-right font-mono tabular-nums text-[#E6EDF3]">
                    {inv.computed_total
                      ? `${inv.currency ?? "USD"} ${Number(inv.computed_total).toFixed(2)}`
                      : "—"}
                  </td>
                  <td
                    className={`px-3 py-3 text-right font-mono tabular-nums ${
                      varianceNum !== 0 ? "text-amber-300" : "text-[#8B98A9]"
                    }`}
                  >
                    {inv.variance_amount !== null
                      ? `${varianceNum > 0 ? "+" : ""}${varianceNum.toFixed(2)}`
                      : "—"}
                  </td>
                  <td className="px-3 py-3">
                    <StatusBadge status={inv.status} />
                  </td>
                  <td className="px-4 py-3 font-mono text-[11px] text-[#8B98A9]">
                    {inv.correlation_id}
                  </td>
                </tr>
              );
            })}
          </tbody>
        </table>
      </div>
    </div>
  );
}
