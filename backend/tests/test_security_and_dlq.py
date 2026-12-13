from decimal import Decimal
from pathlib import Path

from fastapi.testclient import TestClient
import pytest

from app.config import Settings
from app.ports.storage import LocalStorageAdapter, StorageError
from app.schemas import ExtractedInvoicePayload, InvoiceLineItem
from app.services.hmac_tokens import create_signed_token


def _create_high_value_review_invoice(client: TestClient) -> tuple[str, str]:
    ingest_res = client.post(
        "/api/v1/ingest",
        files={"file": ("high_value.pdf", b"%PDF-1.4 high value plc", "application/pdf")},
        data={"dispatch_workflow": "false"},
    )
    assert ingest_res.status_code == 201
    invoice_id = ingest_res.json()["invoice_id"]

    payload = ExtractedInvoicePayload(
        invoice_number="F003-000501",
        po_number="PO-2026-1003",
        supplier_tax_id="20441122334",
        currency="USD",
        items=[
            InvoiceLineItem(
                sku="SKU-PLC-MOD9",
                description="Modular Safety PLC Controller",
                quantity=Decimal("10"),
                unit_price=Decimal("1000.00"),
                line_total=Decimal("10000.00"),
            )
        ],
        subtotal_amount=Decimal("10000.00"),
        tax_amount=Decimal("1800.00"),
        total_amount=Decimal("11800.00"),
        extraction_source="GEMINI_FALLBACK",
    )
    recon_res = client.post(
        f"/api/v1/reconcile/{invoice_id}",
        json=payload.model_dump(mode="json"),
    )
    assert recon_res.status_code == 200
    body = recon_res.json()
    assert body["status"] == "NEEDS_REVIEW"
    assert body["required_role"] == "FINANCE_MANAGER"
    assert body["approval_callback_token"] is not None
    return invoice_id, body["approval_callback_token"]


def test_hitl_hmac_rejects_tampered_insufficient_role_and_double_click(
    client: TestClient,
    test_settings: Settings,
) -> None:
    invoice_id, valid_token = _create_high_value_review_invoice(client)

    # 1. Tampered signature rejected
    tampered = f"{valid_token[:-4]}XXXX"
    bad_sig = client.post(
        f"/api/v1/invoices/{invoice_id}/decision",
        json={
            "token": tampered,
            "decision": "APPROVE",
            "approver_id": "tg:1001",
            "approver_role": "FINANCE_MANAGER",
        },
    )
    assert bad_sig.status_code == 403

    # 2. Expired token rejected
    expired_token, _, _ = create_signed_token(
        invoice_id=invoice_id,
        amount=Decimal("11800.00"),
        secret=test_settings.hmac_secret,
        ttl_seconds=-10,
    )
    expired_res = client.post(
        f"/api/v1/invoices/{invoice_id}/decision",
        json={
            "token": expired_token,
            "decision": "APPROVE",
            "approver_id": "tg:1001",
            "approver_role": "FINANCE_MANAGER",
        },
    )
    assert expired_res.status_code == 403

    # 3. Role below amount ceiling (FINANCE_ANALYST max 5000 vs 11800) rejected
    under_role = client.post(
        f"/api/v1/invoices/{invoice_id}/decision",
        json={
            "token": valid_token,
            "decision": "APPROVE",
            "approver_id": "tg:2002",
            "approver_role": "FINANCE_ANALYST",
        },
    )
    assert under_role.status_code == 403

    # 4. Authorized FINANCE_MANAGER succeeds atomically
    approved = client.post(
        f"/api/v1/invoices/{invoice_id}/decision",
        json={
            "token": valid_token,
            "decision": "APPROVE",
            "approver_id": "tg:9001",
            "approver_role": "FINANCE_MANAGER",
            "comment": "Verified with plant supervisor",
        },
    )
    assert approved.status_code == 200
    assert approved.json()["status"] == "APPROVED_EXCEPTION"

    # 5. Replaying same signed button (double-click) is blocked with 409
    replay = client.post(
        f"/api/v1/invoices/{invoice_id}/decision",
        json={
            "token": valid_token,
            "decision": "APPROVE",
            "approver_id": "tg:9001",
            "approver_role": "FINANCE_MANAGER",
        },
    )
    assert replay.status_code == 409


def test_dlq_retry_requires_a_confirmed_match(client, test_settings, monkeypatch) -> None:
    ingest_res = client.post(
        "/api/v1/ingest",
        files={"file": ("corrupt.pdf", b"%PDF-1.4 timeout sample", "application/pdf")},
        data={"dispatch_workflow": "false"},
        headers={"X-Correlation-ID": "rf-dlq-001"},
    )
    invoice_id = ingest_res.json()["invoice_id"]

    dlq_res = client.post(
        "/api/v1/dlq",
        json={
            "invoice_id": invoice_id,
            "correlation_id": "rf-dlq-001",
            "workflow_name": "02-three-way-match-notify",
            "failed_node": "HTTP Request Reconcile",
            "error_message": "Upstream timeout after 10000ms",
            "raw_payload": {"invoice_id": invoice_id},
        },
    )
    assert dlq_res.status_code == 201
    event_id = dlq_res.json()["id"]

    assert client.post(f"/api/v1/dlq/{event_id}/replay").status_code == 503
    test_settings.n8n_webhook_base_url = "http://test.invalid"

    async def accepted_without_processing(**kwargs):
        assert kwargs["payload"]["invoice_id"] == invoice_id
        return True

    monkeypatch.setattr("app.routers.dlq.dispatch_to_n8n", accepted_without_processing)
    replay_res = client.post(f"/api/v1/dlq/{event_id}/replay")
    assert replay_res.status_code == 200
    replay_body = replay_res.json()
    assert replay_body["replay_count"] == 1
    assert replay_body["resolved_at"] is None

    detail = client.get(f"/api/v1/invoices/{invoice_id}").json()
    actions = [entry["action"] for entry in detail["audit_entries"]]
    assert "SENT_TO_DLQ" in actions
    assert "DLQ_REPLAY_TRIGGERED" in actions


def test_local_storage_adapter_blocks_path_traversal(tmp_path: Path) -> None:
    adapter = LocalStorageAdapter(str(tmp_path / "vault"))
    with pytest.raises(StorageError):
        adapter.put_object("../../escape.txt", b"bad", "text/plain")


def test_ingest_rejects_empty_and_oversized_files(client: TestClient) -> None:
    empty_res = client.post(
        "/api/v1/ingest",
        files={"file": ("empty.xml", b"", "application/xml")},
        data={"dispatch_workflow": "false"},
    )
    assert empty_res.status_code == 400
    assert empty_res.headers["content-type"].startswith("application/problem+json")

    oversized = b"x" * (10 * 1024 * 1024 + 1)
    big_res = client.post(
        "/api/v1/ingest",
        files={"file": ("huge.pdf", oversized, "application/pdf")},
        data={"dispatch_workflow": "false"},
    )
    assert big_res.status_code == 413
    assert big_res.headers["content-type"].startswith("application/problem+json")


def test_purchase_orders_and_invoice_filters_and_reject_flow(
    client: TestClient,
    test_settings: Settings,
) -> None:
    po_res = client.get("/api/v1/purchase-orders")
    assert po_res.status_code == 200
    po_map = {item["po_number"]: item for item in po_res.json()}
    assert po_map["PO-2026-1002"]["received_summary"]["SKU-VALVE-40"] == "80"

    invoice_id, token = _create_high_value_review_invoice(client)
    rejected = client.post(
        f"/api/v1/invoices/{invoice_id}/decision",
        json={
            "token": token,
            "decision": "REJECT",
            "approver_id": "tg:9002",
            "approver_role": "CFO",
            "comment": "Missing signed delivery manifest",
        },
    )
    assert rejected.status_code == 200
    assert rejected.json()["status"] == "REJECTED"

    filtered = client.get("/api/v1/invoices", params={"status": "REJECTED"})
    assert filtered.status_code == 200
    assert len(filtered.json()) == 1
    assert filtered.json()[0]["id"] == invoice_id

    # Guard sandbox-token endpoint in production mode
    from app.config import get_settings

    prod_settings = test_settings.model_copy(
        update={
            "app_env": "production",
            "hmac_secret": "prod_only_hmac_signing_secret_32_bytes_ok",
        }
    )
    client.app.dependency_overrides[get_settings] = lambda: prod_settings  # type: ignore[union-attr]
    prod_res = client.post(f"/api/v1/invoices/{invoice_id}/sandbox-token")
    assert prod_res.status_code == 401  # Anonymous production access stops before token issuance.

