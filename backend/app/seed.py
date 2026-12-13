from decimal import Decimal
import logging

from sqlalchemy import select
from sqlalchemy.orm import Session

from app.config import get_settings
from app.database import SessionLocal
from app.models import GoodsReceipt, PurchaseOrder

logger = logging.getLogger(__name__)

SEED_POS = [
    {
        "po_number": "PO-2026-1001",
        "supplier_name": "Andes Industrial S.A.C.",
        "supplier_tax_id": "20601234567",
        "currency": "USD",
        "expected_items": [
            {"sku": "SKU-BEARING-12", "description": "Industrial Steel Bearing 12mm", "quantity": "50", "unit_price": "35.00"},
            {"sku": "SKU-SEAL-08", "description": "High-Pressure Hydraulic Seal", "quantity": "20", "unit_price": "35.00"},
        ],
        "subtotal_amount": Decimal("2450.00"),
        "tax_amount": Decimal("441.00"),
        "total_amount": Decimal("2891.00"),
        "auto_approve_limit": Decimal("5000.00"),
        "receipt": {
            "receipt_number": "GR-2026-1001",
            "warehouse_location": "WH-LIMA-NORTH",
            "received_items": [
                {"sku": "SKU-BEARING-12", "quantity": "50"},
                {"sku": "SKU-SEAL-08", "quantity": "20"},
            ],
        },
    },
    {
        "po_number": "PO-2026-1002",
        "supplier_name": "Pacific Logistics Corp.",
        "supplier_tax_id": "20559876543",
        "currency": "USD",
        "expected_items": [
            {"sku": "SKU-VALVE-40", "description": "Pneumatic Control Valve 40mm", "quantity": "100", "unit_price": "45.00"},
        ],
        "subtotal_amount": Decimal("4500.00"),
        "tax_amount": Decimal("810.00"),
        "total_amount": Decimal("5310.00"),
        "auto_approve_limit": Decimal("5000.00"),
        "receipt": {
            "receipt_number": "GR-2026-1002",
            "warehouse_location": "WH-CALLAO-DOCK-3",
            "received_items": [
                {"sku": "SKU-VALVE-40", "quantity": "80"},
            ],
        },
    },
    {
        "po_number": "PO-2026-1003",
        "supplier_name": "Nordic Precision Equipment",
        "supplier_tax_id": "20441122334",
        "currency": "USD",
        "expected_items": [
            {"sku": "SKU-PLC-MOD9", "description": "Modular Safety PLC Controller", "quantity": "10", "unit_price": "1000.00"},
        ],
        "subtotal_amount": Decimal("10000.00"),
        "tax_amount": Decimal("1800.00"),
        "total_amount": Decimal("11800.00"),
        "auto_approve_limit": Decimal("5000.00"),
        "receipt": {
            "receipt_number": "GR-2026-1003",
            "warehouse_location": "WH-LIMA-MAIN",
            "received_items": [
                {"sku": "SKU-PLC-MOD9", "quantity": "10"},
            ],
        },
    },
]


def seed_reference_data(db: Session) -> None:
    for item in SEED_POS:
        existing = db.scalar(select(PurchaseOrder).where(PurchaseOrder.po_number == item["po_number"]))
        if existing is not None:
            continue

        po = PurchaseOrder(
            po_number=item["po_number"],
            supplier_name=item["supplier_name"],
            supplier_tax_id=item["supplier_tax_id"],
            currency=item["currency"],
            expected_items=item["expected_items"],
            subtotal_amount=item["subtotal_amount"],
            tax_amount=item["tax_amount"],
            total_amount=item["total_amount"],
            auto_approve_limit=item["auto_approve_limit"],
        )
        db.add(po)
        db.flush()

        receipt_data = item["receipt"]
        db.add(
            GoodsReceipt(
                receipt_number=receipt_data["receipt_number"],
                po_id=po.id,
                received_items=receipt_data["received_items"],
                warehouse_location=receipt_data["warehouse_location"],
            )
        )
        logger.info("Seeded PO %s with GoodsReceipt %s", po.po_number, receipt_data["receipt_number"])

    db.commit()


def seed_development_database() -> None:
    if get_settings().app_env == "production":
        logger.info("Skipping demo purchase orders in production")
        return
    with SessionLocal() as session:
        seed_reference_data(session)


if __name__ == "__main__":
    seed_development_database()
