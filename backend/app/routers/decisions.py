import uuid

from fastapi import APIRouter, Depends
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.config import Settings, get_settings
from app.database import get_db
from app.errors import DomainError, NotFoundError, StateConflictError
from app.models import ApprovalToken, Invoice
from app.schemas import DecisionResponse, SignedDecisionRequest
from app.services.hmac_tokens import create_signed_token
from app.services.reconciliation import apply_signed_decision

router = APIRouter(prefix="/api/v1/invoices", tags=["HITL Decisions"])


@router.post("/{invoice_id}/decision", response_model=DecisionResponse)
def submit_decision(
    invoice_id: uuid.UUID,
    request: SignedDecisionRequest,
    db: Session = Depends(get_db),
    settings: Settings = Depends(get_settings),
) -> DecisionResponse:
    return apply_signed_decision(
        db,
        invoice_id=invoice_id,
        request=request,
        settings=settings,
    )


@router.post("/{invoice_id}/sandbox-token")
def issue_dev_review_token(
    invoice_id: uuid.UUID,
    db: Session = Depends(get_db),
    settings: Settings = Depends(get_settings),
) -> dict[str, str]:
    """Issues a fresh signed token strictly outside production for interactive console demos."""
    if settings.app_env == "production":
        raise DomainError(
            status_code=403,
            error_type="https://reconflow.dev/errors/forbidden-in-production",
            title="Sandbox Token Disabled",
            detail="Interactive token issuance is disabled in production; use signed chat callbacks.",
        )

    invoice = db.get(Invoice, invoice_id)
    if invoice is None:
        raise NotFoundError("Invoice", str(invoice_id))
    if invoice.status != "NEEDS_REVIEW" or invoice.computed_total is None:
        raise StateConflictError("Invoice must be in NEEDS_REVIEW state to issue a review token")

    token_str, claims, expires_at = create_signed_token(
        invoice_id=str(invoice.id),
        amount=invoice.computed_total,
        secret=settings.hmac_secret,
        ttl_seconds=settings.hmac_ttl_seconds,
    )
    db.add(
        ApprovalToken(
            invoice_id=invoice.id,
            nonce=claims.nonce,
            required_role=claims.required_role,
            max_amount=claims.max_amount,
            expires_at=expires_at,
        )
    )
    db.commit()

    return {
        "token": token_str,
        "required_role": claims.required_role,
        "expires_at": expires_at.isoformat(),
    }
