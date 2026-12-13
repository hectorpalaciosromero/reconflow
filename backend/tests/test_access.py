from hashlib import sha256

import pytest

from app.config import Reviewer
from tests.test_security_and_dlq import _create_high_value_review_invoice


def headers(token):
    return {"Authorization": "Bearer " + token}


def user(token, role, orders):
    return Reviewer(key_sha256=sha256(token.encode()).hexdigest(), role=role, orders=orders)


def test_reviewer_permissions_and_server_side_authority(client, test_settings):
    uid, _ = _create_high_value_review_invoice(client)
    root = "/api/v1/invoices/" + uid
    test_settings.reviewers = {
        "ana": user("ana-key", "FINANCE_ANALYST", ["PO-2026-1003"]),
        "martin": user("manager-key", "FINANCE_MANAGER", ["*"]),
        "luz": user("luz-key", "CFO", ["PO-2026-1002"]),
    }
    test_settings.workflow_api_key = "internal-only"
    test_settings.app_env = "production"
    assert client.get(root).status_code == 401
    assert client.get(root + "/case", headers=headers("internal-only")).status_code == 403
    assert client.get("/api/v1/dlq", headers=headers("ana-key")).status_code == 403
    assert client.get("/api/v1/invoices", headers=headers("luz-key")).json() == []
    assert len(client.get("/api/v1/purchase-orders", headers=headers("ana-key")).json()) == 1
    for path in ("", "/case"):
        assert client.get(root + path, headers=headers("luz-key")).status_code == 403
    for path in ("/review-token", "/decision", "/investigate"):
        assert client.post(root + path, headers=headers("luz-key"), json={}).status_code == 403
    assert client.post(root + "/sandbox-token", headers=headers("manager-key")).status_code == 403
    token = client.post(root + "/review-token", headers=headers("manager-key")).json()["token"]
    data = dict(token=token, decision="APPROVE", approver_id="someone", approver_role="CFO")
    assert client.post(root + "/decision", headers=headers("ana-key"), json=data).status_code == 403
    result = client.post(root + "/decision", headers=headers("manager-key"), json=data)
    assert result.json()["actor"] == "FINANCE_MANAGER:martin"
    assert client.post(root + "/decision", headers=headers("manager-key"), json=data).status_code == 409


def test_production_fails_closed_without_reviewers(test_settings):
    test_settings.app_env = "production"
    test_settings.reviewers = {}
    with pytest.raises(RuntimeError, match="REVIEWERS"):
        test_settings.assert_production_ready()


def test_no_shared_accounts(test_settings):
    account = user("one", "FINANCE_MANAGER", ["*"])
    test_settings.reviewers = {"one": account, "two": account}
    with pytest.raises(RuntimeError, match="unique"):
        test_settings.assert_production_ready()
