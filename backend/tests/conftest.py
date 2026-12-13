from collections.abc import Generator
from pathlib import Path
import sys
import uuid

from fastapi.testclient import TestClient
import pytest
from sqlalchemy import create_engine
from sqlalchemy.orm import Session, sessionmaker

BACKEND_ROOT = Path(__file__).resolve().parents[1]
if str(BACKEND_ROOT) not in sys.path:
    sys.path.insert(0, str(BACKEND_ROOT))

from app.config import Settings, get_settings  # noqa: E402
from app.database import get_db  # noqa: E402
from app.deps import get_dedup, get_extractor, get_storage  # noqa: E402
from app.main import create_app  # noqa: E402
from app.models import Base  # noqa: E402
from app.ports.dedup import NoOpDedupAdapter  # noqa: E402
from app.ports.storage import LocalStorageAdapter  # noqa: E402
from app.schemas import ExtractedInvoicePayload  # noqa: E402
from app.seed import seed_reference_data  # noqa: E402


class StubPdfExtractor:
    def __init__(self, payload: ExtractedInvoicePayload | None = None) -> None:
        self.payload = payload

    async def extract_from_binary(self, content: bytes, content_type: str) -> ExtractedInvoicePayload:
        if self.payload is None:
            raise RuntimeError("No stub payload configured")
        return self.payload


@pytest.fixture()
def test_settings(tmp_path: Path) -> Settings:
    storage_dir = tmp_path / "storage"
    db_file = tmp_path / "test_reconflow.db"
    return Settings(
        app_env="test",
        reviewers={},
        workflow_api_key="",
        telegram_chat_id="",
        telegram_webhook_secret="",
        gemini_api_key="",
        copilot_gemini_enabled=False,
        database_url=f"sqlite+pysqlite:///{db_file.as_posix()}",
        redis_url="",
        hmac_secret="test_only_hmac_signing_secret_minimum_32_bytes",
        hmac_ttl_seconds=3600,
        storage_backend="local",
        local_storage_path=str(storage_dir),
        n8n_webhook_base_url="",
    )


@pytest.fixture()
def db_session(test_settings: Settings) -> Generator[Session, None, None]:
    engine = create_engine(
        test_settings.database_url,
        connect_args={"check_same_thread": False},
    )
    Base.metadata.create_all(bind=engine)
    TestingSession = sessionmaker(autocommit=False, autoflush=False, bind=engine, class_=Session)
    session = TestingSession()
    seed_reference_data(session)
    try:
        yield session
    finally:
        session.close()
        Base.metadata.drop_all(bind=engine)
        engine.dispose()


@pytest.fixture()
def client(
    db_session: Session,
    test_settings: Settings,
) -> Generator[TestClient, None, None]:
    app = create_app()
    storage = LocalStorageAdapter(test_settings.local_storage_path)
    dedup = NoOpDedupAdapter()
    stub_extractor = StubPdfExtractor()

    def override_get_db() -> Generator[Session, None, None]:
        yield db_session

    app.dependency_overrides[get_db] = override_get_db
    app.dependency_overrides[get_settings] = lambda: test_settings
    app.dependency_overrides[get_storage] = lambda: storage
    app.dependency_overrides[get_dedup] = lambda: dedup
    app.dependency_overrides[get_extractor] = lambda: stub_extractor

    with TestClient(app) as test_client:
        test_client.stub_extractor = stub_extractor  # type: ignore[attr-defined]
        yield test_client


def build_clean_ubl_xml(
    *,
    invoice_number: str = "F001-000123",
    po_number: str = "PO-2026-1001",
    supplier_tax_id: str = "20601234567",
) -> bytes:
    return f"""<?xml version="1.0" encoding="UTF-8"?>
<Invoice xmlns="urn:oasis:names:specification:ubl:schema:xsd:Invoice-2"
         xmlns:cac="urn:oasis:names:specification:ubl:schema:xsd:CommonAggregateComponents-2"
         xmlns:cbc="urn:oasis:names:specification:ubl:schema:xsd:CommonBasicComponents-2">
  <cbc:ID>{invoice_number}</cbc:ID>
  <cbc:DocumentCurrencyCode>USD</cbc:DocumentCurrencyCode>
  <cac:OrderReference>
    <cbc:ID>{po_number}</cbc:ID>
  </cac:OrderReference>
  <cac:AccountingSupplierParty>
    <cac:Party>
      <cac:PartyTaxScheme>
        <cbc:CompanyID>{supplier_tax_id}</cbc:CompanyID>
      </cac:PartyTaxScheme>
    </cac:Party>
  </cac:AccountingSupplierParty>
  <cac:TaxTotal>
    <cbc:TaxAmount currencyID="USD">441.00</cbc:TaxAmount>
  </cac:TaxTotal>
  <cac:LegalMonetaryTotal>
    <cbc:LineExtensionAmount currencyID="USD">2450.00</cbc:LineExtensionAmount>
    <cbc:PayableAmount currencyID="USD">2891.00</cbc:PayableAmount>
  </cac:LegalMonetaryTotal>
  <cac:InvoiceLine>
    <cbc:ID>1</cbc:ID>
    <cbc:InvoicedQuantity unitCode="NIU">50</cbc:InvoicedQuantity>
    <cbc:LineExtensionAmount currencyID="USD">1750.00</cbc:LineExtensionAmount>
    <cac:Item>
      <cbc:Name>Industrial Steel Bearing 12mm</cbc:Name>
      <cac:SellersItemIdentification><cbc:ID>SKU-BEARING-12</cbc:ID></cac:SellersItemIdentification>
    </cac:Item>
    <cac:Price><cbc:PriceAmount currencyID="USD">35.00</cbc:PriceAmount></cac:Price>
  </cac:InvoiceLine>
  <cac:InvoiceLine>
    <cbc:ID>2</cbc:ID>
    <cbc:InvoicedQuantity unitCode="NIU">20</cbc:InvoicedQuantity>
    <cbc:LineExtensionAmount currencyID="USD">700.00</cbc:LineExtensionAmount>
    <cac:Item>
      <cbc:Name>High-Pressure Hydraulic Seal</cbc:Name>
      <cac:SellersItemIdentification><cbc:ID>SKU-SEAL-08</cbc:ID></cac:SellersItemIdentification>
    </cac:Item>
    <cac:Price><cbc:PriceAmount currencyID="USD">35.00</cbc:PriceAmount></cac:Price>
  </cac:InvoiceLine>
</Invoice>
""".encode("utf-8")


def unique_correlation_id() -> str:
    return f"rf-test-{uuid.uuid4().hex[:8]}"
