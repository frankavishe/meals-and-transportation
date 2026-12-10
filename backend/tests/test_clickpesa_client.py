"""ClickPesa HTTP client against a fake server (httpx.MockTransport); no network."""

import json

import httpx
import pytest

from app.payments.base import FAILED, PENDING, SUCCEEDED, BadSignature, ProviderError
from app.payments.checksum import compute_checksum, verify_checksum
from app.payments.clickpesa import ClickPesaProvider

CK = "checksum-key"


class FakeClickPesa:
    def __init__(self):
        self.calls: list[httpx.Request] = []
        self.tokens_issued = 0
        self.reject_next_auth = False
        self.initiate_status = "PROCESSING"
        self.query_response: tuple[int, object] = (
            200,
            [{"id": "P1", "status": "SETTLED", "orderReference": "KM1", "collectedAmount": 5000}],
        )

    def handler(self, request: httpx.Request) -> httpx.Response:
        self.calls.append(request)
        path = request.url.path
        if path == "/third-parties/generate-token":
            assert request.headers["client-id"] == "cid"
            assert request.headers["api-key"] == "key"
            self.tokens_issued += 1
            return httpx.Response(
                200, json={"success": True, "token": f"Bearer tok{self.tokens_issued}"}
            )
        if self.reject_next_auth:
            self.reject_next_auth = False
            return httpx.Response(401, json={"message": "Unauthorized"})
        assert request.headers["authorization"].startswith("Bearer tok")
        if path == "/third-parties/payments/initiate-ussd-push-request":
            body = json.loads(request.content)
            return httpx.Response(
                200,
                json={
                    "id": "P1",
                    "status": self.initiate_status,
                    "orderReference": body["orderReference"],
                    "collectedAmount": body["amount"],
                    "collectedCurrency": "TZS",
                },
            )
        if path.startswith("/third-parties/payments/"):
            status, payload = self.query_response
            return httpx.Response(status, json=payload)
        return httpx.Response(404, json={"message": "no route"})


@pytest.fixture
def fake():
    return FakeClickPesa()


@pytest.fixture
def provider(fake):
    return ClickPesaProvider(
        client_id="cid",
        api_key="key",
        checksum_key=CK,
        base_url="https://api.example.test",
        transport=httpx.MockTransport(fake.handler),
    )


def test_initiate_sends_clickpesa_body_with_checksum(provider, fake):
    result = provider.initiate("KM1", 5000, "+255712345678")
    assert result.status == PENDING and result.raw_status == "PROCESSING"
    assert result.provider_reference == "P1"
    sent = json.loads(fake.calls[-1].content)
    assert sent["amount"] == "5000" and sent["currency"] == "TZS"
    assert sent["orderReference"] == "KM1" and sent["phoneNumber"] == "255712345678"
    assert verify_checksum(sent, CK)


def test_initiate_failed_maps_to_failed(provider, fake):
    fake.initiate_status = "FAILED"
    assert provider.initiate("KM1", 5000, "+255712345678").status == FAILED


def test_token_is_cached(provider, fake):
    provider.initiate("KM1", 5000, "+255712345678")
    provider.query("KM1")
    assert fake.tokens_issued == 1


def test_unauthorised_refreshes_token_once(provider, fake):
    provider.initiate("KM1", 5000, "+255712345678")
    fake.reject_next_auth = True
    assert provider.query("KM1").status == SUCCEEDED
    assert fake.tokens_issued == 2


def test_query_reads_first_payment(provider):
    result = provider.query("KM1")
    assert result.status == SUCCEEDED and result.raw_status == "SETTLED"
    assert result.amount == 5000


def test_query_not_found_raises(provider, fake):
    fake.query_response = (404, {"message": "Invalid or missing payment: KM1"})
    with pytest.raises(ProviderError, match="Invalid or missing payment"):
        provider.query("KM1")


def test_network_error_raises_provider_error():
    def boom(request):
        raise httpx.ConnectError("down", request=request)

    p = ClickPesaProvider("cid", "key", CK, "https://x.test", transport=httpx.MockTransport(boom))
    with pytest.raises(ProviderError):
        p.initiate("KM1", 5000, "+255712345678")


def _received(amount="5000"):
    return {
        "event": "PAYMENT RECEIVED",
        "data": {
            "id": "P1",
            "status": "SUCCESS",
            "orderReference": "KM1",
            "collectedAmount": amount,
            "collectedCurrency": "TZS",
            "message": "ok",
        },
    }


def test_webhook_with_valid_checksum_parses(provider):
    body = _received()
    body["checksum"] = compute_checksum(body, CK)
    event = provider.parse_webhook(body)
    assert event.order_reference == "KM1"
    assert event.result.status == SUCCEEDED and event.result.amount == 5000


def test_webhook_checksum_inside_data_is_accepted(provider):
    body = _received()
    body["data"]["checksum"] = compute_checksum(body["data"], CK)
    assert provider.parse_webhook(body).result.status == SUCCEEDED


def test_webhook_bad_or_missing_checksum_rejected(provider):
    body = _received()
    with pytest.raises(BadSignature):
        provider.parse_webhook(body)
    body["checksum"] = compute_checksum(body, CK)
    body["data"]["collectedAmount"] = "9000"
    with pytest.raises(BadSignature):
        provider.parse_webhook(body)


def test_webhook_rejected_when_no_checksum_key_configured():
    p = ClickPesaProvider("cid", "key", "", "https://x.test")
    body = _received()
    body["checksum"] = compute_checksum(body, "")
    with pytest.raises(BadSignature):
        p.parse_webhook(body)


def test_payment_failed_event(provider):
    body = {
        "event": "PAYMENT FAILED",
        "data": {"id": "P2", "status": "FAILED", "orderReference": "KM2",
                 "message": "Insufficient balance"},
    }
    body["checksum"] = compute_checksum(body, CK)
    event = provider.parse_webhook(body)
    assert event.result.status == FAILED and event.result.message == "Insufficient balance"


def test_non_payment_event_returns_none(provider):
    body = {"event": "PAYOUT INITIATED", "data": {"orderReference": "X"}}
    body["checksum"] = compute_checksum(body, CK)
    assert provider.parse_webhook(body) is None
