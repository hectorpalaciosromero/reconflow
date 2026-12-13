from uuid import UUID

from fastapi import APIRouter, Depends, Response
from sqlalchemy.orm import Session

from app.config import Settings, get_settings
from app.copilot.agent import Report, investigate
from app.copilot.cases import CaseFile, Investigation, load_case
from app.database import get_db

router = APIRouter(prefix="/api/v1/invoices", tags=["ReconFlow Copilot"])


def case_snapshot(
    invoice_id: UUID, response: Response, db: Session = Depends(get_db),
    settings: Settings = Depends(get_settings),
) -> CaseFile:
    response.headers["Cache-Control"] = "no-store"
    case = load_case(db, invoice_id, settings)
    # Release the read transaction before waiting for a model response.
    db.rollback()
    return case


@router.get("/{invoice_id}/case", response_model=CaseFile)
def get_case(case: CaseFile = Depends(case_snapshot)) -> CaseFile:
    return case


@router.post("/{invoice_id}/investigate", response_model=Report)
async def investigate_invoice(
    request: Investigation, case: CaseFile = Depends(case_snapshot),
    settings: Settings = Depends(get_settings),
) -> Report:
    return await investigate(case, request, settings)
