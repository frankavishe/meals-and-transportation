"""The payment-provider port (constitution Principle VII): ClickPesa and a dev mock."""

from dataclasses import dataclass
from typing import Protocol

SUCCEEDED = "SUCCEEDED"
FAILED = "FAILED"
PENDING = "PENDING"
IGNORED = "IGNORED"  # ON-HOLD / REFUNDED / REVERSED: left for Phase 7 reconciliation

_STATUS_MAP = {
    "SUCCESS": SUCCEEDED,
    "SETTLED": SUCCEEDED,
    "FAILED": FAILED,
    "PROCESSING": PENDING,
    "PENDING": PENDING,
}


def map_status(raw: str | None) -> str:
    return _STATUS_MAP.get((raw or "").upper(), IGNORED)


@dataclass(frozen=True)
class ProviderResult:
    status: str  # SUCCEEDED | FAILED | PENDING | IGNORED
    raw_status: str | None = None
    provider_reference: str | None = None
    amount: int | None = None
    message: str | None = None


@dataclass(frozen=True)
class WebhookEvent:
    order_reference: str
    result: ProviderResult


class ProviderError(Exception):
    """The provider could not be reached or refused the request."""


class BadSignature(Exception):
    """A webhook's checksum is missing or does not verify."""


class PaymentProvider(Protocol):
    name: str

    def initiate(self, order_reference: str, amount: int, phone: str) -> ProviderResult:
        """Send a USSD push. `phone` is normalised `+255XXXXXXXXX`."""
        ...

    def query(self, order_reference: str) -> ProviderResult: ...

    def parse_webhook(self, body: dict) -> WebhookEvent | None:
        """Verify and parse. Raises BadSignature; returns None for non-payment events."""
        ...


def parse_amount(value) -> int | None:
    """Provider amounts arrive as "5000", 5000 or "5000.00"; return whole TZS or None."""
    if value is None or isinstance(value, bool):
        return None
    try:
        text = str(value).strip()
        whole, _, fraction = text.partition(".")
        if fraction and fraction.strip("0"):
            return None  # not a whole shilling amount
        return int(whole)
    except ValueError:
        return None


PAYMENT_EVENTS = ("PAYMENT RECEIVED", "PAYMENT FAILED")


def event_from_payload(body: dict) -> WebhookEvent | None:
    """Shared ClickPesa webhook parsing (the mock uses the same wire format)."""
    if body.get("event") not in PAYMENT_EVENTS:
        return None
    data = body.get("data") or {}
    order_reference = data.get("orderReference")
    if not isinstance(order_reference, str) or not order_reference:
        return None
    raw = data.get("status") or ("SUCCESS" if body["event"] == "PAYMENT RECEIVED" else "FAILED")
    return WebhookEvent(
        order_reference=order_reference,
        result=ProviderResult(
            status=map_status(raw),
            raw_status=str(raw)[:20],
            provider_reference=(str(data["id"])[:100] if data.get("id") else None),
            amount=parse_amount(data.get("collectedAmount")),
            message=(str(data["message"])[:300] if data.get("message") else None),
        ),
    )


def signed_body_ok(body: dict, key: str, verify) -> bool:
    """The checksum may sit at the top level or inside `data` (docs are not explicit)."""
    if "checksum" in body:
        return verify(body, key)
    data = body.get("data")
    if isinstance(data, dict) and "checksum" in data:
        return verify(data, key)
    return False
