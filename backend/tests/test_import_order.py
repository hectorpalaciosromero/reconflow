import json
from pathlib import Path

from pydantic import ValidationError
import pytest
from sqlalchemy import select
from sqlalchemy.exc import IntegrityError

from app import seed
from app.import_order import Order, insert_order
from app.models import PurchaseOrder
from tests.conftest import build_clean_ubl_xml
from tests.test_balances import upload


@pytest.fixture
def order():
    source = Path(__file__).resolve().parents[2] / "samples" / "06_purchase_order.json"
    return json.loads(source.read_text(encoding="utf-8"))


def test_production_boot_does_not_open_a_seed_session(monkeypatch, test_settings):
    test_settings.app_env = "production"
    monkeypatch.setattr(seed, "get_settings", lambda: test_settings)
    monkeypatch.setattr(seed, "SessionLocal", lambda: pytest.fail("unexpected seed"))
    seed.seed_development_database()


def test_imported_order_is_available_to_xml_reconciliation(order, db_session, client):
    with db_session.begin():
        insert_order(db_session, Order.model_validate(order))
    uid = upload(client, build_clean_ubl_xml(po_number=order["po_number"]))
    result = client.post("/api/v1/reconcile/" + uid)
    assert result.json()["status"] == "AUTO_APPROVED"
    assert result.json()["variance_amount"] == "0.00"


def test_receipt_conflict_rolls_back_new_order(order, db_session):
    order["receipts"][0]["receipt_number"] = "gr-2026-1001"
    with pytest.raises(IntegrityError), db_session.begin():
        insert_order(db_session, Order.model_validate(order))
    assert not db_session.scalar(select(PurchaseOrder).where(PurchaseOrder.po_number == order["po_number"]))


@pytest.mark.parametrize("invalid", ["total", "duplicate", "unknown", "over"])
def test_reject_inconsistent_source(order, invalid):
    if invalid == "total":
        order["total_amount"] = "1.00"
    if invalid == "duplicate":
        order["expected_items"].append(order["expected_items"][0])
    if invalid == "unknown":
        order["receipts"][0]["received_items"][0]["sku"] = "unknown"
    if invalid == "over":
        order["receipts"].append({"receipt_number": "GR-EXTRA", "warehouse_location": "WH",
                                  "received_items": [{"sku": "SKU-SEAL-08", "quantity": "0.01"}]})
    with pytest.raises(ValidationError):
        Order.model_validate(order)
