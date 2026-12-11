"""005 US3: synced taps that break a rule are posted and flagged; only unrecordable taps are
rejected (research R6)."""

import uuid
from datetime import datetime, time, timedelta

import pytest
from sqlalchemy import func, select, update

from app.db import SessionLocal
from app.models import Card, OfflineException, Sale, Student, SyncRejection, TransitPass
from app.schemas.common import DAR
from tests.factories import (
    auth_headers,
    balances,
    canteen_setup,
    issue_card,
    make_canteen,
    make_item,
    make_operator,
    make_route,
    make_session,
    make_student,
    register_device,
    ride_tap,
    sale_tap,
    sync,
    transit_setup,
)


def _one(client, device, kind, tap):
    r = sync(client, device, kind, [tap])
    assert r.status_code == 200, r.text
    return r.json()["results"][0]


def _flagged(result, *codes):
    assert result["outcome"] == "POSTED_WITH_EXCEPTION", result
    assert set(codes) <= set(result["exceptions"]), result


@pytest.fixture
def canteen(client):
    s = canteen_setup(client, meals=5000)
    s["lunch"] = make_item(client, s["canteen"], "Wali", 1500, is_meal=True)
    s["juice"] = make_item(client, s["canteen"], "Juice", 500)
    s["peanut"] = make_item(client, s["canteen"], "Peanut bar", 300, allergens=["PEANUT"])
    return s


def _set_card(uid, **values):
    with SessionLocal() as db:
        db.execute(update(Card).where(Card.nfc_uid == uid).values(**values))
        db.commit()


def _set_student(student_id, **values):
    with SessionLocal() as db:
        db.execute(update(Student).where(Student.id == uuid.UUID(student_id)).values(**values))
        db.commit()


# ---------------------------------------------------------------- canteen exceptions


@pytest.mark.parametrize("status", ["BLOCKED", "REPLACED"])
def test_blocked_or_replaced_card_posts_and_flags(client, canteen, status):
    _set_card(canteen["card_uid"], status=status)
    result = _one(client, canteen["device"], "canteen",
                  sale_tap(canteen["card_uid"], [(canteen["juice"], 1)], 1))
    _flagged(result, "CARD_BLOCKED")
    assert balances(client, canteen["student"]["id"])["meals"] == 4500


def test_wrong_school(client, canteen):
    stranger = make_student(client)
    uid = issue_card(client, stranger)
    result = _one(client, canteen["device"], "canteen", sale_tap(uid, [(canteen["juice"], 1)], 1))
    _flagged(result, "WRONG_SCHOOL")


def test_item_not_allowed(client, canteen):
    headers = auth_headers(client, canteen["guardian"])
    client.put(f"/me/students/{canteen['student']['id']}/allergens",
               json={"allergens": ["PEANUT"]}, headers=headers)
    result = _one(client, canteen["device"], "canteen",
                  sale_tap(canteen["card_uid"], [(canteen["peanut"], 1)], 1))
    _flagged(result, "ITEM_NOT_ALLOWED")


def test_meal_outside_session_and_second_meal(client):
    s = canteen_setup(client, meals=10_000)
    # A canteen with only a lunch session; tap at 08:00 is outside it.
    other = make_canteen(client, s["school"])
    make_session(client, other, "LUNCH", "11:00", "14:00")
    lunch = make_item(client, other, "Wali", 1500, is_meal=True)
    device = register_device(client, other)
    today = datetime.now(DAR).date()
    morning = datetime.combine(today, time(8), tzinfo=DAR)
    if morning > datetime.now(DAR):
        morning -= timedelta(days=1)
    result = _one(client, device, "canteen",
                  sale_tap(s["card_uid"], [(lunch, 1)], 1, tapped_at=morning))
    _flagged(result, "NO_MEAL_SESSION")

    noon = morning.replace(hour=12)
    first = _one(client, device, "canteen", sale_tap(s["card_uid"], [(lunch, 1)], 2, tapped_at=noon))
    assert first["outcome"] == "POSTED", first
    second = _one(client, device, "canteen",
                  sale_tap(s["card_uid"], [(lunch, 1)], 3, tapped_at=noon + timedelta(minutes=5)))
    _flagged(second, "MEAL_ALREADY_TAKEN")


def test_daily_limit(client, canteen):
    _set_student(canteen["student"]["id"], guardian_daily_meal_limit=600)
    _one(client, canteen["device"], "canteen", sale_tap(canteen["card_uid"], [(canteen["juice"], 1)], 1))
    result = _one(client, canteen["device"], "canteen",
                  sale_tap(canteen["card_uid"], [(canteen["juice"], 1)], 2))
    _flagged(result, "DAILY_LIMIT_EXCEEDED")


def test_two_terminals_overspend_offline_limit(client, canteen):
    _set_card(canteen["card_uid"], offline_limit_meals=0)
    other = register_device(client, canteen["canteen"], label="Counter 2")
    dear = make_item(client, canteen["canteen"], "Big plate", 3000)
    a = _one(client, canteen["device"], "canteen", sale_tap(canteen["card_uid"], [(dear, 1)], 1))
    b = _one(client, other, "canteen", sale_tap(canteen["card_uid"], [(dear, 1)], 1))
    assert a["outcome"] == "POSTED"
    _flagged(b, "OFFLINE_LIMIT_EXCEEDED")
    assert balances(client, canteen["student"]["id"])["meals"] == -1000


@pytest.mark.parametrize("case", ["future", "before_snapshot", "after_window"])
def test_clock_suspicious(client, canteen, case):
    now = datetime.now(DAR)
    if case == "future":
        tap = sale_tap(canteen["card_uid"], [(canteen["juice"], 1)], 1,
                       tapped_at=now + timedelta(minutes=30), snapshot_at=now - timedelta(minutes=5))
    elif case == "before_snapshot":
        tap = sale_tap(canteen["card_uid"], [(canteen["juice"], 1)], 1,
                       tapped_at=now - timedelta(hours=2), snapshot_at=now - timedelta(hours=1))
    else:
        tap = sale_tap(canteen["card_uid"], [(canteen["juice"], 1)], 1,
                       tapped_at=now - timedelta(hours=1), snapshot_at=now - timedelta(hours=26))
    result = _one(client, canteen["device"], "canteen", tap)
    _flagged(result, "CLOCK_SUSPICIOUS")
    with SessionLocal() as db:
        sale = db.scalar(select(Sale))
        assert sale.device_tapped_at == datetime.fromisoformat(tap["tapped_at"])
        assert sale.created_at == sale.synced_at


def test_several_codes_one_row(client, canteen):
    _set_card(canteen["card_uid"], status="BLOCKED", offline_limit_meals=0)
    dear = make_item(client, canteen["canteen"], "Big plate", 6000)
    result = _one(client, canteen["device"], "canteen", sale_tap(canteen["card_uid"], [(dear, 1)], 1))
    _flagged(result, "CARD_BLOCKED", "OFFLINE_LIMIT_EXCEEDED")
    with SessionLocal() as db:
        rows = db.scalars(select(OfflineException)).all()
        assert len(rows) == 1
        assert rows[0].student_id == uuid.UUID(canteen["student"]["id"])
        assert rows[0].sale_id is not None and rows[0].status == "OPEN"


def test_duplicate_repeats_stored_codes(client, canteen):
    _set_card(canteen["card_uid"], status="BLOCKED")
    tap = sale_tap(canteen["card_uid"], [(canteen["juice"], 1)], 1)
    _one(client, canteen["device"], "canteen", tap)
    again = _one(client, canteen["device"], "canteen", tap)
    assert again["outcome"] == "DUPLICATE" and again["exceptions"] == ["CARD_BLOCKED"]


# ---------------------------------------------------------------- daladala exceptions


@pytest.fixture
def daladala(client):
    return transit_setup(client, transit=2000, pass_price=5000)


def test_ride_caps_and_recent_tap(client, daladala):
    _set_student(daladala["student"]["id"], transit_daily_ride_cap=1, transit_daily_spend_cap=400)
    now = datetime.now(DAR)
    first = _one(client, daladala["device"], "daladala",
                 ride_tap(daladala["card_uid"], daladala["route"], 1, tapped_at=now - timedelta(minutes=30)))
    assert first["outcome"] == "POSTED"
    second = _one(client, daladala["device"], "daladala",
                  ride_tap(daladala["card_uid"], daladala["route"], 2,
                           tapped_at=now - timedelta(minutes=29)))
    _flagged(second, "DAILY_LIMIT_EXCEEDED", "RECENT_TAP")


def test_expired_pass_is_flagged(client, daladala):
    dev = client.post(
        "/dev/credit",
        json={"student_id": daladala["student"]["id"], "pocket": "TRANSIT", "amount": 5000},
        headers={"Idempotency-Key": str(uuid.uuid4())},
    )
    assert dev.status_code == 201
    headers = {**auth_headers(client, daladala["guardian"]), "Idempotency-Key": str(uuid.uuid4())}
    bought = client.post(f"/me/students/{daladala['student']['id']}/passes",
                         json={"route_id": daladala["route"]["id"]}, headers=headers).json()
    # Move the pass into the past so it no longer covers the tap day.
    with SessionLocal() as db:
        db.execute(
            update(TransitPass)
            .where(TransitPass.id == uuid.UUID(bought["id"]))
            .values(
                valid_from=TransitPass.valid_from - 10,
                valid_to=TransitPass.valid_to - 10,
            )
        )
        db.commit()
    tap = ride_tap(daladala["card_uid"], daladala["route"], 1, fare=0, pass_id=bought["id"])
    _flagged(_one(client, daladala["device"], "daladala", tap), "PASS_INVALID")


def test_transit_offline_limit(client, daladala):
    _set_card(daladala["card_uid"], offline_limit_transit=500)
    tap = ride_tap(daladala["card_uid"], daladala["route"], 1, fare=2600)
    _flagged(_one(client, daladala["device"], "daladala", tap), "OFFLINE_LIMIT_EXCEEDED")
    assert balances(client, daladala["student"]["id"])["transit"] == -600


# ---------------------------------------------------------------- rejections


def test_rejections_are_stored_once(client, canteen, daladala):
    other_canteen = make_canteen(client, canteen["school"])
    foreign_item = make_item(client, other_canteen, "Foreign", 100)
    other_route = make_route(client, make_operator(client))

    cases = [
        (canteen["device"], "canteen", sale_tap("04DEADBEEF00", [(canteen["juice"], 1)], 1), "CARD_UNKNOWN"),
        (canteen["device"], "canteen", sale_tap(canteen["card_uid"], [(foreign_item, 1)], 2), "ITEM_UNAVAILABLE"),
        (daladala["device"], "daladala",
         ride_tap(daladala["card_uid"], {"id": str(uuid.uuid4())}, 1), "STAGE_INVALID"),
        (daladala["device"], "daladala",
         ride_tap(daladala["card_uid"], daladala["route"], 2, boarding=99, alighting=1), "VALIDATION"),
        (daladala["device"], "daladala",
         ride_tap(daladala["card_uid"], daladala["route"], 3, boarding=1, alighting=1), "STAGE_INVALID"),
        (daladala["device"], "daladala",
         ride_tap(daladala["card_uid"], other_route, 4, fare=0, pass_id=str(uuid.uuid4())), "PASS_UNKNOWN"),
    ]
    for device, kind, tap, code in cases:
        first = _one(client, device, kind, tap)
        assert first["outcome"] == "REJECTED" and first["code"] == code, (code, first)
        again = _one(client, device, kind, tap)
        assert again == first
    with SessionLocal() as db:
        assert db.scalar(select(func.count()).select_from(SyncRejection)) == len(cases)
        stored = db.scalar(select(SyncRejection).where(SyncRejection.code == "CARD_UNKNOWN"))
        assert stored.payload["card_uid"] == "04DEADBEEF00" and stored.seq == 1
    assert balances(client, canteen["student"]["id"])["meals"] == 5000
