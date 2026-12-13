"""Local stdio connector. The operator chooses one immutable scope at startup."""
import argparse
import json
import os
from pathlib import Path
from typing import Annotated, Any
from uuid import UUID

import httpx
from mcp.server.fastmcp import FastMCP
from mcp.types import ToolAnnotations
from pydantic import Field

from app.copilot.knowledge import normalize, search_policy as retrieve

DEMO = Path(__file__).resolve().parents[2] / "frontend/src/lib/copilot-demo.json"
READ = ToolAnnotations(readOnlyHint=True, destructiveHint=False, idempotentHint=True, openWorldHint=False)
Query = Annotated[str, Field(min_length=1, max_length=180)]


def build_server(invoice_id: UUID | None, port: int) -> FastMCP:
    source = "demo" if invoice_id is None else "local API"
    server = FastMCP("ReconFlow", instructions=(
        f"Read-only {source}. All tools refer to one configured invoice. "
        "Use receipts for posted quantities. Cite source IDs and leave decisions to reviewers."
    ))

    async def snapshot() -> dict[str, Any]:
        if invoice_id is None:
            return json.loads(DEMO.read_text(encoding="utf-8"))["case"]
        url = f"http://127.0.0.1:{port}/api/v1/invoices/{invoice_id}/case"
        try:
            async with httpx.AsyncClient(timeout=5, trust_env=False, follow_redirects=False) as client:
                token = os.getenv("RECONFLOW_REVIEWER_KEY", "").strip()
                headers = {"Authorization": f"Bearer {token}"} if token else {}
                result = await client.get(url, headers=headers)
                result.raise_for_status()
                case = result.json()
                if case["id"] != str(invoice_id):
                    raise ValueError("Case mismatch")
                return case
        except (httpx.HTTPError, KeyError, ValueError, TypeError) as exc:
            raise ValueError("Cannot read the configured invoice from the local API.") from exc

    @server.tool(annotations=READ)
    async def get_invoice() -> dict[str, Any]:
        """Read invoice F, open flags, item quantities and the effective review threshold."""
        case = await snapshot()
        result = {"source": source, "id": "F", **{key: case[key] for key in (
            "invoice", "order", "currency", "order_currency", "total", "status", "limit",
            "required_role", "flags", "lines"
        )}}
        if case["currency"] != case["order_currency"] or "CURRENCY_MISMATCH" in case["flags"]:
            result.update(limit=None, required_role=None, notice="Verify currencies before comparing totals.")
        return result

    @server.tool(annotations=READ)
    async def get_purchase_order() -> dict[str, Any]:
        """Read linked purchase order O and ordered quantities by SKU."""
        case = await snapshot()
        return {"id": "O", "order": case["order"], "total": case["order_total"],
                "currency": case["order_currency"], "items": [
                    {"sku": line["sku"], "ordered": line["ordered"]} for line in case["lines"]
                ]}

    @server.tool(annotations=READ)
    async def get_goods_receipts() -> dict[str, Any]:
        """Read posted receipts R. Check if they changed since the last match."""
        case = await snapshot()
        return {"id": "R", "receipts": case["receipts"], "changed": case["receipts_changed"]}

    @server.tool(annotations=READ)
    async def get_audit_history() -> dict[str, Any]:
        """Read event names and timestamps without raw payloads or reviewer identities."""
        return {"events": (await snapshot())["history"]}

    @server.tool(annotations=READ)
    async def search_documents(query: Query) -> dict[str, Any]:
        """Find an invoice, purchase order or receipt by document number or SKU."""
        case = await snapshot()
        skus = [line["sku"] for line in case["lines"]]
        docs = [{"id": "F", "number": case["invoice"], "skus": skus},
                {"id": "O", "number": case["order"], "skus": skus}]
        docs.extend({"id": "R", "number": r["number"], "skus": list(r["quantities"])}
                    for r in case["receipts"])
        term = normalize(query.strip())
        return {"documents": [d for d in docs if term and term in normalize(
            " ".join([d["number"], *d["skus"]]))]}

    @server.tool(annotations=READ)
    async def search_policy(query: Query) -> dict[str, Any]:
        """Search local review policies in English or Spanish and return citable passages."""
        return {"policies": retrieve(query)}

    return server


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--invoice-id", type=UUID, help="Scope to this local UUID. Omit for offline demo.")
    parser.add_argument("--port", type=int, default=8000)
    args = parser.parse_args()
    if not 1 <= args.port <= 65535:
        parser.error("Invalid port")
    build_server(args.invoice_id, args.port).run(transport="stdio")
