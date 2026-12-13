from decimal import Decimal

import pytest

from tests.conftest import build_clean_ubl_xml


def upload(client, body):
    response = client.post("/api/v1/ingest", files={"file": ("example.xml", body, "application/xml")},
                           data={"dispatch_workflow": "false"})
    assert response.status_code == 201
    return response.json()["invoice_id"]


def match(client, number, qty, price=35, *, sku="SKU-BEARING-12", tax=0):
    uid = upload(client, f"{number} {sku} {qty} {price} {tax}".encode())
    payload = dict(invoice_number=number, po_number="PO-2026-1001", supplier_tax_id="20601234567",
                   items=[dict(sku=sku, quantity=qty, unit_price=price, line_total=qty*price)],
                   subtotal_amount=qty*price, tax_amount=tax, total_amount=qty*price + tax)
    result = client.post("/api/v1/reconcile/" + uid, json=payload)
    assert result.status_code == 200
    return uid, result.json()


def decide(client, uid, result, decision):
    return client.post(f"/api/v1/invoices/{uid}/decision", json={
        "token": result["approval_callback_token"], "approver_id": "test",
        "approver_role": "FINANCE_MANAGER", "decision": decision})


def test_invoice_identity_survives_reformatting(client):
    xml = build_clean_ubl_xml()
    first = upload(client, xml)
    assert client.post("/api/v1/reconcile/" + first).json()["status"] == "AUTO_APPROVED"
    for data in (xml + b"\n", xml.replace(b"F001-000123", b" f001-000123 ")):
        assert client.post("/api/v1/reconcile/" + upload(client, data)).status_code == 409
    assert client.post("/api/v1/reconcile/" + first).status_code == 409
    assert client.get("/api/v1/invoices/" + first).json()["status"] == "AUTO_APPROVED"


@pytest.mark.parametrize("qty, expected", [(20, "AUTO_APPROVED"), (21, "NEEDS_REVIEW")])
def test_partial_balance_and_citations(client, qty, expected):
    assert match(client, "A", 30)[1]["status"] == "AUTO_APPROVED"
    uid, result = match(client, "B", qty)
    assert result["status"] == expected
    line = client.get(f"/api/v1/invoices/{uid}/case").json()["lines"][0]
    assert Decimal(line["received"]) == 20 and Decimal(line["allocated_elsewhere"]) == 30
    assert Decimal(line["pending"]) == qty - 20
    if qty > 20:
        assert decide(client, uid, result, "APPROVE").status_code == 409
        assert decide(client, uid, result, "REJECT").status_code == 200


def test_decision_rechecks_latest_balance(client):
    uid, waiting = match(client, "PENDING", 30, 40)
    assert match(client, "APPROVED", 30)[1]["status"] == "AUTO_APPROVED"
    assert decide(client, uid, waiting, "APPROVE").status_code == 409
    assert decide(client, uid, waiting, "REJECT").status_code == 200
    assert match(client, "REMAINING", 20)[1]["status"] == "AUTO_APPROVED"


def test_supplier_mismatch_cannot_be_overridden_by_role(client):
    uid = upload(client, build_clean_ubl_xml(supplier_tax_id="20601234568"))
    result = client.post("/api/v1/reconcile/" + uid).json()
    assert result["status"] == "NEEDS_REVIEW"
    assert decide(client, uid, result, "APPROVE").status_code == 409
    assert decide(client, uid, result, "REJECT").status_code == 200


def test_rejected_correction_can_be_presented_again(client):
    uid, result = match(client, "ADJUST", 55)
    assert decide(client, uid, result, "REJECT").status_code == 200
    corrected = upload(client, build_clean_ubl_xml(invoice_number="ADJUST"))
    result = client.post("/api/v1/reconcile/" + corrected)
    assert result.json()["status"] == "AUTO_APPROVED"


@pytest.mark.parametrize("price, tax, conflict", [
    (35.2, 126, "TOTAL_EXCEEDS_ORDER_BALANCE"),
    (34.9, 127, "TAX_EXCEEDS_ORDER_BALANCE"),
])
def test_order_budgets_apply_across_distinct_skus(client, price, tax, conflict):
    assert match(client, "FIRST", 50, tax=315)[1]["status"] == "AUTO_APPROVED"
    uid, blocked = match(client, "NEXT", 20, price, sku="SKU-SEAL-08", tax=tax)
    assert blocked["status"] == "NEEDS_REVIEW"
    assert blocked["discrepancies"] == [conflict]
    assert client.get(f"/api/v1/invoices/{uid}/case").json()["flags"] == [conflict]
    assert decide(client, uid, blocked, "APPROVE").status_code == 409
    assert decide(client, uid, blocked, "REJECT").status_code == 200
    assert match(client, "NEXT", 20, sku="SKU-SEAL-08", tax=126)[1]["status"] == "AUTO_APPROVED"


def test_recheck_monetary_balance_when_another_invoice_was_approved(client):
    uid, waiting = match(client, "HOLD", 20, 36, sku="SKU-SEAL-08", tax=126)
    assert "TOTAL_EXCEEDS_ORDER_BALANCE" not in waiting["discrepancies"]
    assert match(client, "OTHER", 50, tax=315)[1]["status"] == "AUTO_APPROVED"
    assert "TOTAL_EXCEEDS_ORDER_BALANCE" in client.get(f"/api/v1/invoices/{uid}/case").json()["flags"]
    assert decide(client, uid, waiting, "APPROVE").status_code == 409
