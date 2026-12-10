"""US2: the guardian's daily caps at the door of the daladala (research R4, R7).

The service clock is fixed with monkeypatch, and caps are set directly in the database, so
these tests don't depend on US4.
"""

import uuid
from datetime import datetime, time, timedelta

import pytest
from sqlalchemy import update

from app.db import SessionLocal
from app.models import Ride, Student
from app.schemas.common import DAR
from app.services import transit as service
from tests.factories import make_vehicle, register_vehicle_device, ride, signed, transit_setup


@pytest.fixture
def setup(client):
    return transit_setup(client)


@pytest.fixture
def clock(monkeypatch):
    """A movable clock starting at 07:00 today; each ride moves it on 5 minutes, so the
    recent-tap rule never interferes."""
    state = {"now": datetime.combine(datetime.now(DAR).date(), time(7), tzinfo=DAR)}
    monkeypatch.setattr(service, "clock", lambda: state["now"])

    def advance(**delta):
        state["now"] += timedelta(**delta)
        return state["now"]

    return advance


def _caps(student_id, rides=None, spend=None):
    with SessionLocal() as s:
        s.execute(
            update(Student)
            .where(Student.id == uuid.UUID(student_id))
            .values(transit_daily_ride_cap=rides, transit_daily_spend_cap=spend)
        )
        s.commit()


def _ride(client, setup, clock, a=1, b=3):
    clock(minutes=5)
    return ride(client, setup["device"], setup["card_uid"], a, b)


def test_ride_cap(client, setup, clock):
    _caps(setup["student"]["id"], rides=2)
    assert _ride(client, setup, clock).status_code == 201
    assert _ride(client, setup, clock).status_code == 201
    r = _ride(client, setup, clock)
    assert r.status_code == 409 and r.json()["code"] == "DAILY_LIMIT_EXCEEDED"
    assert r.json()["cap"] == "RIDES" and r.json()["remaining_today"] == 0


def test_spend_cap(client, setup, clock):
    _caps(setup["student"]["id"], spend=500)
    assert _ride(client, setup, clock).status_code == 201  # 300
    r = _ride(client, setup, clock)  # another 300 would be 600
    assert r.status_code == 409 and r.json()["code"] == "DAILY_LIMIT_EXCEEDED"
    assert r.json()["cap"] == "SPEND" and r.json()["remaining_today"] == 200
    assert _ride(client, setup, clock, 1, 2).status_code == 201  # 200 fits exactly


def test_both_caps_the_stricter_bites(client, setup, clock):
    _caps(setup["student"]["id"], rides=5, spend=300)
    assert _ride(client, setup, clock).status_code == 201
    r = _ride(client, setup, clock)
    assert r.json()["cap"] == "SPEND"
    _caps(setup["student"]["id"], rides=1, spend=10_000)
    assert _ride(client, setup, clock).json()["cap"] == "RIDES"


def test_no_caps_means_unlimited(client, setup, clock):
    for _ in range(6):
        assert _ride(client, setup, clock).status_code == 201


def test_voided_rides_do_not_count(client, setup, clock):
    _caps(setup["student"]["id"], rides=1)
    first = _ride(client, setup, clock)
    assert first.status_code == 201
    with SessionLocal() as s:  # a pass-free void without money, set directly for this test
        s.execute(
            update(Ride)
            .where(Ride.id == uuid.UUID(first.json()["id"]))
            .values(status="VOIDED", void_key="test-void")
        )
        s.commit()
    assert _ride(client, setup, clock).status_code == 201


def test_yesterdays_rides_do_not_count(client, setup, clock):
    _caps(setup["student"]["id"], rides=1)
    assert _ride(client, setup, clock).status_code == 201
    assert _ride(client, setup, clock).status_code == 409
    clock(days=1)
    assert _ride(client, setup, clock).status_code == 201


def test_caps_count_rides_on_any_vehicle(client, setup, clock):
    _caps(setup["student"]["id"], rides=1)
    assert _ride(client, setup, clock).status_code == 201
    other = register_vehicle_device(
        client, make_vehicle(client, setup["operator"], route=setup["route"])
    )
    clock(minutes=5)
    r = ride(client, other, setup["card_uid"])
    assert r.status_code == 409 and r.json()["cap"] == "RIDES"


def test_lookup_reflects_caps(client, setup, clock):
    _caps(setup["student"]["id"], rides=3, spend=1000)
    assert _ride(client, setup, clock).status_code == 201
    clock(minutes=5)
    body = signed(
        client,
        setup["device"],
        "POST",
        "/terminal/daladala/lookup",
        json={"card_uid": setup["card_uid"], "boarding_seq": 1, "alighting_seq": 4},
    ).json()
    assert body["rides_today"] == 1
    assert body["rides_remaining_today"] == 2
    assert body["spend_remaining_today"] == 700
    assert body["fare"] == 400
