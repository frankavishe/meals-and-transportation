"""Terminal request signing (research R3): every /terminal request is HMAC-signed."""

import time
import uuid

import pytest
from sqlalchemy import select

from app.db import SessionLocal
from app.models import Device
from app.services.device_auth import derive_secret
from tests.factories import make_canteen, make_school, register_device, signed

MENU = "/terminal/canteen/menu"


@pytest.fixture
def device(client):
    canteen = make_canteen(client, make_school(client))
    return register_device(client, canteen)


def _code(r):
    return r.json().get("code")


def test_valid_signature_is_accepted_and_sets_last_seen(client, device):
    r = signed(client, device, "GET", MENU)
    assert r.status_code == 200, r.text
    assert r.json()["device"]["id"] == device["id"]
    with SessionLocal() as s:
        seen = s.scalar(select(Device.last_seen_at).where(Device.id == uuid.UUID(device["id"])))
    assert seen is not None


@pytest.mark.parametrize("header", ["X-Device-Id", "X-Timestamp", "X-Nonce", "X-Signature"])
def test_each_missing_header_is_refused(client, device, header):
    r = signed(client, device, "GET", MENU, drop=(header,))
    assert r.status_code == 401
    assert _code(r) == "DEVICE_UNAUTHORISED"


def test_garbage_header_values_are_refused(client, device):
    assert _code(signed(client, device, "GET", MENU, headers={"X-Device-Id": "nope"})) == (
        "DEVICE_UNAUTHORISED"
    )
    r = signed(client, device, "GET", MENU, headers={"X-Timestamp": "soon"})
    assert r.status_code == 401 and _code(r) == "DEVICE_UNAUTHORISED"


def test_wrong_signature_is_refused(client, device):
    r = signed(client, device, "GET", MENU, headers={"X-Signature": "0" * 64})
    assert r.status_code == 401 and _code(r) == "DEVICE_UNAUTHORISED"


def test_tampered_body_is_refused(client, device):
    # The server hashes the body it received (empty), not the one that was signed.
    r = signed(client, device, "GET", MENU, sign_body=b'{"card_uid": "0000000000"}')
    assert r.status_code == 401 and _code(r) == "DEVICE_UNAUTHORISED"


def test_tampered_path_is_refused(client, device):
    r = signed(client, device, "GET", MENU, sign_path="/terminal/canteen/other")
    assert r.status_code == 401 and _code(r) == "DEVICE_UNAUTHORISED"


def test_secret_of_another_device_is_refused(client, device):
    canteen = make_canteen(client, make_school(client))
    other = register_device(client, canteen)
    r = signed(client, device, "GET", MENU, secret=other["secret"])
    assert r.status_code == 401 and _code(r) == "DEVICE_UNAUTHORISED"


def test_unknown_device_is_refused(client, device):
    ghost = {"id": str(uuid.uuid4()), "secret": derive_secret(uuid.uuid4())}
    r = signed(client, ghost, "GET", MENU)
    assert r.status_code == 401 and _code(r) == "DEVICE_UNAUTHORISED"


def test_revoked_device_is_refused(client, device):
    with SessionLocal() as s:
        s.get(Device, uuid.UUID(device["id"])).status = "REVOKED"
        s.commit()
    r = signed(client, device, "GET", MENU)
    assert r.status_code == 401 and _code(r) == "DEVICE_UNAUTHORISED"


@pytest.mark.parametrize("offset", [-301, 301])
def test_timestamp_outside_skew_is_refused(client, device, offset):
    r = signed(client, device, "GET", MENU, ts=int(time.time()) + offset)
    assert r.status_code == 401
    assert _code(r) == "DEVICE_CLOCK_SKEW"


def test_timestamp_inside_skew_is_accepted(client, device):
    r = signed(client, device, "GET", MENU, ts=int(time.time()) - 290)
    assert r.status_code == 200, r.text


def test_reused_nonce_is_refused(client, device):
    nonce = str(uuid.uuid4())
    assert signed(client, device, "GET", MENU, nonce=nonce).status_code == 200
    r = signed(client, device, "GET", MENU, nonce=nonce)
    assert r.status_code == 401 and _code(r) == "DEVICE_UNAUTHORISED"


@pytest.mark.parametrize("nonce", ["short-nonce-123", "x" * 65, "has space in it 1234", "under_score_nonce_1"])
def test_bad_nonce_format_is_refused(client, device, nonce):
    r = signed(client, device, "GET", MENU, nonce=nonce)
    assert r.status_code == 401 and _code(r) == "DEVICE_UNAUTHORISED"


def test_derive_secret_is_deterministic_per_device():
    a, b = uuid.uuid4(), uuid.uuid4()
    assert derive_secret(a) == derive_secret(a)
    assert derive_secret(a) != derive_secret(b)
    assert len(derive_secret(a)) == 64
