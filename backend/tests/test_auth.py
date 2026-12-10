"""Guardian phone-OTP sign-in (spec US1, FR-001..FR-005)."""

from datetime import UTC, datetime, timedelta

import jwt
from sqlalchemy import update

from app.config import settings
from app.db import SessionLocal
from app.models import GuardianOtp
from tests.factories import make_guardian


def _request(client, phone):
    return client.post("/auth/otp/request", json={"phone": phone})


def _verify(client, phone, code):
    return client.post("/auth/otp/verify", json={"phone": phone, "code": code})


def _wrong(code: str) -> str:
    return f"{(int(code) + 1) % 1_000_000:06d}"


def test_request_for_known_phone_returns_dev_code(client):
    make_guardian(client, phone="0712345678")
    r = _request(client, "0712345678")
    assert r.status_code == 202
    code = r.json()["dev_code"]
    assert r.json()["sent"] is True and len(code) == 6 and code.isdigit()


def test_unknown_phone_looks_the_same_but_cannot_sign_in(client):
    r = _request(client, "0799999999")
    assert r.status_code == 202
    assert r.json() == {"sent": True, "dev_code": None}
    assert _verify(client, "0799999999", "123456").status_code == 401


def test_rate_limited_after_three_requests(client):
    make_guardian(client, phone="0712345678")
    for _ in range(settings.otp_max_requests):
        assert _request(client, "0712345678").status_code == 202
    r = _request(client, "0712345678")
    assert r.status_code == 429 and r.json()["code"] == "OTP_RATE_LIMITED"


def test_verify_issues_token_and_code_is_single_use(client):
    guardian = make_guardian(client, phone="0712345678")
    code = _request(client, "0712345678").json()["dev_code"]
    r = _verify(client, "0712 345 678", code)  # any accepted phone format
    assert r.status_code == 200, r.text
    body = r.json()
    assert body["guardian"]["id"] == guardian["id"]
    me = client.get("/me", headers={"Authorization": f"Bearer {body['token']}"})
    assert me.status_code == 200 and me.json()["id"] == guardian["id"]
    again = _verify(client, "0712345678", code)
    assert again.status_code == 401 and again.json()["code"] == "OTP_INVALID"


def test_wrong_code_locks_after_max_attempts(client):
    make_guardian(client, phone="0712345678")
    code = _request(client, "0712345678").json()["dev_code"]
    for _ in range(settings.otp_max_attempts):
        assert _verify(client, "0712345678", _wrong(code)).status_code == 401
    assert _verify(client, "0712345678", code).status_code == 401


def test_expired_code_rejected(client):
    make_guardian(client, phone="0712345678")
    code = _request(client, "0712345678").json()["dev_code"]
    with SessionLocal() as s:
        s.execute(update(GuardianOtp).values(expires_at=datetime.now(UTC) - timedelta(seconds=1)))
        s.commit()
    assert _verify(client, "0712345678", code).status_code == 401


def test_newest_code_is_the_one_that_works(client):
    make_guardian(client, phone="0712345678")
    first = _request(client, "0712345678").json()["dev_code"]
    second = _request(client, "0712345678").json()["dev_code"]
    if first != second:
        assert _verify(client, "0712345678", first).status_code == 401
    assert _verify(client, "0712345678", second).status_code == 200


def test_malformed_code_is_validation_error(client):
    assert _verify(client, "0712345678", "12ab").status_code == 422


def test_me_requires_valid_token(client):
    guardian = make_guardian(client)
    assert client.get("/me").status_code == 401
    assert client.get("/me", headers={"Authorization": "Bearer nope"}).status_code == 401
    expired = jwt.encode(
        {"sub": guardian["id"], "typ": "guardian", "exp": datetime.now(UTC) - timedelta(1)},
        settings.auth_secret,
        algorithm="HS256",
    )
    r = client.get("/me", headers={"Authorization": f"Bearer {expired}"})
    assert r.status_code == 401 and r.json()["code"] == "UNAUTHENTICATED"
    forged = jwt.encode({"sub": guardian["id"], "typ": "guardian"}, "x" * 40, algorithm="HS256")
    assert client.get("/me", headers={"Authorization": f"Bearer {forged}"}).status_code == 401
