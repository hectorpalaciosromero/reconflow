"""Validate a native Telegram callback before passing it to the atomic review service."""
from datetime import timezone
from secrets import compare_digest

from fastapi import APIRouter, Depends, Header, HTTPException
from pydantic import BaseModel, Field
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.access import Actor
from app.config import Settings, get_settings
from app.database import get_db
from app.errors import StateConflictError
from app.models import ApprovalToken, Invoice
from app.schemas import DecisionResponse, SignedDecisionRequest
from app.services.hmac_tokens import SignedApprovalClaims, callback_button, sign_claims
from app.services.reconciliation import apply_signed_decision

router = APIRouter(prefix="/api/v1/telegram", tags=["Telegram"])


class Identity(BaseModel):
    id: int


class Message(BaseModel):
    chat: Identity


class Callback(BaseModel):
    id: str = Field(min_length=1, max_length=128)
    sender: Identity = Field(alias="from")
    message: Message
    data: str = Field(pattern=r"^[AR]\.[a-f0-9]{32}\.[A-Za-z0-9_-]{22}$")


class Update(BaseModel):
    callback_query: Callback


@router.post("/callback", response_model=DecisionResponse)
def process_callback(update: Update, x_telegram_bot_api_secret_token: str = Header(default=""),
                     settings: Settings = Depends(get_settings), db: Session = Depends(get_db)):
    query = update.callback_query
    secret = settings.telegram_webhook_secret
    if (len(secret) < 32 or settings.hmac_secret.startswith("changeme")
            or not compare_digest(secret.encode(), x_telegram_bot_api_secret_token.encode())
            or str(query.message.chat.id) != settings.telegram_chat_id):
        raise HTTPException(403, "Invalid Telegram source")
    actor = next((Actor(name, u) for name, u in settings.reviewers.items()
                  if u.telegram_id == query.sender.id), None)
    if not actor:
        raise HTTPException(403, "Unregistered reviewer")
    action, nonce, _ = query.data.split(".")
    if not compare_digest(query.data, callback_button(action, nonce, settings.hmac_secret)):
        raise HTTPException(403, "Invalid Telegram action")
    record = db.scalar(select(ApprovalToken).where(ApprovalToken.nonce == nonce))
    if not record or record.used_at:
        raise StateConflictError("Review button is unavailable or already used")
    invoice = db.get(Invoice, record.invoice_id)
    if not invoice:
        raise StateConflictError("Invoice no longer available")
    actor.check_order(invoice.po_number)
    expires = record.expires_at
    if expires.tzinfo is None:
        expires = expires.replace(tzinfo=timezone.utc)
    claims = SignedApprovalClaims(str(invoice.id), nonce, record.required_role, record.max_amount,
                                  int(expires.timestamp()))
    request = SignedDecisionRequest(
        token=sign_claims(claims, settings.hmac_secret), decision="APPROVE" if action == "A" else "REJECT",
        approver_id=actor.name, approver_role=actor.user.role, comment="Verified Telegram callback",
    )
    return apply_signed_decision(db, invoice_id=invoice.id, request=request, settings=settings)
