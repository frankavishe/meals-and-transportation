"""Terminal device authentication (research R2, R3).

Each device's secret is HMAC-SHA256(DEVICE_SECRET_MASTER, "device:" + id), in hex. The server
never stores it: it derives it again to verify a request. A request is signed as

    HMAC-SHA256(secret, METHOD \\n PATH \\n TIMESTAMP \\n NONCE \\n sha256hex(body))

The key is the secret's 64 hex characters as UTF-8 bytes, which is what the browser terminal
imports with WebCrypto.
"""

import hashlib
import hmac
import re
import uuid
from datetime import UTC, datetime, timedelta

from sqlalchemy import delete
from sqlalchemy.dialects.postgresql import insert
from sqlalchemy.orm import Session

from app.config import settings
from app.ledger.errors import DomainError
from app.models import Device, DeviceNonce
from app.models.canteen import DEVICE_ACTIVE

NONCE_RE = re.compile(r"^[A-Za-z0-9-]{16,64}$")
SIGNATURE_RE = re.compile(r"^[0-9a-fA-F]{64}$")


def derive_secret(device_id: uuid.UUID | str) -> str:
    message = f"device:{device_id}".encode()
    return hmac.new(settings.device_secret_master.encode(), message, hashlib.sha256).hexdigest()


def string_to_sign(method: str, path: str, ts: str, nonce: str, body: bytes) -> str:
    body_hash = hashlib.sha256(body or b"").hexdigest()
    return f"{method.upper()}\n{path}\n{ts}\n{nonce}\n{body_hash}"


def sign(secret: str, method: str, path: str, ts: str, nonce: str, body: bytes) -> str:
    message = string_to_sign(method, path, ts, nonce, body).encode()
    return hmac.new(secret.encode(), message, hashlib.sha256).hexdigest()


def _unauthorised() -> DomainError:
    # One generic message: the terminal must not learn which check failed.
    return DomainError("DEVICE_UNAUTHORISED", "Device not authorised")


def verify_request(
    session: Session,
    *,
    device_id: str | None,
    ts: str | None,
    nonce: str | None,
    signature: str | None,
    method: str,
    path: str,
    body: bytes,
    now: datetime | None = None,
) -> Device:
    """Check a signed request in the R3 order, consume its nonce and return the device."""
    now = now or datetime.now(UTC)

    # 1. Headers present and well formed.
    if (
        not (device_id and ts and nonce and signature)
        or not NONCE_RE.fullmatch(nonce)
        or not SIGNATURE_RE.fullmatch(signature)
    ):
        raise _unauthorised()
    try:
        parsed_id = uuid.UUID(device_id)
        timestamp = int(ts)
    except ValueError:
        raise _unauthorised() from None

    # 2. Device exists and is active.
    device = session.get(Device, parsed_id)
    if device is None or device.status != DEVICE_ACTIVE:
        session.rollback()
        raise _unauthorised()

    # 3. Clock within the allowed skew.
    if abs(now.timestamp() - timestamp) > settings.device_clock_skew_s:
        session.rollback()
        raise DomainError("DEVICE_CLOCK_SKEW", "Terminal clock is wrong; set the correct time")

    # 4. Signature, in constant time.
    expected = sign(derive_secret(device.id), method, path, ts, nonce, body)
    if not hmac.compare_digest(expected, signature.lower()):
        session.rollback()
        raise _unauthorised()

    # 5. Nonce never used before. Committed now, before the handler runs.
    inserted = session.execute(
        insert(DeviceNonce)
        .values(device_id=device.id, nonce=nonce, created_at=now)
        .on_conflict_do_nothing()
        .returning(DeviceNonce.nonce)
    ).first()
    if inserted is None:
        session.rollback()
        raise _unauthorised()
    session.execute(
        delete(DeviceNonce).where(
            DeviceNonce.created_at < now - timedelta(minutes=settings.device_nonce_ttl_min)
        )
    )
    device.last_seen_at = now
    session.commit()
    return device
