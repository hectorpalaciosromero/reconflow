"""Compare the investigation service with the labeled Spanish single-SKU cases."""
import argparse
import asyncio
from collections import Counter
from decimal import Decimal
import json
from pathlib import Path
from time import perf_counter
from uuid import uuid4

from app.config import Settings
from app.copilot.agent import investigate
from app.copilot.cases import CaseFile, CaseLine, Investigation, Note, Receipt

ROOT = Path(__file__).resolve().parent
KINDS = {"unknown": "sin_datos", "reported": "entrega_declarada", "planned": "entrega_programada",
         "correction": "error_factura", "conflict": "versiones_opuestas", "covered": "cantidad_conforme"}
ACTIONS = {
    "Request receiving records": "pedir_datos",
    "Verify delivery with the warehouse": "verificar_almacen",
    "Follow up on the shipment": "seguir_entrega",
    "Request a corrected invoice": "pedir_correccion",
    "Compare both accounts": "contrastar_versiones",
    "Route to FINANCE_MANAGER": "derivar_gerencia",
    "Recheck the match with updated records": "devolver_al_motor",
}
AUTHORS = {"Proveedor": "supplier", "Almacén": "warehouse", "Compras": "purchasing"}


def read(name: str) -> list[dict]:
    return [json.loads(line, parse_float=Decimal) for line in
            (ROOT / (name + ".jsonl")).read_text(encoding="utf-8").splitlines() if line.strip()]


def adapt(row: dict) -> tuple[CaseFile, list[Note]]:
    invoice = row["factura"]
    sku, total = invoice["sku"], Decimal(invoice["total_usd"])
    billed, received = invoice["facturadas"], row["recepcion"]["recibidas"]
    # These fixtures isolate recommendations. Amounts and quantities in API tests come from the matcher.
    line = CaseLine(sku=sku, ordered=row["orden"]["pedidas"], received=received, billed=billed,
                    pending=max(0, billed-received), unit_price=45, flags=[])
    case = CaseFile(id=uuid4(), invoice=invoice["numero"], order=invoice["orden"], status="NEEDS_REVIEW",
                    currency="USD", order_currency="USD", total=total, order_total=total, limit=5000,
                    flags=[], history=[],
                    required_role="FINANCE_MANAGER" if total > 5000 else "FINANCE_ANALYST",
                    receipts_changed=False, lines=[line],
                    receipts=[Receipt(number="R", quantities={sku: received})])
    return case, [Note(author=AUTHORS[m["autor"]], order=m["orden"], sku=m["sku"], text=m["contenido"])
                  for m in row["mensajes"]]


async def run(gemini: bool) -> None:
    settings = Settings(_env_file=None)
    if gemini and not (settings.copilot_gemini_enabled and settings.gemini_api_key.strip()):
        raise SystemExit("Set COPILOT_GEMINI_ENABLED=true and GEMINI_API_KEY in the process environment.")
    labels = read("clave")
    expected = {item["id"]: item for item in labels}
    seen = set()
    failed = 0
    for group in ["desarrollo", "prueba"]:
        rows = read(group)
        if len(rows) != 10:
            raise SystemExit("Expected ten cases per split")
        passed = 0
        modes = Counter()
        start = perf_counter()
        for row in rows:
            uid = row["id"]
            if uid in seen:
                raise SystemExit("Repeated ID " + uid)
            seen.add(uid)
            case, notes = adapt(row)
            report = await investigate(case, Investigation(notes=notes, use_ai=gemini), settings)
            modes[report.mode] += 1
            key = expected[uid]
            finding = report.findings[0]
            sources = {s.id for s in report.sources}
            cited = {ref for f in report.findings for ref in f.refs}
            checks = {
                "classification": KINDS.get(finding.kind) == key["tipo"],
                "action": ACTIONS.get(report.action) == key["siguiente_paso"],
                "quantity": (finding.title.startswith(str(key["pendientes"]) + " pending")
                             if key["pendientes"] else finding.kind == "covered"),
                "limit": any(f.kind == "limit" for f in report.findings) == key["requiere_gerencia"],
                "citations": set(key["fuentes"]) <= cited <= sources,
                "provider": report.mode != "fallback",
            }
            if all(checks.values()):
                passed += 1
            else:
                failed += 1
                print(uid, "failed", ", ".join(k for k, ok in checks.items() if not ok))
        print(f"{group}: {passed}/{len(rows)}  {dict(modes)}  {(perf_counter()-start)*1000:.1f} ms")
    if failed or set(expected) != seen or len(labels) != 20:
        raise SystemExit(1)


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--gemini", action="store_true", help="Opt into billed calls for eligible synthetic notes.")
    asyncio.run(run(parser.parse_args().gemini))
