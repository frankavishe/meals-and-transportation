"""Guardian sign-in: phone one-time codes and signed session tokens (research R7).

Codes are 6 digits, stored only as HMAC(AUTH_SECRET, phone:code), valid for a few
minutes, single-use and locked after too many wrong attempts. Requests are rate-limited
per phone, and unknown phones are treated exactly like known ones (a row that can never
verify), so responses never reveal whether a number is registered. Real SMS is Phase 6;
in dev the code is returned to the caller and logged.
"""

import hashlib
import hmac
import logging
import secrets
import uuid
from datetime import UTC, datetime, timedelta

import jwt
from sqlalchemy import func, select, text
from sqlalchemy.orm import Session

from app.config import settings
from app.ledger.errors import DomainError
from app.models import Guardian, GuardianOtp

log = logging.getLogger("kadi.auth")

TOKEN_TYPE = "guardian"


def _now() -> datetime:
    return datetime.now(UTC)


def _code_hash(phone: str, code: str) -> str:
    message = f"{phone}:{code}".encode()
    return hmac.new(settings.auth_secret.encode(), message, hashlib.sha256).hexdigest()


def _invalid() -> DomainError:
    return DomainError("OTP_INVALID", "The code is wrong or has expired. Request a new code.")


def request_otp(session: Session, phone: str) -> str | None:
    """Create a code for `phone` (already normalised). Returns the code for dev display,
    or None for an unknown phone. Raises OTP_RATE_LIMITED."""
    # Serialise requests for the same phone so the rate limit cannot be raced.
    session.execute(text("SELECT pg_advisory_xact_lock(hashtext(:p))"), {"p": f"otp:{phone}"})
    now = _now()
    recent = session.scalar(
        select(func.count())
        .select_from(GuardianOtp)
        .where(
            GuardianOtp.phone == phone,
            GuardianOtp.created_at >= now - timedelta(minutes=settings.otp_window_min),
        )
    )
    if recent >= settings.otp_max_requests:
        session.rollback()
        raise DomainError(
            "OTP_RATE_LIMITED",
            f"Too many codes requested. Try again in {settings.otp_window_min} minutes.",
        )

    guardian = session.scalar(select(Guardian).where(Guardian.phone == phone))
    code = f"{secrets.randbelow(1_000_000):06d}"
    session.add(
        GuardianOtp(
            guardian_id=guardian.id if guardian else None,
            phone=phone,
            code_hash=_code_hash(phone, code) if guardian else secrets.token_hex(32),
            expires_at=now + timedelta(minutes=settings.otp_ttl_min),
            created_at=now,
        )
    )
    session.commit()
    if guardian is None:
        return None
    if settings.app_env == "dev":
        log.info("Dev OTP for %s: %s", phone, code)
    return code


def verify_otp(session: Session, phone: str, code: str) -> Guardian:
    now = _now()
    otp = session.scalar(
        select(GuardianOtp)
        .where(GuardianOtp.phone == phone, GuardianOtp.consumed_at.is_(None))
        .order_by(GuardianOtp.created_at.desc())
        .limit(1)
        .with_for_update()
    )
    if (
        otp is None
        or otp.guardian_id is None
        or otp.expires_at <= now
        or otp.attempts >= settings.otp_max_attempts
    ):
        session.rollback()
        raise _invalid()
    if not hmac.compare_digest(otp.code_hash, _code_hash(phone, code)):
        otp.attempts += 1
        session.commit()
        raise _invalid()
    otp.consumed_at = now
    session.commit()
    guardian = session.get(Guardian, otp.guardian_id)
    if guardian is None:
        raise _invalid()
    return guardian


def issue_token(guardian_id: uuid.UUID) -> tuple[str, datetime]:
    now = _now()
    expires = now + timedelta(hours=settings.session_ttl_hours)
    claims = {"sub": str(guardian_id), "typ": TOKEN_TYPE, "iat": now, "exp": expires}
    return jwt.encode(claims, settings.auth_secret, algorithm="HS256"), expires


def decode_token(token: str) -> uuid.UUID:
    unauthenticated = DomainError("UNAUTHENTICATED", "Sign in again")
    try:
        claims = jwt.decode(
            token,
            settings.auth_secret,
            algorithms=["HS256"],
            options={"require": ["exp", "sub"]},
        )
        if claims.get("typ") != TOKEN_TYPE:
            raise unauthenticated
        return uuid.UUID(claims["sub"])
    except (jwt.PyJWTError, ValueError) as exc:
        raise unauthenticated from exc
