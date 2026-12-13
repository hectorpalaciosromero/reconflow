import base64
from dataclasses import dataclass
from datetime import datetime, timedelta, timezone
from decimal import Decimal
import hashlib
import hmac
import json
import secrets

from app.errors import InvalidApprovalTokenError

ROLE_RANK: dict[str, int] = {
    "FINANCE_ANALYST": 1,
    "FINANCE_MANAGER": 2,
    "CFO": 3,
}

ROLE_MAX_AMOUNT: dict[str, Decimal] = {
    "FINANCE_ANALYST": Decimal("5000.00"),
    "FINANCE_MANAGER": Decimal("50000.00"),
    "CFO": Decimal("999999999.99"),
}


@dataclass(frozen=True)
class SignedApprovalClaims:
    invoice_id: str
    nonce: str
    required_role: str
    max_amount: Decimal
    exp: int


def required_role_for_amount(amount: Decimal) -> tuple[str, Decimal]:
    if amount <= ROLE_MAX_AMOUNT["FINANCE_ANALYST"]:
        return "FINANCE_ANALYST", ROLE_MAX_AMOUNT["FINANCE_ANALYST"]
    if amount <= ROLE_MAX_AMOUNT["FINANCE_MANAGER"]:
        return "FINANCE_MANAGER", ROLE_MAX_AMOUNT["FINANCE_MANAGER"]
    return "CFO", ROLE_MAX_AMOUNT["CFO"]


def _b64url_encode(raw: bytes) -> str:
    return base64.urlsafe_b64encode(raw).rstrip(b"=").decode("ascii")


def _b64url_decode(raw: str) -> bytes:
    padding = "=" * (-len(raw) % 4)
    return base64.urlsafe_b64decode(f"{raw}{padding}".encode("ascii"))


def create_signed_token(
    *,
    invoice_id: str,
    amount: Decimal,
    secret: str,
    ttl_seconds: int,
) -> tuple[str, SignedApprovalClaims, datetime]:
    nonce = secrets.token_hex(16)
    required_role, max_amount = required_role_for_amount(amount)
    expires_at = datetime.now(timezone.utc) + timedelta(seconds=ttl_seconds)
    claims = SignedApprovalClaims(
        invoice_id=invoice_id,
        nonce=nonce,
        required_role=required_role,
        max_amount=max_amount,
        exp=int(expires_at.timestamp()),
    )
    return sign_claims(claims, secret), claims, expires_at


def sign_claims(claims: SignedApprovalClaims, secret: str) -> str:
    payload_dict = {
        "invoice_id": claims.invoice_id,
        "nonce": claims.nonce,
        "required_role": claims.required_role,
        "max_amount": str(claims.max_amount),
        "exp": claims.exp,
    }
    payload_b64 = _b64url_encode(json.dumps(payload_dict, separators=(",", ":"), sort_keys=True).encode("utf-8"))
    signature = hmac.new(secret.encode("utf-8"), payload_b64.encode("ascii"), hashlib.sha256).digest()
    sig_b64 = _b64url_encode(signature)
    return f"{payload_b64}.{sig_b64}"


def callback_button(action: str, nonce: str, secret: str) -> str:
    """57 ASCII bytes. The invoice, role, expiry and usage stay in the approval ledger."""
    prefix = f"{action}.{nonce}"
    mac = hmac.digest(secret.encode(), ("telegram-v1:" + prefix).encode(), "sha256")[:16]
    return f"{prefix}.{_b64url_encode(mac)}"


def verify_signed_token(token: str, secret: str) -> SignedApprovalClaims:
    parts = token.split(".")
    if len(parts) != 2:
        raise InvalidApprovalTokenError("Malformed approval token format")

    payload_b64, sig_b64 = parts
    expected_sig = hmac.new(secret.encode("utf-8"), payload_b64.encode("ascii"), hashlib.sha256).digest()
    try:
        provided_sig = _b64url_decode(sig_b64)
    except Exception as exc:
        raise InvalidApprovalTokenError("Corrupted token signature encoding") from exc

    if not hmac.compare_digest(expected_sig, provided_sig):
        raise InvalidApprovalTokenError("Invalid HMAC approval token signature")

    try:
        payload = json.loads(_b64url_decode(payload_b64).decode("utf-8"))
        claims = SignedApprovalClaims(
            invoice_id=str(payload["invoice_id"]),
            nonce=str(payload["nonce"]),
            required_role=str(payload["required_role"]),
            max_amount=Decimal(str(payload["max_amount"])),
            exp=int(payload["exp"]),
        )
    except Exception as exc:
        raise InvalidApprovalTokenError("Malformed approval token claims") from exc

    now_ts = int(datetime.now(timezone.utc).timestamp())
    if claims.exp < now_ts:
        raise InvalidApprovalTokenError("Approval token has expired")

    return claims


def assert_role_authorized(approver_role: str, required_role: str, amount: Decimal) -> None:
    if approver_role not in ROLE_RANK or required_role not in ROLE_RANK:
        raise InvalidApprovalTokenError("Unknown approver role")
    if ROLE_RANK[approver_role] < ROLE_RANK[required_role]:
        raise InvalidApprovalTokenError(
            f"Role {approver_role} is not authorized to approve amount {amount}; requires {required_role}"
        )
    if amount > ROLE_MAX_AMOUNT[approver_role]:
        raise InvalidApprovalTokenError(
            f"Amount {amount} exceeds role ceiling {ROLE_MAX_AMOUNT[approver_role]} for {approver_role}"
        )
