"""Run an actual stdio handshake and call every tool using the MCP environment."""
import argparse
import asyncio
import json
import os
from pathlib import Path
import sys
from uuid import UUID

from mcp import ClientSession, StdioServerParameters
from mcp.client.stdio import stdio_client


async def check(invoice_id: UUID | None, port: int) -> None:
    args = ["-B", "-m", "app.mcp_server"]
    if invoice_id:
        args += ["--invoice-id", str(invoice_id), "--port", str(port)]
    env = {"RECONFLOW_REVIEWER_KEY": os.getenv("RECONFLOW_REVIEWER_KEY", "")} if invoice_id else {}
    params = StdioServerParameters(command=sys.executable, args=args, env=env,
                                   cwd=str(Path(__file__).resolve().parents[1]))
    async with stdio_client(params) as (reader, writer), ClientSession(reader, writer) as session:
        await session.initialize()
        tools = (await session.list_tools()).tools
        assert {t.name for t in tools} == {"get_invoice", "get_purchase_order", "get_goods_receipts",
                                          "get_audit_history", "search_documents", "search_policy"}
        for tool in tools:
            assert tool.annotations and tool.annotations.readOnlyHint
            text = "recepción" if tool.name == "search_policy" else "SKU"
            result = await session.call_tool(tool.name, {"query": text} if tool.name.startswith("search") else {})
            assert not result.isError, result.content
            data = result.structuredContent
            assert data
            assert not any(field in json.dumps(data) for field in
                           ("approval_token", "nonce", "storage_uri", "supplier_tax_id", "file_hash"))
            if tool.name == "get_invoice":
                assert data["source"] == ("local API" if invoice_id else "demo")
                if data["currency"] != data["order_currency"]:
                    assert data["limit"] is None and data["required_role"] is None
                if not invoice_id:
                    assert data["lines"][0]["pending"] == "20"
                    assert data["currency"] == data["order_currency"] == "USD"
            if tool.name == "search_policy":
                assert data["policies"][0]["id"] == "P1"
            print("PASS", tool.name)
        assert (await session.call_tool("search_documents", {"query": ""})).isError


if __name__ == "__main__":
    parser = argparse.ArgumentParser()
    parser.add_argument("--invoice-id", type=UUID)
    parser.add_argument("--port", type=int, default=8000)
    options = parser.parse_args()
    asyncio.run(check(options.invoice_id, options.port))
