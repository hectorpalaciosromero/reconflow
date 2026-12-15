import base64
import json
from typing import Protocol

import httpx

from app.config import Settings
from app.errors import ExtractionError, ExtractionUnavailable
from app.gemini import response_text
from app.schemas import ExtractedInvoicePayload


class DocumentExtractorPort(Protocol):
    async def extract_from_binary(self, content: bytes, content_type: str) -> ExtractedInvoicePayload: ...


GEMINI_RESPONSE_SCHEMA = {
    "type": "OBJECT",
    "required": [
        "invoice_number",
        "po_number",
        "supplier_tax_id",
        "currency",
        "items",
        "subtotal_amount",
        "tax_amount",
        "total_amount",
    ],
    "properties": {
        "invoice_number": {"type": "STRING"},
        "po_number": {"type": "STRING"},
        "supplier_tax_id": {"type": "STRING"},
        "currency": {"type": "STRING"},
        "items": {
            "type": "ARRAY",
            "items": {
                "type": "OBJECT",
                "required": ["sku", "description", "quantity", "unit_price", "line_total"],
                "properties": {
                    "sku": {"type": "STRING"},
                    "description": {"type": "STRING"},
                    "quantity": {"type": "NUMBER"},
                    "unit_price": {"type": "NUMBER"},
                    "line_total": {"type": "NUMBER"},
                },
            },
        },
        "subtotal_amount": {"type": "NUMBER"},
        "tax_amount": {"type": "NUMBER"},
        "total_amount": {"type": "NUMBER"},
    },
}


class GeminiExtractor:
    """Fallback multimodal extractor used exclusively for unstructured PDFs/images."""

    def __init__(self, settings: Settings) -> None:
        self.api_key = settings.gemini_api_key.strip()
        self.model = settings.gemini_model

    async def extract_from_binary(self, content: bytes, content_type: str) -> ExtractedInvoicePayload:
        if not self.api_key:
            raise ExtractionError(
                "GEMINI_API_KEY is not configured; unstructured PDF extraction requires an API key or structured payload"
            )

        url = f"https://generativelanguage.googleapis.com/v1beta/models/{self.model}:generateContent"
        encoded = base64.b64encode(content).decode("ascii")
        request_body = {
            "contents": [
                {
                    "parts": [
                        {
                            "text": (
                                "Extract all invoice fields strictly as written on the document. "
                                "Do not recalculate totals; preserve the printed numbers verbatim."
                            )
                        },
                        {
                            "inlineData": {
                                "mimeType": content_type,
                                "data": encoded,
                            }
                        },
                    ]
                }
            ],
            "generationConfig": {
                "responseMimeType": "application/json",
                "responseSchema": GEMINI_RESPONSE_SCHEMA,
            },
        }

        try:
            async with httpx.AsyncClient(timeout=30.0, trust_env=False) as client:
                response = await client.post(url, headers={"x-goog-api-key": self.api_key}, json=request_body)
        except httpx.HTTPError as exc:
            raise ExtractionUnavailable() from exc

        if response.status_code in {408, 429} or response.status_code >= 500:
            raise ExtractionUnavailable()
        if response.status_code >= 400:
            raise ExtractionError(f"Gemini extraction returned HTTP {response.status_code}")

        try:
            raw_text = response_text(response.json())
            parsed = json.loads(raw_text)
            parsed["extraction_source"] = "GEMINI_FALLBACK"
            return ExtractedInvoicePayload.model_validate(parsed)
        except (KeyError, IndexError, ValueError, TypeError) as exc:
            raise ExtractionError("Invalid structured output from Gemini") from exc
