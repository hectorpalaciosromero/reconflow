"""Exercise PostgreSQL row and identity locks in a dedicated disposable schema."""
from concurrent.futures import ThreadPoolExecutor
from threading import Barrier
from uuid import uuid4

from sqlalchemy import create_engine, text
from sqlalchemy.orm import Session

from app.config import Settings
from app.errors import StateConflictError
from app.models import Base, Invoice
from app.schemas import ExtractedInvoicePayload
from app.seed import seed_reference_data
from app.services.allocations import lock_invoice
from app.services.reconciliation import reconcile_invoice


def check(same_number: bool) -> None:
    settings = Settings(_env_file=None)
    engine = create_engine(settings.database_url)
    if engine.dialect.name != "postgresql":
        raise SystemExit("Run with a PostgreSQL test DATABASE_URL.")
    schema = "rf_test_" + uuid4().hex
    isolated = engine.execution_options(schema_translate_map={None: schema})
    barrier = Barrier(2)
    ids = [uuid4(), uuid4()]

    def post(index):
        payload = ExtractedInvoicePayload(
            invoice_number="repeat" if same_number else f"split-{index}",
            po_number="PO-2026-1001", supplier_tax_id="20601234567",
            items=[dict(sku="SKU-BEARING-12", quantity=30, unit_price=35, line_total=1050)],
            subtotal_amount=1050, tax_amount=0, total_amount=1050,
        )
        with Session(isolated) as db:
            db.execute(text("SET LOCAL lock_timeout = '8s'"))
            invoice = lock_invoice(db, ids[index])
            barrier.wait(timeout=12)
            try:
                return reconcile_invoice(db, invoice=invoice, payload=payload, settings=settings).status
            except StateConflictError as exc:
                assert "already approved" in exc.detail
                return "duplicate"

    with engine.begin() as conn:
        conn.execute(text(f"CREATE SCHEMA {schema}"))
    try:
        Base.metadata.create_all(isolated)
        with Session(isolated) as db:
            seed_reference_data(db)
            for uid in ids:
                db.add(Invoice(id=uid, file_hash=uid.hex, filename="demo", content_type="application/xml",
                               storage_uri="test", correlation_id=uid.hex))
            db.commit()
        with ThreadPoolExecutor(max_workers=2) as pool:
            results = sorted(pool.map(post, range(2)))
        assert results == ["AUTO_APPROVED", "duplicate" if same_number else "NEEDS_REVIEW"], results
        print("PASS simultaneous invoice submissions", results)
    finally:
        with engine.begin() as conn:
            conn.execute(text(f"DROP SCHEMA {schema} CASCADE"))
        engine.dispose()


if __name__ == "__main__":
    check(True)
    check(False)
