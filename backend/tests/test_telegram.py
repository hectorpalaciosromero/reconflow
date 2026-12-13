from datetime import datetime, timedelta, timezone
from pathlib import Path

import pytest
from sqlalchemy import select

from app.models import ApprovalToken
from tests.test_access import headers, user

URL = "/api/v1/telegram/callback"


@pytest.fixture()
def button(client, test_settings, db_session):
    # Create a matched fixture using the internal service, then exercise native Telegram updates.
    from app.services.reconciliation import reconcile_invoice
    from app.models import Invoice
    from app.schemas import ExtractedInvoicePayload
    test_settings.telegram_chat_id = "-2345"
    test_settings.telegram_webhook_secret = "test-webhook-" + "x" * 32
    test_settings.reviewers = {
        "manager": user("mgr", "FINANCE_MANAGER", ["*"]).model_copy(update={"telegram_id": 123}),
        "analyst": user("ana", "FINANCE_ANALYST", ["*"]).model_copy(update={"telegram_id": 456}),
        "other": user("other", "CFO", ["PO-2026-1001"]).model_copy(update={"telegram_id": 789}),
    }
    res = client.post("/api/v1/ingest", files={"file": ("test.pdf", b"%PDF", "application/pdf")},
                      headers=headers("mgr"), data={"dispatch_workflow": "false"})
    db = db_session
    doc = db.scalar(select(Invoice))
    assert str(doc.id) == res.json()["invoice_id"]
    raw = (Path(__file__).resolve().parents[2] / "samples/04_high_value_payload.json").read_bytes()
    result = reconcile_invoice(db, invoice=doc, payload=ExtractedInvoicePayload.model_validate_json(raw),
                               settings=test_settings)
    assert not result.approval_callback_token
    assert all(len(value.encode()) <= 64 for value in result.telegram_actions.values())
    return ({"X-Telegram-Bot-Api-Secret-Token": test_settings.telegram_webhook_secret},
            {"update_id": 1, "callback_query": {"id": "test", "from": {"id": 123},
             "message": {"chat": {"id": -2345}}, "data": result.telegram_actions["approve"]}},
            result.telegram_actions["reject"])


def test_authentic_update_bound_to_reviewer_and_action(client, button):
    auth, payload, _ = button
    assert client.post(URL, json=payload).status_code == 403
    q = payload["callback_query"]
    for bad in ({"from": {"id": 456}}, {"from": {"id": 789}}, {"from": {"id": 999}},
                {"message": {"chat": {"id": -99}}}, {"data": "R" + q["data"][1:]}):
        data = {"callback_query": {**q, **bad}, "approver_role": "CFO"}
        assert client.post(URL, json=data, headers=auth).status_code == 403
    result = client.post(URL, json=payload, headers=auth)
    assert result.status_code == 200
    assert result.json()["actor"] == "FINANCE_MANAGER:manager"
    assert result.json()["status"] == "APPROVED_EXCEPTION"
    assert client.post(URL, json=payload, headers=auth).status_code == 409


def test_rejection(client, button):
    auth, data, reject = button
    data["callback_query"]["data"] = reject
    assert client.post(URL, json=data, headers=auth).json()["status"] == "REJECTED"


def test_expired_callback(client, button, db_session):
    auth, data, _ = button
    db_session.scalar(select(ApprovalToken)).expires_at = datetime.now(timezone.utc) - timedelta(minutes=2)
    db_session.commit()
    assert client.post(URL, json=data, headers=auth).status_code == 403
