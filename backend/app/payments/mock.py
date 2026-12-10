"""In-process stand-in for ClickPesa (local development and tests).

Same webhook wire format and checksum algorithm as ClickPesa, signed with a fixed dev key,
so the real verification path runs locally. A payer number ending in 0000 fails at once.
"""

from app.payments.base import (
    FAILED,
    PENDING,
    BadSignature,
    ProviderResult,
    WebhookEvent,
    event_from_payload,
    signed_body_ok,
)
from app.payments.checksum import compute_checksum, verify_checksum

MOCK_CHECKSUM_KEY = "mock-dev-checksum-key"


class MockProvider:
    name = "MOCK"

    def initiate(self, order_reference: str, amount: int, phone: str) -> ProviderResult:
        if phone.endswith("0000"):
            return ProviderResult(
                status=FAILED, raw_status="FAILED", message="Mock: payer number rejected"
            )
        return ProviderResult(
            status=PENDING, raw_status="PROCESSING", provider_reference=f"MOCK-{order_reference}"
        )

    def query(self, order_reference: str) -> ProviderResult:
        return ProviderResult(status=PENDING, raw_status="PROCESSING")

    def parse_webhook(self, body: dict) -> WebhookEvent | None:
        if not signed_body_ok(body, MOCK_CHECKSUM_KEY, verify_checksum):
            raise BadSignature("Invalid webhook checksum")
        return event_from_payload(body)

    @staticmethod
    def signed_webhook(event: str, data: dict) -> dict:
        body = {"event": event, "data": data}
        body["checksum"] = compute_checksum(body, MOCK_CHECKSUM_KEY)
        body["checksumMethod"] = "canonical"
        return body
