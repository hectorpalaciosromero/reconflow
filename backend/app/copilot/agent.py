"""Bounded investigation. Facts, actions, drafts and role checks stay in application code."""
from typing import Literal

import httpx
from pydantic import BaseModel

from app.config import Settings
from app.copilot.cases import CaseFile, Investigation
from app.copilot.evidence import assess_with_gemini, classify
from app.copilot.knowledge import search_policy


class Source(BaseModel):
    id: str
    title: str
    text: str


class Finding(BaseModel):
    kind: str
    title: str
    text: str
    refs: list[str]
    tone: Literal["attention", "clear", "info"]


class Report(BaseModel):
    mode: Literal["rules", "gemini", "fallback"]
    notice: str = ""
    findings: list[Finding]
    sources: list[Source]
    action: str
    draft: str
    trace: list[str]


STEPS = {
    "unknown": ("Request receiving records", "The reason for the gap is unconfirmed.",
                "Please share the receiving record or confirm the outstanding quantity."),
    "reported": ("Verify delivery with the warehouse", "Delivery was reported, but a message cannot establish receipt.",
                 "A delivery was reported. Could you verify it and share the posted receipt number?"),
    "planned": ("Follow up on the shipment", "The supplier describes a future shipment.",
                "Please confirm the delivery date and share the receipt once posted."),
    "correction": ("Request a corrected invoice", "The supplier indicates that the invoice needs correction.",
                   "Please send the revised invoice and reference the original document."),
    "conflict": ("Compare both accounts", "The available statements disagree.",
                 "Please compare the delivery note with the receiving log and confirm the discrepancy."),
}


async def investigate(case: CaseFile, request: Investigation, settings: Settings) -> Report:
    gaps = [line for line in case.lines if line.pending > 0]
    flags = sorted(set(case.flags + [code for line in case.lines for code in line.flags]))
    mixed_currency = case.currency != case.order_currency or "CURRENCY_MISMATCH" in flags
    above = not mixed_currency and case.total > case.limit
    trace = ["Invoice", "Order", "Receipts"]
    sources = [
        Source(id="F", title=case.invoice, text=f"Invoice total {case.currency} {case.total:.2f}. "
               + " · ".join(f"{line.sku} × {line.billed}" for line in case.lines)),
        Source(id="O", title=case.order, text=f"Order total {case.order_currency} {case.order_total:.2f}. "
               + " · ".join(f"{line.sku} × {line.ordered}" for line in case.lines)),
        Source(id="R", title="Posted receipts", text=" · ".join(
            f"{r.number} — " + ", ".join(f"{sku} × {qty}" for sku, qty in r.quantities.items())
            for r in case.receipts) or "No posted receipt found."),
    ]
    for line in case.lines:
        if line.allocated_elsewhere:
            sources[2].text += (f" · {line.sku}: {line.allocated_elsewhere} already assigned "
                                f"to other approved invoices, {line.received} available.")
    # Domain-specific retrieval queries keep mandatory policies independent of message content.
    queries = ["approval limit", "order sku", "receipt evidence"]
    if gaps:
        queries.append("missing goods")
    if flags or mixed_currency:
        queries.append("other exceptions")
    policies = [search_policy(query, 1)[0] for query in queries]
    sources += [Source(id=p["id"], title=p["title"] + " · v" + p["version"], text=p["text"])
                for p in policies]
    trace.append("Policy search")
    notes = {f"M{i}": n for i, n in enumerate(request.notes, 1)
             if n.order == case.order and any(n.sku == g.sku for g in gaps)}
    sources += [Source(id=k, title=f"{v.author.title()} · {v.sku}", text=v.text) for k, v in notes.items()]
    mode = "rules"
    notice = ""
    findings: list[Finding] = []
    if request.notes and len(request.notes) != len(notes):
        notice = "Notes outside the open order or short items were excluded."
    if request.use_ai and not notes:
        notice = "No applicable notes. Only the recorded facts were checked."
    if notes:
        trace.append("Correspondence")
    # Bound cost and latency even when a form supplies notes for several SKUs.
    allow_ai = request.use_ai and len({n.sku for n in notes.values()}) == 1
    if request.use_ai and notes and not allow_ai:
        mode, notice = "fallback", "AI review is limited to one SKU per request. Local rules applied."
    tasks: list[tuple[str, str]] = []
    for line in gaps:
        related = {k: n for k, n in notes.items() if n.sku == line.sku}
        assessment = classify(related)
        if allow_ai and related:
            if not settings.copilot_gemini_enabled or not settings.gemini_api_key.strip():
                mode, notice = "fallback", "Gemini is not configured for Copilot. Local rules applied."
            else:
                try:
                    assessment = await assess_with_gemini(related, policies, settings)
                    if mode != "fallback":
                        mode = "gemini"
                    trace.append("Gemini")
                except (httpx.HTTPError, KeyError, IndexError, TypeError, ValueError):
                    mode, notice = "fallback", "Some AI results were unavailable or invalid. Local rules applied."
        action, context, question = STEPS[assessment.kind]
        label = "available after other approvals" if line.allocated_elsewhere else "recorded"
        tasks.append((action, f"{line.sku} — {line.billed} billed, {line.received} {label}. {question}"))
        amount = (f" {case.currency} {line.pending * line.unit_price:.2f} before tax."
                  if "MULTIPLE_UNIT_PRICES" not in line.flags else "")
        findings.append(Finding(
            kind=assessment.kind, tone="attention", title=f"{line.pending} pending · {line.sku}",
            text=f"{line.billed} billed, {line.received} {label}.{amount} {context}",
            refs=["F", "R", "P1", "P3", *(["P4"] if request.notes else []), *assessment.citations],
        ))
    if not gaps:
        findings.append(Finding(kind="covered", tone="clear", title="No receipt shortage",
                                text="Posted quantities cover the billed items.", refs=["F", "R", "P1", "P4"]))
    if flags:
        findings.append(Finding(kind="exceptions", tone="attention", title="Review additional exceptions",
                                text=" · ".join(flags), refs=["O", "F", "P5"]))
    role = case.required_role or "human review"
    if mixed_currency:
        findings.append(Finding(
            kind="currency", tone="attention", title="Verify currency before checking the limit",
            text=f"Invoice in {case.currency} · Order in {case.order_currency}. No conversion was applied.",
            refs=["F", "O", "P2", "P5"],
        ))
    else:
        findings.append(Finding(
            kind="limit" if above else "within_limit", tone="attention" if above else "clear",
            title="Above automatic limit" if above else "Within automatic limit",
            text=f"Total {case.currency} {case.total:,.2f} · Limit {case.currency} {case.limit:,.2f}."
                 + (f" Requires {role}." if case.status == "NEEDS_REVIEW" else ""),
            refs=["F", "O", "P2"],
        ))
    if case.receipts_changed:
        findings.append(Finding(kind="changed", tone="info", title="Receipts changed after matching",
                                text="Reconcile the updated records before a decision. The original match is unchanged.",
                                refs=["R", "O"]))
    if case.status != "NEEDS_REVIEW":
        action, draft = "No open review · " + case.status, ""
    elif mixed_currency:
        action, draft = "Verify invoice and order currencies", ""
    elif tasks:
        action = tasks[0][0] if len(tasks) == 1 else "Review each outstanding item"
        draft = f"Regarding {case.invoice} / {case.order}:\n" + "\n".join(text for _, text in tasks)
    elif flags:
        action, draft = "Check the flagged order and invoice fields", ""
    else:
        action = f"Route to {role}" if above else "Recheck the match with updated records"
        draft = f"Please review {case.invoice} against {case.order}. The posted quantities now cover the billed items."
    trace.append("Cross-check")
    return Report(mode=mode, notice=notice, findings=findings, sources=sources, action=action, draft=draft, trace=trace)
