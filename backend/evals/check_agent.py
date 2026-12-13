"""Test the Gemini transport and agent loop against the real stdio server without network access."""
import asyncio
import json
import sys

import httpx
from mcp import ClientSession, StdioServerParameters
from mcp.client.stdio import stdio_client

from app.mcp_agent import Gemini, run


async def check() -> None:
    requests = []

    def model(request: httpx.Request) -> httpx.Response:
        body = json.loads(request.content)
        prompt = json.loads(body["contents"][0]["parts"][0]["text"])
        requests.append(prompt)
        assert request.headers["x-goog-api-key"] == "fixture-key"
        assert "fixture-key" not in str(request.url) + str(body)
        evidence = prompt["evidence"]
        assert evidence["get_invoice"]["lines"][0]["pending"] == "20"
        if "get_goods_receipts" not in evidence:
            answer = dict(action="get_goods_receipts", query="", answer="", citations=[])
        elif "search_policy" not in evidence:
            answer = dict(action="search_policy", query="approval limit", answer="", citations=[])
        else:
            assert evidence["search_policy"]["policies"][0]["id"] == "P2"
            answer = dict(action="finish", query="", answer="Falta acreditar la recepción.",
                          citations=["get_invoice", "get_goods_receipts", "search_policy"])
        return httpx.Response(200, json={"candidates": [{"content": {"parts": [{"text": json.dumps(answer)}]}}]})

    params = StdioServerParameters(command=sys.executable, args=["-B", "-m", "app.mcp_server"])
    async with stdio_client(params) as streams, ClientSession(*streams) as session:
        await session.initialize()
        async with httpx.AsyncClient(transport=httpx.MockTransport(model)) as http:
            answer, trace = await run(session, Gemini(http, "fixture", "fixture-key"), "¿Qué queda pendiente?")
        assert len(requests) == 3 and trace == answer.citations
        for invalid in [
            dict(action="finish", query="", answer="Unsupported", citations=["get_invoice", "search_policy"]),
            dict(action="get_invoice", query="", answer="", citations=[]),
            dict(action="search_policy", query="", answer="", citations=[]),
            dict(action="approve", query="", answer="", citations=[]),
        ]:
            def fake(request: httpx.Request) -> httpx.Response:
                return httpx.Response(200, json={"candidates": [{"content": {"parts": [
                    {"text": json.dumps(invalid)}]}}]})

            async with httpx.AsyncClient(transport=httpx.MockTransport(fake)) as http:
                try:
                    await run(session, Gemini(http, "fixture", "fixture-key"), "test")
                except ValueError:
                    continue
                raise AssertionError("Invalid action was accepted")
    print("PASS agent loop with real MCP, mocked Gemini, invalid actions and unsupported citations")


if __name__ == "__main__":
    asyncio.run(check())
