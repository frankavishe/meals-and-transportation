"""005 US5: administrators set the default offline limits and per-card overrides."""

import uuid

import pytest

from tests.factories import canteen_setup, signed


def _card_id(client, uid):
    r = client.get(f"/cards/{uid}")
    assert r.status_code == 200, r.text
    return r.json()["id"]


def _snapshot_limit(client, s):
    snap = signed(client, s["device"], "GET", "/terminal/canteen/offline-data").json()
    return next(c for c in snap["cards"] if c["uid"] == s["card_uid"])["offline_limit"]


def test_defaults_get_and_put(client):
    assert client.get("/admin/offline-limits").json() == {"meals": 2000, "transit": 1000}
    r = client.put("/admin/offline-limits", json={"meals": 3000, "transit": 0})
    assert r.status_code == 200 and r.json() == {"meals": 3000, "transit": 0}
    assert client.get("/admin/offline-limits").json() == {"meals": 3000, "transit": 0}


@pytest.mark.parametrize(
    "body",
    [{"meals": -1, "transit": 0}, {"meals": 10_000_001, "transit": 0}, {"meals": 100}, {"meals": 1.5, "transit": 0}],
)
def test_defaults_validation(client, body):
    assert client.put("/admin/offline-limits", json=body).status_code == 422


def test_card_override_and_clear(client):
    s = canteen_setup(client)
    card_id = _card_id(client, s["card_uid"])
    assert _snapshot_limit(client, s) == 2000

    r = client.put(f"/admin/cards/{card_id}/offline-limits", json={"meals": 0, "transit": 500})
    assert r.status_code == 200, r.text
    body = r.json()
    assert body["offline_limit_meals"] == 0 and body["effective_offline_limit_meals"] == 0
    assert body["offline_limit_transit"] == 500
    assert _snapshot_limit(client, s) == 0

    client.put("/admin/offline-limits", json={"meals": 2500, "transit": 1000})
    r = client.put(f"/admin/cards/{card_id}/offline-limits", json={"meals": None, "transit": None})
    assert r.json()["offline_limit_meals"] is None
    assert r.json()["effective_offline_limit_meals"] == 2500
    assert _snapshot_limit(client, s) == 2500


def test_unknown_card_is_404(client):
    r = client.put(f"/admin/cards/{uuid.uuid4()}/offline-limits", json={"meals": 0, "transit": 0})
    assert r.status_code == 404
