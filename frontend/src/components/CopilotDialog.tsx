"use client";

import { useEffect, useRef, useState } from "react";
import {
  ArrowRight, BookOpen, Check, CheckCircle2, ChevronRight, Clipboard, FileText,
  LoaderCircle, MessageSquare, PackageCheck, Sparkles, TriangleAlert, X,
} from "lucide-react";
import demo from "@/lib/copilot-demo.json";
import { fetchBackend } from "@/lib/backend";
import type { InvoiceDetail } from "@/lib/types";

type Report = typeof demo.reports[number];
type ReviewNote = { author: string; sku: string; order: string; text: string };

const stages = [
  { label: "Initial match", icon: FileText },
  { label: "Supplier email", icon: MessageSquare },
  { label: "Receipt posted", icon: PackageCheck },
];

async function requestReport(id: string, notes: ReviewNote[], useAI: boolean, signal: AbortSignal) {
  const response = await fetchBackend("/api/reconflow/invoices/" + encodeURIComponent(id) + "/investigate", {
    method: "POST", signal, cache: "no-store", headers: { "Content-Type": "application/json" },
    body: JSON.stringify({ notes, use_ai: useAI }),
  });
  if (!response.ok) {
    throw new Error(response.status === 409 ? "Reconcile this invoice before investigating."
      : "The investigation could not load. Check the API connection and try again.");
  }
  return await response.json() as Report;
}

function Brief({ report }: { report: Report }) {
  const [reference, setReference] = useState(report.sources.some((s) => s.id === "M1") ? "M1" : "R");
  const [copied, setCopied] = useState("");
  const source = report.sources.find((s) => s.id === reference);
  const viewer = useRef<HTMLDivElement>(null);

  function selectSource(id: string) {
    setReference(id);
    viewer.current?.scrollIntoView({ block: "nearest" });
  }

  async function copyDraft() {
    try {
      await navigator.clipboard.writeText(report.draft);
      setCopied("Copied");
    } catch {
      setCopied("Select text to copy");
    }
  }

  return (
    <>
      {report.notice && <p role="status" className="mb-4 text-sm text-amber-200">{report.notice}</p>}
      <div className="grid min-w-0 gap-5 md:grid-cols-[1.15fr_1fr]">
        <section aria-label="Findings" className="min-w-0">
          <h3 className="mb-2 font-mono text-[11px] tracking-widest text-slate-400 uppercase">Findings</h3>
          <div className="divide-y divide-slate-800 rounded-xl border border-slate-800 bg-[#111924]">
            {report.findings.map((finding, i) => (
              <div key={i} className="flex gap-3 px-4 py-3.5">
                {finding.tone === "attention" ? <TriangleAlert className="mt-0.5 shrink-0 text-amber-300" size={17} />
                  : finding.tone === "clear" ? <CheckCircle2 className="mt-0.5 shrink-0 text-teal-300" size={17} />
                    : <FileText className="mt-0.5 shrink-0 text-sky-300" size={17} />}
                <div className="min-w-0">
                  <h4 className="text-sm font-semibold text-white">{finding.title}</h4>
                  <p className="mt-1 text-[13px] leading-5 text-slate-300">{finding.text}</p>
                  <div className="mt-2.5 flex flex-wrap gap-1.5">
                    {finding.refs.map((id) => (
                      <button key={id} type="button" aria-pressed={id === reference}
                        aria-label={"Source " + id + " · " + finding.title}
                        onClick={() => selectSource(id)}
                        className="min-h-7 min-w-8 rounded border border-slate-700 px-2 font-mono text-[11px] text-slate-300 hover:border-teal-400 aria-pressed:border-teal-400/60 aria-pressed:bg-teal-400/10 aria-pressed:text-teal-200">
                        {id}
                      </button>
                    ))}
                  </div>
                </div>
              </div>
            ))}
          </div>
          <div className="mt-4 rounded-xl border border-teal-400/25 bg-teal-400/[.055] p-4">
            <p className="flex items-center gap-1.5 font-mono text-[11px] tracking-widest text-teal-300 uppercase">
              <ArrowRight size={14}/> Next step
            </p>
            <p className="mt-1.5 text-base font-medium text-teal-50">{report.action}</p>
          </div>
        </section>
        <div className="min-w-0 space-y-4">
          <div ref={viewer} className="scroll-mt-20">
            <label htmlFor="source-viewer" className="mb-2 flex items-center gap-2 font-mono text-[11px] tracking-widest text-slate-400 uppercase">
              <BookOpen size={14}/> Evidence · {report.sources.length} sources
            </label>
            <div className="rounded-xl border border-slate-800 bg-[#0a1019] p-3.5">
              <select id="source-viewer" value={reference} onChange={(e) => setReference(e.target.value)}
                className="w-full truncate rounded-md border border-slate-700 bg-[#121c29] p-2 text-xs text-slate-100">
                {report.sources.map((s) => <option key={s.id} value={s.id}>{s.id} · {s.title}</option>)}
              </select>
              <p aria-live="polite" className="mt-3 max-h-40 overflow-auto border-l-2 border-teal-400/60 pl-3 text-[13px] leading-5 whitespace-pre-line text-slate-300">
                {source?.text}
              </p>
            </div>
          </div>
          {report.draft && <section>
            <div className="mb-2 flex items-center justify-between gap-2">
              <h3 className="font-mono text-[11px] tracking-widest text-slate-400 uppercase">Draft · unsent</h3>
              <button type="button" onClick={copyDraft} className="flex min-h-7 items-center gap-1.5 text-xs text-teal-200 hover:underline">
                {copied === "Copied" ? <Check size={14}/> : <Clipboard size={14}/>}{copied || "Copy draft"}
              </button>
            </div>
            <p className="rounded-xl border border-slate-800 bg-[#111924] p-4 text-[13px] leading-5 whitespace-pre-line text-slate-200 select-text">
              {report.draft}
            </p>
          </section>}
          <details className="text-xs text-slate-400">
            <summary className="cursor-pointer py-1">Investigation steps</summary>
            <ol className="mt-1 flex flex-wrap items-center gap-1.5">
              {report.trace.map((step, i) => (
                <li key={i} className="flex items-center gap-1">{i > 0 && <ChevronRight size={12}/>}{step}</li>
              ))}
            </ol>
          </details>
        </div>
      </div>
    </>
  );
}

export function CopilotDialog({ invoice, onClose }: {
  invoice: InvoiceDetail | "demo"; onClose: () => void;
}) {
  const dialog = useRef<HTMLDialogElement>(null);
  const [stage, setStage] = useState(0);
  const live = invoice === "demo" ? null : invoice;
  const [report, setReport] = useState<Report | null>(null);
  const [error, setError] = useState("");
  const [busy, setBusy] = useState(Boolean(live));
  const [useAI, setUseAI] = useState(false);
  const [supplier, setSupplier] = useState("");
  const [warehouse, setWarehouse] = useState("");
  const skus = live?.match_breakdown?.lines.map((l) => l.sku) ?? [];
  const [sku, setSku] = useState(skus[0] ?? "");
  const activeRequest = useRef<AbortController | null>(null);
  const shown = live ? report : demo.reports[stage];

  useEffect(() => {
    const node = dialog.current!;
    node.showModal();
    return () => {
      activeRequest.current?.abort();
      node.close();
    };
  }, []);

  useEffect(() => {
    if (!live) return;
    const controller = new AbortController();
    activeRequest.current = controller;
    requestReport(live.id, [], false, controller.signal)
      .then((data) => { if (!controller.signal.aborted) setReport(data); })
      .catch((err: Error) => { if (!controller.signal.aborted) setError(err.message); })
      .finally(() => { if (!controller.signal.aborted) setBusy(false); });
    return () => controller.abort();
  }, [live]);

  async function review() {
    if (!live || busy) return;
    const controller = new AbortController();
    activeRequest.current = controller;
    setBusy(true);
    setError("");
    setReport(null);
    const notes = [{ author: "supplier", text: supplier.trim() }, { author: "warehouse", text: warehouse.trim() }]
      .filter((entry) => entry.text).map((entry) => ({ ...entry, sku, order: live.po_number ?? "" }));
    try {
      const result = await requestReport(live.id, notes, useAI && notes.length > 0, controller.signal);
      if (!controller.signal.aborted) setReport(result);
    } catch (err) {
      if (!controller.signal.aborted) setError(err instanceof Error ? err.message : "API unavailable");
    } finally {
      if (!controller.signal.aborted) setBusy(false);
    }
  }

  return (
    <dialog ref={dialog} onCancel={onClose} aria-labelledby="copilot-heading"
      className="m-auto max-h-[92dvh] w-[min(940px,96vw)] max-w-none overflow-y-auto rounded-2xl border border-[#2b394d] bg-[#0d131e] text-slate-100 shadow-2xl backdrop:bg-black/75 backdrop:backdrop-blur-sm [overflow-wrap:anywhere]">
      <header className="sticky top-0 z-10 flex items-center justify-between gap-2 border-b border-slate-800 bg-[#0d131e] px-4 py-3.5 sm:px-6">
        <div className="flex flex-wrap items-center gap-2.5">
          <Sparkles size={18} className="text-teal-300"/>
          <h2 id="copilot-heading" className="text-base font-semibold">ReconFlow Copilot</h2>
          <span className="rounded bg-slate-800 px-2 py-1 font-mono text-[10px] tracking-wide text-slate-300 uppercase">
            {!live ? "Sandbox · simulated" : busy ? "Investigating" : !shown ? "API error" :
              shown.mode === "gemini" ? "Gemini + rules" : shown.mode === "fallback" ? "Local fallback" : "Local rules"}
          </span>
        </div>
        <button type="button" aria-label="Close Copilot" onClick={onClose} className="shrink-0 rounded-lg p-2 text-slate-400 hover:bg-slate-800 hover:text-white"><X size={20}/></button>
      </header>
      <div className="p-4 sm:px-6">
        <p className="font-mono text-xs text-teal-200">
          {live ? live.invoice_number : demo.case.invoice} · {live ? live.po_number : demo.case.order}
        </p>
        <h3 className="mt-1 mb-4 text-xl font-semibold tracking-tight text-slate-50 sm:text-2xl">
          {live && live.status !== "NEEDS_REVIEW" ? "What did the match find?" : "What still needs review?"}
        </h3>
        {!live ? (
          <div role="group" aria-label="Simulated evidence" className="mb-5 grid gap-1 rounded-xl border border-slate-800 bg-[#070c13] p-1 sm:grid-cols-3">
            {stages.map(({ label, icon: Icon }, i) => (
              <button type="button" key={label} onClick={() => setStage(i)} aria-pressed={stage === i}
                className="flex min-h-10 items-center justify-center gap-2 rounded-lg text-[13px] text-slate-400 transition hover:text-white aria-pressed:bg-[#1b3038] aria-pressed:font-medium aria-pressed:text-teal-200">
                <Icon size={16}/>{i + 1}. {label}
              </button>
            ))}
          </div>
        ) : (
          <details className="mb-4 rounded-lg border border-slate-700 px-3.5 text-sm">
            <summary className="cursor-pointer py-3 text-teal-200">Review correspondence · optional</summary>
            <fieldset disabled={busy} className="mb-3 space-y-3">
              <label className="block text-xs text-slate-300">Item
                <select value={sku} onChange={(e) => {setSku(e.target.value); setSupplier(""); setWarehouse("");}}
                  className="ml-3 max-w-full rounded border border-slate-700 bg-slate-900 p-2 text-sm">
                  {skus.map((item) => <option key={item}>{item}</option>)}
                </select>
              </label>
              <div className="grid gap-3 sm:grid-cols-2">
                <label className="text-xs text-slate-300">Supplier statement
                  <textarea rows={2} value={supplier} maxLength={1200} onChange={(e) => setSupplier(e.target.value)}
                    className="mt-1 block w-full rounded-md border border-slate-700 bg-[#070c13] p-2 text-sm" />
                </label>
                <label className="text-xs text-slate-300">Warehouse statement
                  <textarea rows={2} value={warehouse} maxLength={1200} onChange={(e) => setWarehouse(e.target.value)}
                    className="mt-1 block w-full rounded-md border border-slate-700 bg-[#070c13] p-2 text-sm" />
                </label>
              </div>
              <label className="flex items-start gap-2 text-xs text-slate-300">
                <input type="checkbox" checked={useAI} onChange={(e) => setUseAI(e.target.checked)} className="mt-0.5 accent-teal-300"/>
                Send applicable notes to Gemini if enabled. Remove sensitive information first.
              </label>
              <button className="rounded-md bg-teal-300 px-3 py-2 text-sm font-medium text-slate-950" onClick={review}>Update findings</button>
            </fieldset>
          </details>
        )}
        {busy && <div role="status" className="flex items-center gap-2 py-8 text-sm text-slate-300"><LoaderCircle className="animate-spin" size={18}/> Checking the evidence…</div>}
        {error && <div role="alert" className="py-4 text-sm text-amber-200">{error} <button onClick={review} className="underline">Retry</button></div>}
        {shown && <Brief key={stage} report={shown}/>}
      </div>
      <footer className="bottom-0 flex flex-wrap items-center justify-between gap-2 border-t border-slate-800 bg-[#0d131e] px-4 py-2 text-xs text-slate-400 sm:sticky sm:px-6">
        <span>{live ? "Read only · Drafts stay unsent. Decisions remain with the reviewer." : "Simulated evidence · The original invoice stays unchanged."}</span>
        {!live && <button className="flex min-h-8 items-center gap-1.5 font-medium text-teal-200" onClick={() => setStage((stage+1)%3)}>
          {["Add supplier email", "Post simulated receipt", "Restart demo"][stage]} <ArrowRight size={14}/>
        </button>}
      </footer>
    </dialog>
  );
}
