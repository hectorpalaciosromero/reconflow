from decimal import Decimal

from fastapi.testclient import TestClient

from app.schemas import ExtractedInvoicePayload, InvoiceLineItem
from tests.conftest import build_clean_ubl_xml, unique_correlation_id


def test_clean_ubl_xml_auto_approves_with_zero_llm_cost(client: TestClient) -> None:
    xml_bytes = build_clean_ubl_xml()
    corr_id = unique_correlation_id()

    ingest_res = client.post(
        "/api/v1/ingest",
        files={"file": ("clean_invoice.xml", xml_bytes, "application/xml")},
        data={"dispatch_workflow": "false"},
        headers={"X-Correlation-ID": corr_id},
    )
    assert ingest_res.status_code == 201
    ingest_data = ingest_res.json()
    assert ingest_data["correlation_id"] == corr_id
    assert ingest_res.headers["X-Correlation-ID"] == corr_id
    invoice_id = ingest_data["invoice_id"]

    recon_res = client.post(f"/api/v1/reconcile/{invoice_id}")
    assert recon_res.status_code == 200
    recon_data = recon_res.json()
    assert recon_data["status"] == "AUTO_APPROVED"
    assert recon_data["extraction_source"] == "XML_UBL"
    assert Decimal(recon_data["variance_amount"]) == Decimal("0.00")
    assert recon_data["discrepancies"] == []
    assert recon_data["approval_callback_token"] is None

    detail_res = client.get(f"/api/v1/invoices/{invoice_id}")
    assert detail_res.status_code == 200
    stages = [entry["stage"] for entry in detail_res.json()["audit_entries"]]
    assert stages == ["INGESTION", "EXTRACTION", "3WAY_MATCH"]


def test_duplicate_sha256_blocked_with_rfc9457_409(client: TestClient) -> None:
    xml_bytes = build_clean_ubl_xml(invoice_number="F001-DUP-01")

    first = client.post(
        "/api/v1/ingest",
        files={"file": ("dup.xml", xml_bytes, "application/xml")},
        data={"dispatch_workflow": "false"},
    )
    assert first.status_code == 201

    second = client.post(
        "/api/v1/ingest",
        files={"file": ("dup_copy.xml", xml_bytes, "application/xml")},
        data={"dispatch_workflow": "false"},
    )
    assert second.status_code == 409
    assert second.headers["content-type"].startswith("application/problem+json")
    problem = second.json()
    assert problem["status"] == 409
    assert problem["existing_invoice_id"] == first.json()["invoice_id"]


def test_llm_math_hallucination_rejected_with_422_problem_detail(client: TestClient) -> None:
    ingest_res = client.post(
        "/api/v1/ingest",
        files={"file": ("scan.pdf", b"%PDF-1.4 fake binary bytes", "application/pdf")},
        data={"dispatch_workflow": "false"},
    )
    assert ingest_res.status_code == 201
    invoice_id = ingest_res.json()["invoice_id"]

    # Simulate an LLM hallucination: 100 * 45 = 4500 + 810 tax = 5310, but model reports 5999.00
    hallucinated_payload = ExtractedInvoicePayload(
        invoice_number="F002-HALLUC-99",
        po_number="PO-2026-1002",
        supplier_tax_id="20559876543",
        currency="USD",
        items=[
            InvoiceLineItem(
                sku="SKU-VALVE-40",
                description="Pneumatic Control Valve 40mm",
                quantity=Decimal("100"),
                unit_price=Decimal("45.00"),
                line_total=Decimal("4500.00"),
            )
        ],
        subtotal_amount=Decimal("4500.00"),
        tax_amount=Decimal("810.00"),
        total_amount=Decimal("5999.00"),
        extraction_source="GEMINI_FALLBACK",
    )
    client.stub_extractor.payload = hallucinated_payload  # type: ignore[attr-defined]

    recon_res = client.post(f"/api/v1/reconcile/{invoice_id}")
    assert recon_res.status_code == 422
    assert recon_res.headers["content-type"].startswith("application/problem+json")
    assert recon_res.json()["type"] == "https://reconflow.dev/errors/math-integrity-failed"

    detail = client.get(f"/api/v1/invoices/{invoice_id}").json()
    assert detail["status"] == "FAILED"
    assert detail["audit_entries"][-1]["action"] == "RECONCILIATION_FAILED"


def test_three_way_match_detects_goods_receipt_shortage(client: TestClient) -> None:
    # PO-2026-1002 ordered 100 units, GR-2026-1002 received only 80, supplier bills 100.
    ingest_res = client.post(
        "/api/v1/ingest",
        files={"file": ("mismatch.pdf", b"%PDF-1.4 mismatch invoice", "application/pdf")},
        data={"dispatch_workflow": "false"},
    )
    assert ingest_res.status_code == 201
    invoice_id = ingest_res.json()["invoice_id"]

    client.stub_extractor.payload = ExtractedInvoicePayload(  # type: ignore[attr-defined]
        invoice_number="F002-000881",
        po_number="PO-2026-1002",
        supplier_tax_id="20559876543",
        currency="USD",
        items=[
            InvoiceLineItem(
                sku="SKU-VALVE-40",
                description="Pneumatic Control Valve 40mm",
                quantity=Decimal("100"),
                unit_price=Decimal("45.00"),
                line_total=Decimal("4500.00"),
            )
        ],
        subtotal_amount=Decimal("4500.00"),
        tax_amount=Decimal("810.00"),
        total_amount=Decimal("5310.00"),
        extraction_source="GEMINI_FALLBACK",
    )

    recon_res = client.post(f"/api/v1/reconcile/{invoice_id}")
    assert recon_res.status_code == 200
    body = recon_res.json()
    assert body["status"] == "NEEDS_REVIEW"
    assert "SKU-VALVE-40:QTY_EXCEEDS_GOODS_RECEIPT" in body["discrepancies"]
    assert body["required_role"] == "FINANCE_MANAGER"
    assert body["approval_callback_token"] is not None
    assert Decimal(body["line_breakdown"][0]["received_qty"]) == Decimal("80")
    assert Decimal(body["line_breakdown"][0]["billed_qty"]) == Decimal("100")


def test_xxe_attack_xml_is_rejected_safely(client: TestClient) -> None:
    xxe_payload = b"""<?xml version="1.0"?>
<!DOCTYPE foo [ <!ENTITY xxe SYSTEM "file:///etc/passwd"> ]>
<Invoice><cbc:ID>&xxe;</cbc:ID></Invoice>"""
    ingest_res = client.post(
        "/api/v1/ingest",
        files={"file": ("evil.xml", xxe_payload, "application/xml")},
        data={"dispatch_workflow": "false"},
    )
    assert ingest_res.status_code == 201
    invoice_id = ingest_res.json()["invoice_id"]

    recon_res = client.post(f"/api/v1/reconcile/{invoice_id}")
    assert recon_res.status_code == 422
    assert recon_res.json()["type"] == "https://reconflow.dev/errors/extraction-failed"
