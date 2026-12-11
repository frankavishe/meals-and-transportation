"""005 US1: queued canteen taps post exactly once, as of their own time."""

from datetime import datetime, timedelta

import pytest
from sqlalchemy import select

from app.db import SessionLocal
from app.models import Device, Sale
from app.schemas.common import DAR
from tests.factories import (
    balances,
    canteen_setup,
    make_item,
    register_vehicle_device,
    sale_tap,
    sync,
    transit_setup,
)


@pytest.fixture
def setup(client):
    s = canteen_setup(client, meals=5000)
    s["lunch"] = make_item(client, s["canteen"], "Wali", 1500, is_meal=True)
    s["juice"] = make_item(client, s["canteen"], "Juice", 500)
    s["bun"] = make_item(client, s["canteen"], "Bun", 300)
    return s


def test_three_taps_post_in_order(client, setup):
    now = datetime.now(DAR)
    taps = [
        sale_tap(setup["card_uid"], [(setup["juice"], 1)], 1, tapped_at=now - timedelta(minutes=30)),
        sale_tap(setup["card_uid"], [(setup["bun"], 2)], 2, tapped_at=now - timedelta(minutes=20)),
        sale_tap(setup["card_uid"], [(setup["lunch"], 1)], 3, tapped_at=now - timedelta(minutes=10)),
    ]
    r = sync(client, setup["device"], "canteen", taps, queue_length=5)
    assert r.status_code == 200, r.text
    results = r.json()["results"]
    assert [x["outcome"] for x in results] == ["POSTED"] * 3
    assert [x["seq"] for x in results] == [1, 2, 3]
    assert [x["client_id"] for x in results] == [t["client_id"] for t in taps]
    assert balances(client, setup["student"]["id"])["meals"] == 5000 - 500 - 600 - 1500

    with SessionLocal() as db:
        sales = db.scalars(select(Sale).order_by(Sale.device_seq)).all()
        assert [s.device_seq for s in sales] == [1, 2, 3]
        assert all(s.offline and s.synced_at is not None for s in sales)
        assert sales[0].created_at == datetime.fromisoformat(taps[0]["tapped_at"])
        assert sales[0].device_tapped_at is None
        device = db.get(Device, setup["device"]["id"])
        assert device.last_sync_at is not None
        assert device.reported_queue_length == 2


def test_offline_price_is_the_price_shown(client, setup):
    tap = sale_tap(setup["card_uid"], [(setup["juice"], 2, 450)], 1)
    r = client.patch(f"/admin/items/{setup['juice']['id']}", json={"price": 700})
    assert r.status_code == 200, r.text
    r = sync(client, setup["device"], "canteen", [tap])
    assert r.json()["results"][0]["outcome"] == "POSTED"
    assert balances(client, setup["student"]["id"])["meals"] == 5000 - 900
    with SessionLocal() as db:
        sale = db.scalar(select(Sale))
        assert sale.total == 900 and sale.items[0].unit_price == 450


def test_inactive_item_of_own_canteen_still_posts(client, setup):
    tap = sale_tap(setup["card_uid"], [(setup["juice"], 1)], 1)
    client.patch(f"/admin/items/{setup['juice']['id']}", json={"active": False})
    r = sync(client, setup["device"], "canteen", [tap])
    assert r.json()["results"][0]["outcome"] == "POSTED"


def test_empty_sync_is_a_heartbeat(client, setup):
    r = sync(client, setup["device"], "canteen", [], queue_length=0)
    assert r.status_code == 200 and r.json()["results"] == []
    with SessionLocal() as db:
        device = db.get(Device, setup["device"]["id"])
        assert device.last_sync_at is not None and device.reported_queue_length == 0


@pytest.mark.parametrize("case", ["unordered", "too_many", "short_queue", "no_seq"])
def test_bad_envelope_is_422(client, setup, case):
    uid = setup["card_uid"]
    if case == "unordered":
        taps = [sale_tap(uid, [(setup["juice"], 1)], 2), sale_tap(uid, [(setup["juice"], 1)], 1)]
        r = sync(client, setup["device"], "canteen", taps)
    elif case == "too_many":
        taps = [sale_tap(uid, [(setup["juice"], 1)], i) for i in range(1, 102)]
        r = sync(client, setup["device"], "canteen", taps)
    elif case == "short_queue":
        taps = [sale_tap(uid, [(setup["juice"], 1)], 1), sale_tap(uid, [(setup["juice"], 1)], 2)]
        r = sync(client, setup["device"], "canteen", taps, queue_length=1)
    else:
        tap = sale_tap(uid, [(setup["juice"], 1)], 1)
        del tap["seq"]
        r = sync(client, setup["device"], "canteen", [tap])
    assert r.status_code == 422, r.text
    assert balances(client, setup["student"]["id"])["meals"] == 5000


def test_bad_tap_contents_are_rejected_alone(client, setup):
    good = sale_tap(setup["card_uid"], [(setup["juice"], 1)], 1)
    bad_uid = sale_tap("not-a-uid", [(setup["juice"], 1)], 2)
    bad_qty = sale_tap(setup["card_uid"], [(setup["juice"], 99)], 3)
    after = sale_tap(setup["card_uid"], [(setup["bun"], 1)], 4)
    r = sync(client, setup["device"], "canteen", [good, bad_uid, bad_qty, after])
    assert r.status_code == 200, r.text
    results = r.json()["results"]
    assert [x["outcome"] for x in results] == ["POSTED", "REJECTED", "REJECTED", "POSTED"]
    assert results[1]["code"] == "VALIDATION" and results[2]["code"] == "VALIDATION"
    assert balances(client, setup["student"]["id"])["meals"] == 5000 - 500 - 300


def test_daladala_device_cannot_use_canteen_sync(client, setup):
    t = transit_setup(client)
    other = register_vehicle_device(client, t["vehicle"], label="Other")
    r = sync(client, other, "canteen", [])
    assert r.status_code == 401


def test_admin_sales_list_marks_offline(client, setup):
    sync(client, setup["device"], "canteen", [sale_tap(setup["card_uid"], [(setup["juice"], 1)], 9)])
    item = client.get("/admin/sales").json()["items"][0]
    assert item["offline"] is True and item["device_seq"] == 9 and item["synced_at"]
