from decimal import Decimal, InvalidOperation
from pydantic import ValidationError
import xml.etree.ElementTree as std_et

import defusedxml.ElementTree as SafeET
from defusedxml.common import DefusedXmlException

from app.errors import ExtractionError
from app.schemas import ExtractedInvoicePayload, InvoiceLineItem

UBL_NS = {
    "inv": "urn:oasis:names:specification:ubl:schema:xsd:Invoice-2",
    "cac": "urn:oasis:names:specification:ubl:schema:xsd:CommonAggregateComponents-2",
    "cbc": "urn:oasis:names:specification:ubl:schema:xsd:CommonBasicComponents-2",
}


def _find_text(element: std_et.Element, path: str, *, required: bool = True) -> str:
    node = element.find(path, UBL_NS)
    if node is None or node.text is None or not node.text.strip():
        if required:
            raise ExtractionError(f"Missing required UBL XML node: {path}")
        return ""
    return node.text.strip()


def _parse_decimal(raw: str, field_name: str) -> Decimal:
    try:
        return Decimal(raw)
    except InvalidOperation as exc:
        raise ExtractionError(f"Invalid decimal value for {field_name}: '{raw}'") from exc


def parse_ubl_invoice(xml_bytes: bytes) -> ExtractedInvoicePayload:
    try:
        return _parse_ubl_invoice(xml_bytes)
    except ValidationError as exc:
        raise ExtractionError("The XML invoice contains invalid fields or quantities.") from exc


def _parse_ubl_invoice(xml_bytes: bytes) -> ExtractedInvoicePayload:
    """Parse a UBL 2.1 XML invoice deterministically with zero LLM cost."""
    try:
        root = SafeET.fromstring(xml_bytes)
    except (DefusedXmlException, std_et.ParseError) as exc:
        raise ExtractionError(f"Malformed or unsafe UBL XML payload: {exc}") from exc

    invoice_number = _find_text(root, "cbc:ID")
    po_number = _find_text(root, "cac:OrderReference/cbc:ID")
    supplier_tax_id = _find_text(
        root,
        "cac:AccountingSupplierParty/cac:Party/cac:PartyTaxScheme/cbc:CompanyID",
    )
    currency = _find_text(root, "cbc:DocumentCurrencyCode", required=False) or "USD"

    raw_lines = root.findall("cac:InvoiceLine", UBL_NS)
    if not raw_lines:
        raise ExtractionError("UBL XML contains zero cac:InvoiceLine elements")

    items: list[InvoiceLineItem] = []
    for line in raw_lines:
        sku = _find_text(line, "cac:Item/cac:SellersItemIdentification/cbc:ID")
        description = _find_text(line, "cac:Item/cbc:Name", required=False)
        qty_raw = _find_text(line, "cbc:InvoicedQuantity")
        price_raw = _find_text(line, "cac:Price/cbc:PriceAmount")
        line_total_raw = _find_text(line, "cbc:LineExtensionAmount")
        items.append(
            InvoiceLineItem(
                sku=sku,
                description=description,
                quantity=_parse_decimal(qty_raw, f"line[{sku}].quantity"),
                unit_price=_parse_decimal(price_raw, f"line[{sku}].unit_price"),
                line_total=_parse_decimal(line_total_raw, f"line[{sku}].line_total"),
            )
        )

    subtotal_raw = _find_text(root, "cac:LegalMonetaryTotal/cbc:LineExtensionAmount")
    tax_raw = _find_text(root, "cac:TaxTotal/cbc:TaxAmount", required=False) or "0.00"
    total_raw = _find_text(root, "cac:LegalMonetaryTotal/cbc:PayableAmount")

    return ExtractedInvoicePayload(
        invoice_number=invoice_number,
        po_number=po_number,
        supplier_tax_id=supplier_tax_id,
        currency=currency,
        items=items,
        subtotal_amount=_parse_decimal(subtotal_raw, "subtotal_amount"),
        tax_amount=_parse_decimal(tax_raw, "tax_amount"),
        total_amount=_parse_decimal(total_raw, "total_amount"),
        extraction_source="XML_UBL",
    )
