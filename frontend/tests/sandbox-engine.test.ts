import assert from "node:assert/strict";
import test from "node:test";
import {
  applySandboxDecision,
  createInitialSandboxInvoices,
  runSandboxScenario,
} from "../src/lib/sandbox-engine.ts";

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
});

test("applySandboxDecision enforces role ceiling and blocks double-click replay", () => {
  const initial = createInitialSandboxInvoices();
  const mismatch = runSandboxScenario("qty-mismatch", initial, []).invoices[0];

  // Analyst ceiling ($5,000) cannot approve $5,310
  const rejectedRole = applySandboxDecision(mismatch, "APPROVE", "FINANCE_ANALYST", "try analyst");
  assert.ok(rejectedRole.error?.includes("403 Forbidden"));

  // Finance Manager approves cleanly
  const approved = applySandboxDecision(mismatch, "APPROVE", "FINANCE_MANAGER", "verified dock");
  assert.equal(approved.error, undefined);
  assert.equal(approved.updated?.status, "APPROVED_EXCEPTION");

  // Re-submitting against already-transitioned invoice fails with 409 Conflict
  const replay = applySandboxDecision(approved.updated!, "APPROVE", "FINANCE_MANAGER", "double click");
  assert.ok(replay.error?.includes("409 Conflict"));
});
