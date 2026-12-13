from decimal import Decimal

from fastapi.testclient import TestClient
import pytest


@pytest.mark.parametrize(
    ("lots", "status", "variance"),
    [
        ([(60, 35)], "NEEDS_REVIEW", "350"),
        ([(30, 35), (30, 35)], "NEEDS_REVIEW", "350"),
        ([(30, 35), (20, 35)], "AUTO_APPROVED", "0"),
        ([(25, 34), (25, 36)], "NEEDS_REVIEW", "0"),
    ],
)
def test_compare_each_receipt_once_per_sku(
    client: TestClient, lots: list[tuple[int, int]], status: str, variance: str
) -> None:
    uploaded = client.post(
        "/api/v1/ingest",
        files={"file": ("lots.pdf", b"%PDF-1.4 fixture", "application/pdf")},
        data={"dispatch_workflow": "false"},
    )
    assert uploaded.status_code == 201
    items = [
        {"sku": "SKU-BEARING-12", "quantity": qty, "unit_price": price, "line_total": qty * price}
        for qty, price in lots
    ]
    items.append({"sku": "SKU-SEAL-08", "quantity": 20, "unit_price": 35, "line_total": 700})
    subtotal = sum(int(item["line_total"]) for item in items)
    tax = Decimal(subtotal) * Decimal("0.18")
    result = client.post(
        f"/api/v1/reconcile/{uploaded.json()['invoice_id']}",
        json={
            "invoice_number": "TEST-LOTS", "po_number": "PO-2026-1001",
            "supplier_tax_id": "20601234567", "items": items, "subtotal_amount": subtotal,
            "tax_amount": str(tax), "total_amount": str(subtotal + tax),
        },
    )
    assert result.status_code == 200
    body = result.json()
    assert body["status"] == status
    assert len(body["line_breakdown"]) == 2
    row = body["line_breakdown"][0]
    assert Decimal(row["variance_amount"]) == Decimal(variance)
    assert Decimal(row["billed_qty"]) == sum(q for q, _ in lots)
    if len({p for _, p in lots}) > 1:
        assert "MULTIPLE_UNIT_PRICES" in row["discrepancies"]
        assert "PRICE_VARIANCE_EXCEEDED" in row["discrepancies"]
