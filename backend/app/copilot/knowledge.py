"""Versioned local corpus shared by the API and the isolated MCP process."""
from collections import Counter
from math import log
import re
import unicodedata

POLICIES = {
    "P1": ("Receipt evidence", "Only posted goods receipts count. A supplier message or a delivery note is a claim, not a warehouse posting.", "recepción almacén proveedor entrega cantidad quantity evidence shipment"),
    "P2": ("Approval limit", "Compare the invoice total including tax to the effective automatic limit. Exceeding it requires human review even when quantities match.", "importe factura monto límite gerente supervisor gerencia autorización approval manager threshold"),
    "P3": ("Missing goods", "Request the missing receipt or a correction. When accounts conflict, reconcile both statements against the receiving log.", "faltante corrección discrepancias diferencia shortage missing quantity discrepancy"),
    "P4": ("Order and SKU", "Match the current order and SKU. Discard unrelated messages. A correction supersedes an earlier statement from the same source.", "orden pedido producto retiro rectificación vigencia order partial"),
    "P5": ("Other exceptions", "Ask a reviewer to check price, currency, unknown items or supplier discrepancies before proceeding. Never infer acceptance from quantity alone.", "precio moneda proveedor identidad códigos review variance mismatch"),
}


def normalize(text: str) -> str:
    return "".join(c for c in unicodedata.normalize("NFKD", text.casefold())
                   if not unicodedata.combining(c))


def _terms(text: str) -> list[str]:
    return [word for word in re.findall(r"\w+", normalize(text))
            if len(word) > 2 and word not in {"the", "and", "del", "con", "las", "los", "por", "que"}]


def search_policy(query: str, limit: int = 3) -> list[dict[str, str]]:
    """BM25 over a tiny bilingual index. Zero lexical hits means no evidence."""
    terms = set(_terms(query))
    docs = {key: Counter(_terms(" ".join(parts))) for key, parts in POLICIES.items()}
    avg = sum(doc.total() for doc in docs.values()) / len(docs)
    scores = dict.fromkeys(docs, 0.0)
    for term in sorted(terms):
        df = sum(term in doc for doc in docs.values())
        weight = log(1 + (len(docs) - df + 0.5) / (df + 0.5))
        for key, doc in docs.items():
            freq = doc[term]
            scores[key] += weight * 2.2 * freq / (freq + 1.2 * (0.25 + 0.75 * doc.total() / avg))
    return [
        {"id": key, "title": POLICIES[key][0], "text": POLICIES[key][1], "version": "1"}
        for key in sorted(scores, key=scores.get, reverse=True) if scores[key] > 0
    ][:max(0, min(limit, len(docs)))]
