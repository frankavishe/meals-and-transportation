"""ClickPesa checksum: HMAC-SHA256 over recursively key-sorted compact JSON (research R2)."""

import hashlib
import hmac

from app.payments.checksum import canonical_json, compute_checksum, verify_checksum

KEY = "secret-key"


def test_canonical_json_sorts_keys_recursively_and_is_compact():
    payload = {"b": 1, "a": {"y": [{"q": 1, "p": 2}], "x": "s"}}
    assert canonical_json(payload) == '{"a":{"x":"s","y":[{"p":2,"q":1}]},"b":1}'


def test_canonical_json_keeps_non_ascii_unescaped():
    assert canonical_json({"name": "Shule ya Msingi – Mbezi"}) == (
        '{"name":"Shule ya Msingi – Mbezi"}'
    )


def test_checksum_matches_hand_computed_vector():
    payload = {"orderReference": "KM1", "amount": "1000", "currency": "TZS"}
    message = '{"amount":"1000","currency":"TZS","orderReference":"KM1"}'
    expected = hmac.new(KEY.encode(), message.encode(), hashlib.sha256).hexdigest()
    assert compute_checksum(payload, KEY) == expected
    assert len(expected) == 64 and expected == expected.lower()


def test_checksum_ignores_key_order():
    a = {"x": 1, "y": {"b": 2, "a": 1}}
    b = {"y": {"a": 1, "b": 2}, "x": 1}
    assert compute_checksum(a, KEY) == compute_checksum(b, KEY)


def test_checksum_fields_are_excluded():
    payload = {"amount": "1000"}
    signed = {**payload, "checksum": compute_checksum(payload, KEY), "checksumMethod": "x"}
    assert verify_checksum(signed, KEY)


def test_tampering_fails_verification():
    payload = {"event": "PAYMENT RECEIVED", "data": {"collectedAmount": "1000"}}
    signed = {**payload, "checksum": compute_checksum(payload, KEY)}
    signed["data"] = {"collectedAmount": "9000"}
    assert not verify_checksum(signed, KEY)


def test_missing_or_wrong_key_fails():
    payload = {"amount": "1000"}
    assert not verify_checksum(payload, KEY)  # no checksum at all
    signed = {**payload, "checksum": compute_checksum(payload, KEY)}
    assert not verify_checksum(signed, "other-key")
    assert not verify_checksum(signed, "")  # empty key never verifies
