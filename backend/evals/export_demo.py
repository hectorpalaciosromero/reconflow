"""Generate demo snapshots for the web sandbox and MCP from the same policy engine."""
import argparse
import asyncio
from decimal import Decimal
import json
from pathlib import Path
from uuid import UUID

from app.config import Settings
from app.copilot.agent import investigate
from app.copilot.cases import CaseFile, CaseLine, Investigation, Note, Receipt

OUT = Path(__file__).resolve().parents[2] / "frontend/src/lib/copilot-demo.json"
SKU = "SKU-VALVE-40"


def demo_case(received: int = 80) -> CaseFile:
    receipts = [Receipt(number="GR-2026-1002", quantities={SKU: Decimal(80)})]
    if received > 80:
        receipts.append(Receipt(number="GR-2026-1002-B", quantities={SKU: Decimal(received - 80)}))
    return CaseFile(
        id=UUID(int=1002), invoice="F002-000881", order="PO-2026-1002", status="NEEDS_REVIEW",
        currency="USD", order_currency="USD", total=Decimal("5310.00"), order_total=Decimal("5310.00"),
        limit=Decimal("5000.00"),
        required_role="FINANCE_MANAGER", receipts_changed=received != 80, flags=[],
        lines=[CaseLine(sku=SKU, ordered=100, received=received, billed=100,
                        pending=100-received, unit_price=45, flags=[])], receipts=receipts,
        history=[{"stage": "3WAY_MATCH", "action": "FLAGGED_FOR_HITL"}],
    )


async def export() -> str:
    settings = Settings(_env_file=None, copilot_gemini_enabled=False)
    case = demo_case()
    note = Note(author="supplier", text="Our driver delivered the final 20 valves during the second shift.",
                sku=SKU, order=case.order)
    reports = [
        await investigate(case, Investigation(), settings),
        await investigate(case, Investigation(notes=[note]), settings),
        await investigate(demo_case(100), Investigation(), settings),
    ]
    return json.dumps({"case": case.model_dump(mode="json"),
                       "reports": [r.model_dump(mode="json") for r in reports]},
                      indent=2, ensure_ascii=False) + "\n"


if __name__ == "__main__":
    parser = argparse.ArgumentParser()
    parser.add_argument("--check", action="store_true")
    result = asyncio.run(export())
    if parser.parse_args().check:
        if OUT.read_text(encoding="utf-8") != result:
            raise SystemExit("Demo out of date. Run python -m evals.export_demo from backend/.")
    else:
        OUT.write_text(result, encoding="utf-8", newline="\n")
