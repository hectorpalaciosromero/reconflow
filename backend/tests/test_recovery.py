import asyncio

from app.errors import ExtractionUnavailable
from tests.conftest import build_clean_ubl_xml
from tests.test_balances import upload
from tests.test_security_and_dlq import _create_high_value_review_invoice


def test_invalid_xml_is_one_linked_non_retryable_event(client):
    uid = upload(client, build_clean_ubl_xml().replace(b"2891.00", b"2892.00"))
    assert client.post("/api/v1/reconcile/" + uid).status_code == 422
    first = client.get("/api/v1/dlq").json()[0]
    assert first["invoice_id"] == uid and not first["raw_payload"]["retryable"]
    duplicate = client.post("/api/v1/dlq", json={
        "invoice_id": uid, "correlation_id": "parent", "failed_node": "worker",
        "workflow_name": "match", "error_message": "HTTP error",
        "raw_payload": {"execution_id": "42", "invoice_id": "untrusted"}})
    data = duplicate.json()
    assert data["id"] == first["id"] and data["raw_payload"]["execution_id"] == "42"
    assert data["raw_payload"]["invoice_id"] == uid and not data["raw_payload"]["retryable"]
    assert len(client.get("/api/v1/dlq").json()) == 1
    assert client.post("/api/v1/dlq/" + first["id"] + "/replay").status_code == 409


def test_transport_failure_and_recovery_from_original_document(client, test_settings, monkeypatch):
    async def offline(**kwargs):
        return False

    test_settings.n8n_webhook_base_url = "http://fake.invalid"
    monkeypatch.setattr("app.routers.ingest.dispatch_to_n8n", offline)
    result = client.post("/api/v1/ingest", files={"file": ("invoice.xml", build_clean_ubl_xml(), "application/xml")})
    uid = result.json()["invoice_id"]
    event = client.get("/api/v1/dlq").json()[0]
    path = "/api/v1/dlq/" + event["id"] + "/replay"
    assert event["invoice_id"] == uid and event["raw_payload"]["retryable"]

    async def deliver(**kwargs):
        assert kwargs["payload"]["invoice_id"] == uid
        assert (await asyncio.to_thread(client.post, path)).status_code == 409
        response = await asyncio.to_thread(client.post, "/api/v1/reconcile/" + uid)
        assert response.json()["status"] == "AUTO_APPROVED"
        return True

    monkeypatch.setattr("app.routers.dlq.dispatch_to_n8n", deliver)
    recovered = client.post(path).json()
    assert recovered["resolved_at"] and recovered["replay_count"] == 1
    assert client.post(path).status_code == 409


def test_provider_outage_is_retryable(client, monkeypatch):
    async def unavailable(*args):
        raise ExtractionUnavailable()

    monkeypatch.setattr(client.stub_extractor, "extract_from_binary", unavailable)
    result = client.post("/api/v1/ingest", files={"file": ("invoice.pdf", b"%PDF", "application/pdf")},
                         data={"dispatch_workflow": "false"})
    uid = result.json()["invoice_id"]
    assert client.post("/api/v1/reconcile/" + uid).status_code == 503
    event = client.get("/api/v1/dlq").json()[0]
    assert event["raw_payload"]["retryable"] and event["invoice_id"] == uid


def test_matched_invoice_cannot_be_enqueued_again(client):
    uid, _ = _create_high_value_review_invoice(client)
    response = client.post("/api/v1/dlq", json={
        "invoice_id": uid, "correlation_id": "parent", "failed_node": "worker",
        "workflow_name": "match", "error_message": "HTTP error"})
    assert response.status_code == 409
