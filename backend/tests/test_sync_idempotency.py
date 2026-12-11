"""005 US1: each tap is charged exactly once across repeated, concurrent and mixed syncs."""

import threading

import pytest
from fastapi.testclient import TestClient
from sqlalchemy import func, select

from app.db import SessionLocal
from app.ledger import service as ledger
from app.main import app
from app.models import JournalEntry, Sale
from tests.factories import (
    balances,
    canteen_setup,
    make_item,
    sale_tap,
    sell,
    sync,
)


@pytest.fixture
def setup(client):
    s = canteen_setup(client, meals=5000)
    s["juice"] = make_item(client, s["canteen"], "Juice", 500)
    s["bun"] = make_item(client, s["canteen"], "Bun", 300)
    return s


def _entries() -> int:
    with SessionLocal() as db:
        return db.scalar(select(func.count()).select_from(JournalEntry))


def test_same_batch_twice_is_duplicate(client, setup):
    taps = [
        sale_tap(setup["card_uid"], [(setup["juice"], 1)], 1),
        sale_tap(setup["card_uid"], [(setup["bun"], 1)], 2),
    ]
    first = sync(client, setup["device"], "canteen", taps).json()["results"]
    entries = _entries()
    second = sync(client, setup["device"], "canteen", taps).json()["results"]
    assert [x["outcome"] for x in second] == ["DUPLICATE", "DUPLICATE"]
    assert [x["id"] for x in second] == [x["id"] for x in first]
    assert _entries() == entries
    assert balances(client, setup["student"]["id"])["meals"] == 5000 - 800


def test_concurrent_syncs_charge_once(client, setup):
    taps = [sale_tap(setup["card_uid"], [(setup["juice"], 1)], i) for i in range(1, 6)]
    outcomes: list = []

    def run():
        with TestClient(app) as c:
            r = sync(c, setup["device"], "canteen", taps)
            outcomes.append(r.status_code)

    threads = [threading.Thread(target=run) for _ in range(3)]
    for t in threads:
        t.start()
    for t in threads:
        t.join()
    assert outcomes == [200, 200, 200]
    with SessionLocal() as db:
        assert db.scalar(select(func.count()).select_from(Sale)) == 5
    assert balances(client, setup["student"]["id"])["meals"] == 5000 - 2500


def test_online_sale_then_sync_is_duplicate(client, setup):
    tap = sale_tap(setup["card_uid"], [(setup["juice"], 1)], 1)
    r = sell(client, setup["device"], setup["card_uid"], [(setup["juice"], 1)], k=tap["client_id"])
    assert r.status_code == 201, r.text
    result = sync(client, setup["device"], "canteen", [tap]).json()["results"][0]
    assert result["outcome"] == "DUPLICATE" and result["id"] == r.json()["id"]
    assert balances(client, setup["student"]["id"])["meals"] == 4500


def test_reused_reference_with_other_contents_is_rejected(client, setup):
    tap = sale_tap(setup["card_uid"], [(setup["juice"], 1)], 1)
    sync(client, setup["device"], "canteen", [tap])
    other = sale_tap(setup["card_uid"], [(setup["bun"], 1)], 2, client_id=tap["client_id"])
    result = sync(client, setup["device"], "canteen", [other]).json()["results"][0]
    assert result["outcome"] == "REJECTED" and result["code"] == "IDEMPOTENCY_CONFLICT"
    assert balances(client, setup["student"]["id"])["meals"] == 4500


def test_revoked_device_sync_is_refused(client, setup):
    client.post(f"/admin/devices/{setup['device']['id']}/revoke")
    tap = sale_tap(setup["card_uid"], [(setup["juice"], 1)], 1)
    r = sync(client, setup["device"], "canteen", [tap])
    assert r.status_code == 401
    assert balances(client, setup["student"]["id"])["meals"] == 5000


def test_trial_balance_stays_zero(client, setup, db):
    taps = [sale_tap(setup["card_uid"], [(setup["juice"], 4)], i) for i in range(1, 5)]
    sync(client, setup["device"], "canteen", taps)
    sync(client, setup["device"], "canteen", taps)
    assert balances(client, setup["student"]["id"])["meals"] == 5000 - 8000
    assert ledger.trial_balance(db)["accounts_total"] == 0
