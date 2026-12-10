"""ClickPesa collection API: USSD push, status query, webhook verification (research R1/R2)."""

import threading
import time

import httpx

from app.payments.base import (
    BadSignature,
    ProviderError,
    ProviderResult,
    WebhookEvent,
    event_from_payload,
    map_status,
    parse_amount,
    signed_body_ok,
)
from app.payments.checksum import compute_checksum, verify_checksum

TOKEN_TTL_SECONDS = 55 * 60  # tokens live 1 h; minting is rate-limited, so reuse them


class ClickPesaProvider:
    name = "CLICKPESA"

    def __init__(
        self,
        client_id: str,
        api_key: str,
        checksum_key: str,
        base_url: str,
        transport: httpx.BaseTransport | None = None,
        timeout: float = 20.0,
    ):
        self._client_id = client_id
        self._api_key = api_key
        self._checksum_key = checksum_key
        self._http = httpx.Client(
            base_url=base_url.rstrip("/") + "/third-parties", transport=transport, timeout=timeout
        )
        self._token: str | None = None
        self._token_expires = 0.0
        self._lock = threading.Lock()

    # ------------------------------------------------------------ auth

    def _get_token(self, force: bool = False) -> str:
        with self._lock:
            if force or self._token is None or time.monotonic() >= self._token_expires:
                response = self._send(
                    "POST",
                    "/generate-token",
                    headers={"client-id": self._client_id, "api-key": self._api_key},
                )
                token = response.json().get("token")
                if not token:
                    raise ProviderError("ClickPesa returned no token")
                self._token = token
                self._token_expires = time.monotonic() + TOKEN_TTL_SECONDS
            return self._token

    def _send(self, method: str, path: str, **kwargs) -> httpx.Response:
        try:
            response = self._http.request(method, path, **kwargs)
        except httpx.HTTPError as exc:
            raise ProviderError(f"ClickPesa unreachable: {exc}") from exc
        if response.status_code == 401 and path != "/generate-token":
            return response  # caller refreshes the token once
        if response.status_code >= 400:
            raise ProviderError(_error_message(response))
        return response

    def _authorised(self, method: str, path: str, **kwargs) -> httpx.Response:
        response = self._send(method, path, headers={"Authorization": self._get_token()}, **kwargs)
        if response.status_code == 401:
            token = self._get_token(force=True)
            response = self._send(method, path, headers={"Authorization": token}, **kwargs)
            if response.status_code == 401:
                raise ProviderError(_error_message(response))
        return response

    # ------------------------------------------------------------ operations

    def initiate(self, order_reference: str, amount: int, phone: str) -> ProviderResult:
        body = {
            "amount": str(amount),
            "currency": "TZS",
            "orderReference": order_reference,
            "phoneNumber": phone.removeprefix("+"),
        }
        if self._checksum_key:
            body["checksum"] = compute_checksum(body, self._checksum_key)
        data = self._authorised("POST", "/payments/initiate-ussd-push-request", json=body).json()
        return _result(data)

    def query(self, order_reference: str) -> ProviderResult:
        data = self._authorised("GET", f"/payments/{order_reference}").json()
        if isinstance(data, list):
            if not data:
                raise ProviderError(f"No payment found for {order_reference}")
            data = data[0]
        return _result(data)

    def parse_webhook(self, body: dict) -> WebhookEvent | None:
        # Principle V: without a checksum key nothing can be verified, so nothing is accepted.
        if not self._checksum_key or not signed_body_ok(body, self._checksum_key, verify_checksum):
            raise BadSignature("Invalid webhook checksum")
        return event_from_payload(body)


def _result(data: dict) -> ProviderResult:
    raw = data.get("status")
    return ProviderResult(
        status=map_status(raw),
        raw_status=str(raw)[:20] if raw else None,
        provider_reference=str(data["id"])[:100] if data.get("id") else None,
        amount=parse_amount(data.get("collectedAmount")),
        message=str(data["message"])[:300] if data.get("message") else None,
    )


def _error_message(response: httpx.Response) -> str:
    try:
        message = response.json().get("message")
    except ValueError:
        message = None
    return f"ClickPesa {response.status_code}: {message or response.text[:200]}"
