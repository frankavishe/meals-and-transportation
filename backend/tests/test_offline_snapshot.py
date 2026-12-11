"""005 US2: the offline data a terminal downloads (research R1)."""

import uuid
from datetime import datetime, timedelta

import pytest
from sqlalchemy import event, update

from app.db import SessionLocal, engine
from app.models import Card, Device, Student
from app.schemas.common import DAR
from tests.factories import (
    auth_headers,
    canteen_setup,
    dev_credit,
    issue_card,
    make_item,
    make_student,
    ride,
    ride_tap,
    sale_tap,
    sell,
    signed,
    sync,
    transit_setup,
)


def _snapshot(client, device, kind):
    r = signed(client, device, "GET", f"/terminal/{kind}/offline-data")
    assert r.status_code == 200, r.text
    return r.json()


def _card(snapshot, uid):
    return next(c for c in snapshot["cards"] if c["uid"] == uid)


@pytest.fixture
def canteen(client):
    s = canteen_setup(client, meals=5000)
    s["lunch"] = make_item(client, s["canteen"], "Wali", 1500, is_meal=True)
    s["peanut"] = make_item(client, s["canteen"], "Peanut bar", 300, allergens=["PEANUT"])
    s["milk"] = make_item(client, s["canteen"], "Chai", 400, allergens=["MILK", "WHEAT"])
    return s


def test_canteen_snapshot_cards(client, canteen):
    headers = auth_headers(client, canteen["guardian"])
    student_id = canteen["student"]["id"]
    assert client.put(f"/me/students/{student_id}/allergens", json={"allergens": ["PEANUT"]},
                      headers=headers).status_code == 200
    assert client.put(f"/me/students/{student_id}/meal-limit", json={"daily_meal_limit": 4000},
                      headers=headers).status_code == 200
    assert sell(client, canteen["device"], canteen["card_uid"], [(canteen["lunch"], 1)]).status_code == 201

    # A blocked card of the same school, and a card of another school.
    other = make_student(client, school=canteen["school"])
    blocked_uid = issue_card(client, other)
    with SessionLocal() as db:
        db.execute(update(Card).where(Card.nfc_uid == blocked_uid).values(status="BLOCKED"))
        db.commit()
    stranger_uid = issue_card(client, make_student(client))

    snap = _snapshot(client, canteen["device"], "canteen")
    assert snap["offline_window_hours"] == 24
    assert snap["menu"]["canteen"]["id"] == canteen["canteen"]["id"]
    uids = {c["uid"] for c in snap["cards"]}
    assert stranger_uid not in uids

    me = _card(snap, canteen["card_uid"])
    assert me["status"] == "ACTIVE"
    assert me["first_name"] == "Asha" and me["class_name"] == "Std 5"
    assert me["balance"] == 3500 and me["offline_limit"] == 2000
    assert me["daily_limit"] == 4000 and me["spent_today"] == 1500
    assert me["sessions_used"] == ["ALLDAY"]
    assert me["disallowed_item_ids"] == [canteen["peanut"]["id"]]
    assert "allerg" not in str(me).lower()

    assert _card(snap, blocked_uid) == {"uid": blocked_uid, "status": "BLOCKED"}

    with SessionLocal() as db:
        assert db.get(Device, uuid.UUID(canteen["device"]["id"])).last_refresh_at is not None


def test_card_override_beats_default(client, canteen):
    with SessionLocal() as db:
        db.execute(update(Card).where(Card.nfc_uid == canteen["card_uid"]).values(offline_limit_meals=0))
        db.commit()
    assert _card(_snapshot(client, canteen["device"], "canteen"), canteen["card_uid"])["offline_limit"] == 0


def test_last_seq_counts_sales_and_rejections(client, canteen):
    taps = [
        sale_tap(canteen["card_uid"], [(canteen["peanut"], 1)], 4),
        sale_tap("04FFFFFFFFFF", [(canteen["peanut"], 1)], 7),
    ]
    sync(client, canteen["device"], "canteen", taps)
    assert _snapshot(client, canteen["device"], "canteen")["last_seq"] == 7


def test_daladala_snapshot_cards(client):
    t = transit_setup(client, transit=10_000, pass_price=5000)
    headers = {**auth_headers(client, t["guardian"]), "Idempotency-Key": str(uuid.uuid4())}
    bought = client.post(f"/me/students/{t['student']['id']}/passes",
                         json={"route_id": t["route"]["id"]}, headers=headers)
    assert bought.status_code == 201, bought.text
    with SessionLocal() as db:
        db.execute(update(Student).where(Student.id == uuid.UUID(t["student"]["id"]))
                   .values(transit_daily_ride_cap=4))
        db.commit()
    # One online ride (a pass ride) on this vehicle, and an offline paid ride synced.
    assert ride(client, t["device"], t["card_uid"]).status_code == 201
    stranger = make_student(client)
    dev_credit(client, stranger["id"], 700, pocket="TRANSIT")
    stranger_uid = issue_card(client, stranger)

    snap = _snapshot(client, t["device"], "daladala")
    assert snap["route"]["route"]["id"] == t["route"]["id"]
    me = _card(snap, t["card_uid"])
    assert me["balance"] == 5000 and me["offline_limit"] == 1000
    assert me["ride_cap"] == 4 and me["spend_cap"] is None
    assert me["rides_today"] == 1 and me["spent_today"] == 0
    assert me["last_ride_at"] is not None
    assert me["pass"]["id"] == bought.json()["id"]
    assert "class_name" not in me
    other = _card(snap, stranger_uid)
    assert other["balance"] == 700 and other["pass"] is None and other["rides_today"] == 0


def test_daladala_last_seq_and_refresh(client):
    t = transit_setup(client)
    sync(client, t["device"], "daladala", [ride_tap(t["card_uid"], t["route"], 3)])
    assert _snapshot(client, t["device"], "daladala")["last_seq"] == 3


def _count_queries(fn) -> int:
    count = {"n": 0}

    def before(*_args, **_kwargs):
        count["n"] += 1

    event.listen(engine, "before_cursor_execute", before)
    try:
        fn()
    finally:
        event.remove(engine, "before_cursor_execute", before)
    return count["n"]


def test_query_count_does_not_grow_with_cards(client, canteen):
    small = _count_queries(lambda: _snapshot(client, canteen["device"], "canteen"))
    for _ in range(20):
        s = make_student(client, school=canteen["school"])
        dev_credit(client, s["id"], 100)
        issue_card(client, s)
    big = _count_queries(lambda: _snapshot(client, canteen["device"], "canteen"))
    assert big == small


def test_daladala_snapshot_rides_today_is_today_only(client):
    t = transit_setup(client)
    yesterday = datetime.now(DAR) - timedelta(days=1)
    tap = ride_tap(t["card_uid"], t["route"], 1, tapped_at=yesterday,
                   snapshot_at=yesterday - timedelta(minutes=5))
    sync(client, t["device"], "daladala", [tap])
    me = _card(_snapshot(client, t["device"], "daladala"), t["card_uid"])
    assert me["rides_today"] == 0 and me["spent_today"] == 0 and me["last_ride_at"] is None
