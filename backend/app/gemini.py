"""Shared REST defaults without a dependency on either FastAPI or the MCP SDK."""
from typing import Any

DEFAULT_MODEL = "gemini-3.5-flash-lite"


def response_text(data: dict[str, Any]) -> str:
    parts = data["candidates"][0]["content"]["parts"]
    texts = [p["text"] for p in parts if isinstance(p, dict) and not p.get("thought") and "text" in p]
    if not texts or not all(isinstance(t, str) for t in texts):
        raise ValueError("Expected a textual structured answer")
    return "".join(texts)
