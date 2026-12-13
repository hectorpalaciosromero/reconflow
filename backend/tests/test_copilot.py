import asyncio
import json
from pathlib import Path
from uuid import uuid4

import httpx
import pytest
from sqlalchemy import select

from app.copilot.knowledge import search_policy
from app.gemini import response_text
from app.models import GoodsReceipt, PurchaseOrder
from app.services.gemini_extractor import GeminiExtractor

NOTE = {"order": "PO-2026-1002", "sku": "SKU-VALVE-40",
        "author": "supplier", "text": "We delivered the other twenty."}


@pytest.fixture()
def invoice(client):
    raw = (Path(__file__).resolve().parents[2] / "samples/02_qty_mismatch_payload.json").read_text()
    result = client.post("/api/v1/ingest", files={"file": ("test.pdf", b"%PDF-1.4 test", "application/pdf")},
                         data={"dispatch_workflow": "false"})
    path = "/api/v1/invoices/" + result.json()["invoice_id"]
    matched = client.post("/api/v1/reconcile/" + result.json()["invoice_id"], json=json.loads(raw))
    assert matched.json()["status"] == "NEEDS_REVIEW"
    return path


def test_projection_and_read_only_investigation(client, invoice):
    before = client.get(invoice).json()
    snapshot = client.get(invoice + "/case")
    assert snapshot.headers["cache-control"] == "no-store"
    assert snapshot.json()["lines"][0]["pending"] == "20"
    assert snapshot.json()["required_role"] == "FINANCE_MANAGER"
    response = client.post(invoice + "/investigate", json={"notes": [NOTE]})
    report = response.json()
    assert report["mode"] == "rules"
    assert [f["kind"] for f in report["findings"]] == ["reported", "limit"]
    assert "900.00" in report["findings"][0]["text"]
    assert "M1" in report["findings"][0]["refs"]
    assert "warehouse" in report["action"]
    assert client.get(invoice).json() == before
    for field in ("approval_token", "storage_uri", "file_hash", "supplier_tax_id", "nonce", "20559876543"):
        assert field not in snapshot.text + response.text


def test_currency_conflict_keeps_original_units_and_defers_limit(client):
    raw = (Path(__file__).resolve().parents[2] / "samples/02_qty_mismatch_payload.json").read_text()
    result = client.post("/api/v1/ingest", files={"file": ("pen.pdf", b"%PDF pen", "application/pdf")},
                         data={"dispatch_workflow": "false"})
    uid = result.json()["invoice_id"]
    match = client.post("/api/v1/reconcile/" + uid, json={**json.loads(raw), "currency": "PEN"})
    assert match.json()["status"] == "NEEDS_REVIEW"
    path = "/api/v1/invoices/" + uid
    snapshot = client.get(path + "/case").json()
    assert snapshot["currency"] == "PEN" and snapshot["order_currency"] == "USD"
    report = client.post(path + "/investigate", json={}).json()
    sources = {s["id"]: s["text"] for s in report["sources"]}
    assert "PEN 5310.00" in sources["F"] and "USD 5310.00" in sources["O"]
    assert report["action"] == "Verify invoice and order currencies"
    assert [f["kind"] for f in report["findings"]] == ["unknown", "exceptions", "currency"]
    assert all(ref in sources for f in report["findings"] for ref in f["refs"])


def test_new_receipt_preserves_total_limit_and_original_match(client, invoice, db_session):
    order = db_session.scalar(select(PurchaseOrder).where(PurchaseOrder.po_number == NOTE["order"]))
    db_session.add(GoodsReceipt(receipt_number="GR-SECOND", warehouse_location="WH-TEST", po_id=order.id,
                                received_items=[{"sku": NOTE["sku"], "quantity": "20"}]))
    db_session.commit()
    report = client.post(invoice + "/investigate", json={}).json()
    assert [f["kind"] for f in report["findings"]] == ["covered", "limit", "changed"]
    assert "FINANCE_MANAGER" in report["action"]
    assert client.get(invoice).json()["match_breakdown"]["lines"][0]["received_qty"] == "80"


def test_post_receipt_requires_permission_then_allows_verified_approval(client, invoice, test_settings):
    from tests.test_access import headers, user

    person = user("wh-test", "FINANCE_MANAGER", [NOTE["order"]])
    test_settings.reviewers = {"warehouse": person}
    auth = headers("wh-test")
    posting = dict(number="GR-SECOND", sku=NOTE["sku"], warehouse="Callao", quantity=20)
    url = invoice + "/receipts"
    assert client.post(url, json=posting, headers=auth).status_code == 403
    person.can_receive = True
    assert client.post(url, json={**posting, "quantity": 21}, headers=auth).status_code == 409
    assert client.post(url, json={**posting, "quantity": 10}, headers=auth).status_code == 201
    assert client.post(url, json={**posting, "quantity": 10}, headers=auth).status_code == 409
    assert client.post(url, json={**posting, "number": "GR-3", "quantity": 10}, headers=auth).status_code == 201
    assert client.get(invoice + "/case", headers=auth).json()["lines"][0]["pending"] == "0"
    assert client.get(invoice, headers=auth).json()["status"] == "NEEDS_REVIEW"
    token = client.post(invoice + "/review-token", headers=auth).json()["token"]
    result = client.post(invoice + "/decision", headers=auth, json={
        "decision": "APPROVE", "token": token, "approver_id": "ignored", "approver_role": "FINANCE_MANAGER"})
    assert result.json()["status"] == "APPROVED_EXCEPTION"
    assert client.post(url, json=posting, headers=auth).status_code == 409


def test_unknown_not_ready_and_invalid_inputs(client, invoice):
    assert client.get(f"/api/v1/invoices/{uuid4()}/case").status_code == 404
    new = client.post("/api/v1/ingest", files={"file": ("new.pdf", b"new", "application/pdf")},
                      data={"dispatch_workflow": "false"})
    assert client.get("/api/v1/invoices/" + new.json()["invoice_id"] + "/case").status_code == 409
    for invalid in ({"decision": "APPROVE"}, {"notes": [NOTE] * 7},
                    {"notes": [{**NOTE, "text": "x" * 1201}]}):
        assert client.post(invoice + "/investigate", json=invalid).status_code == 422


def test_scope_and_explicit_opt_in(client, invoice, monkeypatch, test_settings):
    async def forbidden(*args, **kwargs):
        pytest.fail("Unexpected external request")

    monkeypatch.setattr(httpx.AsyncClient, "post", forbidden)
    test_settings.gemini_api_key = "test"
    payload = {"notes": [NOTE], "use_ai": True}
    assert client.post(invoice + "/investigate", json=payload).json()["mode"] == "fallback"
    test_settings.copilot_gemini_enabled = True
    assert client.post(invoice + "/investigate", json={"notes": [NOTE]}).json()["mode"] == "rules"
    payload["notes"] = [{**NOTE, "order": "OTHER"}, {**NOTE, "sku": "OTHER"}]
    report = client.post(invoice + "/investigate", json=payload).json()
    assert report["findings"][0]["kind"] == "unknown"
    assert all(not src["id"].startswith("M") for src in report["sources"])


@pytest.mark.parametrize("result, mode", [
    ({"kind": "reported", "citations": ["M1"]}, "gemini"),
    ({"kind": "reported", "citations": ["M999"]}, "fallback"),
    ({"kind": "conflict", "citations": ["M1"]}, "fallback"),
    ({"kind": "approve", "citations": ["M1"]}, "fallback"),
    ({"kind": "reported", "citations": [], "amount": 0}, "fallback"),
    (None, "fallback"),
])
def test_gemini_contract_keeps_decisions_local(client, invoice, monkeypatch, test_settings, result, mode):
    test_settings.copilot_gemini_enabled = True
    test_settings.gemini_api_key = "test-only"
    raw = json.dumps(result)

    async def simulate(self, url, *, headers, json):
        assert "test-only" not in url
        assert headers["x-goog-api-key"] == "test-only"
        assert "F002" not in str(json) and NOTE["order"] not in str(json)
        assert "5310" not in str(json) and "Receipt evidence" in str(json)
        if result is None:
            raise httpx.ReadTimeout("timeout")
        return httpx.Response(200, request=httpx.Request("POST", url),
                              json={"candidates": [{"content": {"parts": [{"text": raw}]}}]})

    monkeypatch.setattr(httpx.AsyncClient, "post", simulate)
    data = client.post(invoice + "/investigate", json={"notes": [NOTE], "use_ai": True}).json()
    assert data["mode"] == mode
    assert data["findings"][1]["kind"] == "limit"
    assert client.get(invoice).json()["status"] == "NEEDS_REVIEW"


def test_bilingual_policy_search():
    assert search_policy("límite de aprobación")[0]["id"] == "P2"
    assert search_policy("receipt evidence")[0]["id"] == "P1"
    assert not search_policy("xyz___unrelated")


def test_gemini_response_uses_only_final_text():
    parts = [{"thought": True, "text": "ignored"}, {"text": "{"}, {"text": "}"}]
    assert response_text({"candidates": [{"content": {"parts": parts}}]}) == "{}"
    with pytest.raises(ValueError):
        response_text({"candidates": [{"content": {"parts": []}}]})


def test_pdf_extraction_sends_key_in_header_and_uses_final_text(monkeypatch, test_settings):
    test_settings.gemini_api_key = "test-only"
    raw = (Path(__file__).resolve().parents[2] / "samples/02_qty_mismatch_payload.json").read_text()

    async def simulate(self, url, *, headers, json):
        assert "test-only" not in url and "test-only" not in str(json)
        assert headers["x-goog-api-key"] == "test-only"
        parts = [{"thought": True, "text": "ignore"}, {"text": raw}]
        return httpx.Response(200, json={"candidates": [{"content": {"parts": parts}}]})

    monkeypatch.setattr(httpx.AsyncClient, "post", simulate)
    extractor = GeminiExtractor(test_settings)
    invoice = asyncio.run(extractor.extract_from_binary(b"%PDF-test", "application/pdf"))
    assert invoice.invoice_number == "F002-000881"
    assert invoice.extraction_source == "GEMINI_FALLBACK"


@pytest.mark.parametrize("statement", [
    "¿Fueron entregadas las piezas?", "No fue entregado el saldo.",
    "The balance was never delivered.", "El remito no acredita la recepción.",
    "No hemos entregado las 20 restantes.", "Aún no se han entregado.",
    "Nunca fueron entregadas.", "We haven't delivered those yet.",
])
def test_question_or_negation_is_not_a_delivery(client, invoice, statement):
    response = client.post(invoice + "/investigate", json={"notes": [{**NOTE, "text": statement}]})
    assert response.json()["findings"][0]["kind"] == "unknown"


def test_conflicting_claims_keep_both_citations(client, invoice):
    notes = [
        {**NOTE, "author": "warehouse", "text": "Only received 80."},
        {**NOTE, "text": "La guía de la ruta norte confirma recepción en destino."},
    ]
    finding = client.post(invoice + "/investigate", json={"notes": notes}).json()["findings"][0]
    assert finding["kind"] == "conflict"
    assert {"M1", "M2"}.issubset(finding["refs"])


def test_retracted_delivery_is_not_reinstated_by_model(client, invoice, monkeypatch, test_settings):
    async def simulate(self, url, **kwargs):
        text = json.dumps({"kind": "reported", "citations": ["M1"]})
        return httpx.Response(200, request=httpx.Request("POST", url),
                              json={"candidates": [{"content": {"parts": [{"text": text}]}}]})

    monkeypatch.setattr(httpx.AsyncClient, "post", simulate)
    test_settings.gemini_api_key = "test-only"
    test_settings.copilot_gemini_enabled = True
    notes = [NOTE, {**NOTE, "text": "Aún no hemos entregado el saldo."}]
    report = client.post(invoice + "/investigate", json={"notes": notes, "use_ai": True}).json()
    assert report["mode"] == "fallback"
    assert report["findings"][0]["kind"] == "unknown"
