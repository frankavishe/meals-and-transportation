"""Provider webhook: verified before any change, idempotent (FR-010, FR-011, SC-004)."""

import pytest

from app.config import settings
from app.payments import set_provider
from app.payments.mock import MockProvider
from tests.factories import auth_headers, balances, key, make_guardian, make_student


@pytest.fixture
def topup(client):
    guardian = make_guardian(client)
    student = make_student(client, guardian=guardian)
    headers = auth_headers(client, guardian)
    r = client.post(
        "/me/topups",
        json={
            "student_id": student["id"],
            "pocket": "MEALS",
            "amount": 5000,
            "payer_phone": "0712345678",
        },
        headers={**headers, "Idempotency-Key": key()},
    )
    assert r.status_code == 201, r.text
    return {**r.json(), "headers": headers, "student": student}


def received(order_reference, amount="5000"):
    return MockProvider.signed_webhook(
        "PAYMENT RECEIVED",
        {
            "id": "P1",
            "status": "SUCCESS",
            "orderReference": order_reference,
            "collectedAmount": amount,
            "collectedCurrency": "TZS",
            "message": "Payment received",
        },
    )


def status_of(client, t):
    return client.get(f"/me/topups/{t['id']}", headers=t["headers"]).json()["status"]


def test_bad_checksum_rejected_without_changes(client, topup):
    body = received(topup["order_reference"])
    body["checksum"] = "0" * 64
    r = client.post("/webhooks/clickpesa", json=body)
    assert r.status_code == 401 and r.json()["code"] == "BAD_SIGNATURE"
    unsigned = {k: v for k, v in body.items() if k != "checksum"}
    assert client.post("/webhooks/clickpesa", json=unsigned).status_code == 401
    assert status_of(client, topup) == "PENDING"
    assert balances(client, topup["student"]["id"])["meals"] == 0


def test_tampered_amount_rejected(client, topup):
    body = received(topup["order_reference"])
    body["data"]["collectedAmount"] = "500000"
    assert client.post("/webhooks/clickpesa", json=body).status_code == 401


def test_valid_webhook_credits_once(client, topup):
    body = received(topup["order_reference"])
    for _ in range(3):
        r = client.post("/webhooks/clickpesa", json=body)
        assert r.status_code == 200 and r.json() == {"ok": True, "status": "SUCCEEDED"}
    assert balances(client, topup["student"]["id"])["meals"] == 5000


def test_payment_failed_webhook(client, topup):
    body = MockProvider.signed_webhook(
        "PAYMENT FAILED",
        {"id": "P1", "status": "FAILED", "orderReference": topup["order_reference"],
         "message": "Insufficient balance"},
    )
    r = client.post("/webhooks/clickpesa", json=body)
    assert r.json()["status"] == "FAILED"
    t = client.get(f"/me/topups/{topup['id']}", headers=topup["headers"]).json()
    assert t["failure_reason"] == "Insufficient balance"


def test_unknown_reference_and_other_events_ignored(client):
    r = client.post("/webhooks/clickpesa", json=received("KMNOSUCHORDER"))
    assert r.status_code == 200 and r.json()["status"] == "IGNORED"
    payout = MockProvider.signed_webhook("PAYOUT INITIATED", {"orderReference": "X"})
    assert client.post("/webhooks/clickpesa", json=payout).json()["status"] == "IGNORED"


def test_non_json_body_rejected(client):
    r = client.post(
        "/webhooks/clickpesa", content=b"not json", headers={"Content-Type": "application/json"}
    )
    assert r.status_code == 401


# ---------------------------------------------------------------- dev simulate


def test_simulate_success_and_failure(client, topup):
    url = f"/dev/topups/{topup['id']}/simulate"
    r = client.post(url, json={"outcome": "SUCCESS"})
    assert r.status_code == 200 and r.json()["status"] == "SUCCEEDED"
    assert client.post(url, json={"outcome": "SUCCESS"}).json()["status"] == "SUCCEEDED"
    assert balances(client, topup["student"]["id"])["meals"] == 5000


def test_simulate_failure(client, topup):
    r = client.post(f"/dev/topups/{topup['id']}/simulate", json={"outcome": "FAILED"})
    assert r.json()["status"] == "FAILED"
    assert balances(client, topup["student"]["id"])["meals"] == 0


def test_simulate_only_in_dev(client, topup, monkeypatch):
    monkeypatch.setattr(settings, "app_env", "prod")
    r = client.post(f"/dev/topups/{topup['id']}/simulate", json={"outcome": "SUCCESS"})
    assert r.status_code == 404


def test_simulate_refuses_with_real_provider(client, topup):
    class NotMock(MockProvider):
        name = "CLICKPESA"

    set_provider(NotMock())
    try:
        r = client.post(f"/dev/topups/{topup['id']}/simulate", json={"outcome": "SUCCESS"})
        assert r.status_code == 409 and r.json()["code"] == "PROVIDER_MISMATCH"
    finally:
        set_provider(None)
