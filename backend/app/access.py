"""Single-organization access control. Only a local demo can simulate an approver."""
from dataclasses import dataclass
from hashlib import sha256
from secrets import compare_digest
from uuid import UUID

from fastapi import Depends, HTTPException, Request
from sqlalchemy.orm import Session

from app.config import Reviewer, Settings, get_settings
from app.database import get_db
from app.models import Invoice


@dataclass(frozen=True)
class Actor:
    name: str
    user: Reviewer | None = None
    workflow: bool = False

    @property
    def restricted(self) -> bool:
        return self.user is not None and "*" not in self.user.orders

    def check_order(self, number: str | None) -> None:
        if self.restricted and number not in self.user.orders:
            raise HTTPException(403, "Order outside reviewer scope")


def identify(request: Request, settings: Settings = Depends(get_settings)) -> Actor:
    scheme, _, token = request.headers.get("authorization", "").partition(" ")
    if scheme.lower() == "bearer" and token:
        if settings.workflow_api_key and compare_digest(token.encode(), settings.workflow_api_key.encode()):
            return Actor("n8n", workflow=True)
        digest = sha256(token.encode()).hexdigest()
        for name, user in settings.reviewers.items():
            if compare_digest(user.key_sha256, digest):
                return Actor(name, user)
    elif settings.local_demo:
        return Actor("demo")
    raise HTTPException(401, "A valid reviewer or service credential is required")


def reviewer(actor: Actor = Depends(identify)) -> Actor:
    if actor.workflow:
        raise HTTPException(403, "The workflow service cannot act as a reviewer")
    return actor


def invoice_access(invoice_id: UUID, db: Session = Depends(get_db),
                   actor: Actor = Depends(reviewer)) -> Actor:
    if actor.restricted:
        invoice = db.get(Invoice, invoice_id)
        actor.check_order(invoice.po_number if invoice else None)
    return actor


def processing(actor: Actor = Depends(identify)) -> Actor:
    if actor.restricted:
        raise HTTPException(403, "Processing requires access to all orders")
    return actor


def operator(actor: Actor = Depends(reviewer)) -> Actor:
    if actor.restricted:
        raise HTTPException(403, "Only unrestricted operators can access this resource")
    return actor
