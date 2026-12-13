import assert from "node:assert/strict";
import test from "node:test";
import demo from "../src/lib/copilot-demo.json" with { type: "json" };
import {
  applySandboxDecision,
  createInitialSandboxInvoices,
  runSandboxScenario,
} from "../src/lib/sandbox-engine.ts";

test("Copilot follows the ledger and distinguishes email from posted receipt", () => {
  const invoice = runSandboxScenario("qty-mismatch", [], []).invoices[0];
  assert.equal(demo.case.invoice, invoice.invoice_number);
  assert.equal(demo.case.order, invoice.po_number);
  assert.equal(demo.case.total, invoice.computed_total);
  assert.equal(demo.case.lines[0].received, invoice.match_breakdown?.lines[0].received_qty);
  assert.deepEqual(demo.reports.map((report) => report.findings[0].kind),
    ["unknown", "reported", "covered"]);
  for (const report of demo.reports) {
    assert.equal(report.mode, "rules");
    assert.ok(report.findings.some((finding) => finding.kind === "limit"));
    for (const finding of report.findings) {
      for (const ref of finding.refs) {
        assert.ok(report.sources.some((source) => source.id === ref));
      }
    }
  }
  assert.equal(demo.reports[0].findings[0].title, demo.reports[1].findings[0].title);
  assert.match(demo.reports[2].action, /FINANCE_MANAGER/);
  assert.ok(!JSON.stringify(demo).includes("approval_token"));
});

test("clean-xml scenario auto-approves with zero LLM usage", () => {
  const initial = createInitialSandboxInvoices();
  const outcome = runSandboxScenario("clean-xml", initial, []);

  assert.equal(outcome.invoices.length, initial.length + 1);
  const created = outcome.invoices[0];
  assert.equal(created.status, "AUTO_APPROVED");
  assert.equal(created.extraction_source, "XML_UBL");
  assert.equal(created.variance_amount, "0.00");
});

test("qty-mismatch scenario flags goods receipt shortage for FINANCE_MANAGER", () => {
  const initial = createInitialSandboxInvoices();
  const outcome = runSandboxScenario("qty-mismatch", initial, []);

  const flagged = outcome.invoices[0];
  assert.equal(flagged.status, "NEEDS_REVIEW");
  assert.equal(flagged.required_role, "FINANCE_MANAGER");
  assert.ok(flagged.match_breakdown?.discrepancies.includes("SKU-VALVE-40:QTY_EXCEEDS_GOODS_RECEIPT"));
});

test("duplicate-hash scenario blocks re-ingestion without adding rows", () => {
  const initial = createInitialSandboxInvoices();
  const outcome = runSandboxScenario("duplicate-hash", initial, []);

  assert.equal(outcome.invoices.length, initial.length);
  assert.equal(outcome.noticeTone, "error");
});

test("math-hallucination scenario marks invoice FAILED and appends DLQ event", () => {
  const initial = createInitialSandboxInvoices();
  const outcome = runSandboxScenario("math-hallucination", initial, []);

  assert.equal(outcome.invoices[0].status, "FAILED");
  assert.equal(outcome.dlqEvents.length, 1);
  assert.equal(outcome.dlqEvents[0].replay_count, 0);
  assert.equal(outcome.dlqEvents[0].raw_payload.retryable, false);
});

test("applySandboxDecision enforces role ceiling and blocks double-click replay", () => {
  const initial = createInitialSandboxInvoices();
  const mismatch = runSandboxScenario("qty-mismatch", initial, []).invoices[0];

  // Analyst ceiling ($5,000) cannot approve $5,310
  const rejectedRole = applySandboxDecision(mismatch, "APPROVE", "FINANCE_ANALYST", "try analyst");
  assert.ok(rejectedRole.error?.includes("403 Forbidden"));

  const short = applySandboxDecision(mismatch, "APPROVE", "FINANCE_MANAGER", "still short");
  assert.match(short.error ?? "", /posted receipt/);
  const covered = structuredClone(mismatch);
  covered.match_breakdown!.lines[0].received_qty = "100";
  const approved = applySandboxDecision(covered, "APPROVE", "FINANCE_MANAGER", "verified dock");
  assert.equal(approved.error, undefined);
  assert.equal(approved.updated?.status, "APPROVED_EXCEPTION");

  // Re-submitting against already-transitioned invoice fails with 409 Conflict
  const replay = applySandboxDecision(approved.updated!, "APPROVE", "FINANCE_MANAGER", "double click");
  assert.ok(replay.error?.includes("409 Conflict"));
});
