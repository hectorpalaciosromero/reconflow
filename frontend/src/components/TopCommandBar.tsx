"use client";

import { useRef } from "react";
import {
  AlertTriangle,
  CopyCheck,
  FileCheck2,
  Layers,
  Search,
  ShieldAlert,
  Upload,
  Sparkles,
} from "lucide-react";
import type { ConsoleMode, ScenarioId } from "@/lib/types";

interface TopCommandBarProps {
  mode: ConsoleMode;
  backendReachable: boolean;
  authenticated: boolean;
  restricted: boolean;
  onModeChange: (nextMode: ConsoleMode) => void;
  searchQuery: string;
  onSearchChange: (value: string) => void;
  onTriggerScenario: (scenario: ScenarioId) => void;
  onUploadFile: (file: File) => void;
  onOpenArchitecture: () => void;
  onOpenDemo: () => void;
  busy: boolean;
}

export function TopCommandBar({
  mode,
  backendReachable,
  authenticated,
  restricted,
  onModeChange,
  searchQuery,
  onSearchChange,
  onTriggerScenario,
  onUploadFile,
  onOpenArchitecture,
  onOpenDemo,
  busy,
}: TopCommandBarProps) {
  const fileInputRef = useRef<HTMLInputElement | null>(null);

  return (
    <header className="border-b border-[#1F2733] bg-[#0B0E14]">
      <div className="mx-auto flex max-w-[1440px] flex-col gap-4 px-4 py-4 sm:px-6">
        <div className="flex flex-wrap items-center justify-between gap-3">
          <div className="flex items-center gap-3">
            <div className="flex h-9 w-9 items-center justify-center rounded-md border border-[#263244] bg-[#111722] font-mono text-sm font-semibold text-[#3B82F6]">
              RF
            </div>
            <div>
              <div className="flex flex-wrap items-center gap-2.5">
                <h1 className="text-base font-semibold tracking-tight text-[#F0F4F8]">
                  ReconFlow
                </h1>
                <span
                  className={`inline-flex items-center gap-1.5 rounded-full border px-2.5 py-0.5 font-mono text-[11px] ${
                    mode === "live"
                      ? "border-emerald-500/35 bg-emerald-500/10 text-emerald-300"
                      : "border-blue-500/35 bg-blue-500/10 text-blue-300"
                  }`}
                >
                  <span
                    className={`h-1.5 w-1.5 rounded-full ${
                      mode === "live" ? "bg-emerald-400" : "bg-blue-400"
                    }`}
                  />
                  {mode === "live" ? "LIVE BACKEND" : "SANDBOX ENGINE"}
                </span>
              </div>
              <p className="text-xs text-[#8B98A9]">
                Invoice reconciliation · Orders, receipts and exceptions
              </p>
            </div>
          </div>

          <div className="flex flex-wrap items-center gap-2">
            <button
              type="button"
              onClick={onOpenDemo}
              className="inline-flex min-h-9 items-center gap-2 rounded-md border border-teal-300/40 bg-teal-400/10 px-3 text-xs font-semibold text-teal-200 transition hover:bg-teal-400/20"
            >
              <Sparkles size={15} /> Try Copilot
            </button>
            <div
              className="inline-flex rounded-md border border-[#1F2733] bg-[#10141B] p-0.5 text-xs"
              role="group"
              aria-label="Execution mode"
            >
              <button
                type="button"
                onClick={() => onModeChange("sandbox")}
                disabled={busy}
                className={`rounded px-2.5 py-1 font-mono text-[11px] transition focus-visible:outline-2 focus-visible:outline-offset-2 focus-visible:outline-[#3B82F6] ${
                  mode === "sandbox"
                    ? "bg-[#1D283A] text-white"
                    : "text-[#8B98A9] hover:text-white"
                }`}
              >
                Sandbox
              </button>
              <button
                type="button"
                disabled={!backendReachable || busy}
                title={
                  backendReachable
                    ? "Connect to local Docker FastAPI backend"
                    : "Start docker compose to enable Live backend"
                }
                onClick={() => onModeChange("live")}
                className={`rounded px-2.5 py-1 font-mono text-[11px] transition focus-visible:outline-2 focus-visible:outline-offset-2 focus-visible:outline-[#3B82F6] disabled:cursor-not-allowed disabled:opacity-40 ${
                  mode === "live"
                    ? "bg-emerald-600/25 text-emerald-200"
                    : "text-[#8B98A9] hover:text-white"
                }`}
              >
                Live API
              </button>
            </div>

            <button
              type="button"
              onClick={onOpenArchitecture}
              className="inline-flex min-h-[36px] items-center gap-1.5 rounded-md border border-[#263244] bg-[#111722] px-3 py-1.5 text-xs font-medium text-[#D2DCE8] transition hover:border-[#3B82F6]/60 hover:text-white focus-visible:outline-2 focus-visible:outline-offset-2 focus-visible:outline-[#3B82F6]"
            >
              <Layers className="h-3.5 w-3.5 text-[#3B82F6]" />
              Architecture & Trade-offs
            </button>
          </div>
        </div>

        <div className="flex flex-col gap-2.5 lg:flex-row lg:items-center lg:justify-between">
          <div className="flex flex-wrap items-center gap-2">
            {!(authenticated && mode === "live") && <>
            <span className="mr-1 font-mono text-[11px] uppercase tracking-wider text-[#6E7C8F]">
              Simulate:
            </span>
            <button
              type="button"
              disabled={busy}
              onClick={() => onTriggerScenario("clean-xml")}
              className="inline-flex min-h-[36px] items-center gap-1.5 rounded-md border border-emerald-500/30 bg-emerald-500/10 px-3 py-1.5 text-xs font-medium text-emerald-200 transition hover:bg-emerald-500/20 disabled:opacity-50"
            >
              <FileCheck2 className="h-3.5 w-3.5" />
              1. Clean XML ($0 AI)
            </button>
            <button
              type="button"
              disabled={busy}
              onClick={() => onTriggerScenario("qty-mismatch")}
              className="inline-flex min-h-[36px] items-center gap-1.5 rounded-md border border-amber-500/30 bg-amber-500/10 px-3 py-1.5 text-xs font-medium text-amber-200 transition hover:bg-amber-500/20 disabled:opacity-50"
            >
              <AlertTriangle className="h-3.5 w-3.5" />
              2. 3-Way Mismatch PDF
            </button>
            <button
              type="button"
              disabled={busy}
              onClick={() => onTriggerScenario("duplicate-hash")}
              className="inline-flex min-h-[36px] items-center gap-1.5 rounded-md border border-[#2B3648] bg-[#131923] px-3 py-1.5 text-xs font-medium text-[#D2DCE8] transition hover:border-slate-500 disabled:opacity-50"
            >
              <CopyCheck className="h-3.5 w-3.5 text-sky-400" />
              3. Duplicate SHA-256
            </button>
            <button
              type="button"
              disabled={busy}
              onClick={() => onTriggerScenario("math-hallucination")}
              className="inline-flex min-h-[36px] items-center gap-1.5 rounded-md border border-rose-500/30 bg-rose-500/10 px-3 py-1.5 text-xs font-medium text-rose-200 transition hover:bg-rose-500/20 disabled:opacity-50"
            >
              <ShieldAlert className="h-3.5 w-3.5" />
              4. Math Error / DLQ
            </button>

            </>}
            <input
              ref={fileInputRef}
              type="file"
              accept=".xml,.pdf"
              className="sr-only"
              onChange={(event) => {
                const selected = event.target.files?.[0];
                if (selected) {
                  onUploadFile(selected);
                  event.target.value = "";
                }
              }}
            />
            <button
              type="button"
              disabled={busy || restricted}
              onClick={() => fileInputRef.current?.click()}
              className="inline-flex min-h-[36px] items-center gap-1.5 rounded-md border border-[#3B82F6]/40 bg-[#3B82F6]/15 px-3 py-1.5 text-xs font-medium text-blue-200 transition hover:bg-[#3B82F6]/25 disabled:opacity-50"
            >
              <Upload className="h-3.5 w-3.5" />
              Upload .xml / .pdf
            </button>
          </div>

          <div className="relative w-full lg:w-72">
            <Search className="pointer-events-none absolute top-1/2 left-2.5 h-3.5 w-3.5 -translate-y-1/2 text-[#6E7C8F]" />
            <input
              type="search"
              value={searchQuery}
              onChange={(e) => onSearchChange(e.target.value)}
              placeholder="Filter X-Correlation-ID, PO, Hash..."
              aria-label="Filter invoices by correlation ID, PO number, or hash"
              className="h-9 w-full rounded-md border border-[#1F2733] bg-[#10141B] pr-3 pl-8 font-mono text-xs text-[#E6EDF3] placeholder-[#6E7C8F] focus:border-[#3B82F6] focus:outline-none"
            />
          </div>
        </div>
      </div>
    </header>
  );
}
