"""005 US1: queued daladala rides post exactly once, as of their own time."""

import uuid
from datetime import datetime, time, timedelta

import pytest
from sqlalchemy import select

from app.db import SessionLocal
from app.models import JournalEntry, Ride, TransitPass
from app.schemas.common import DAR
from app.services import offline as offline_service
from app.services import transit as transit_service
from tests.factories import auth_headers, balances, ride_tap, sync, transit_setup


@pytest.fixture
def setup(client):
    return transit_setup(client, transit=10_000, pass_price=5000)


def _ride(db):
    return db.scalar(select(Ride))


def test_paid_rides_post_with_the_terminals_fare(client, setup):
    now = datetime.now(DAR)
    taps = [
        ride_tap(setup["card_uid"], setup["route"], 1, fare=250, tapped_at=now - timedelta(minutes=20)),
        ride_tap(setup["card_uid"], setup["route"], 2, boarding=3, alighting=1, fare=300,
                 tapped_at=now - timedelta(minutes=10)),
    ]
    r = sync(client, setup["device"], "daladala", taps)
    assert r.status_code == 200, r.text
    assert [x["outcome"] for x in r.json()["results"]] == ["POSTED", "POSTED"]
    assert balances(client, setup["student"]["id"])["transit"] == 10_000 - 550
    with SessionLocal() as db:
        rides = db.scalars(select(Ride).order_by(Ride.device_seq)).all()
        assert [r.fare for r in rides] == [250, 300]
        assert [r.stages for r in rides] == [2, 2]
        assert all(r.offline and r.route_id == uuid.UUID(setup["route"]["id"]) for r in rides)
        entry = db.get(JournalEntry, rides[0].journal_entry_id)
        assert entry.entry_type == "FARE_PAYMENT"


def test_pass_ride_posts_without_entry(client, setup):
    r = client.post(
        f"/me/students/{setup['student']['id']}/passes",
        json={"route_id": setup["route"]["id"]},
        headers={**auth_headers(client, setup["guardian"]), "Idempotency-Key": str(uuid.uuid4())},
    )
    assert r.status_code == 201, r.text
    pass_id = r.json()["id"]
    before = balances(client, setup["student"]["id"])["transit"]
    tap = ride_tap(setup["card_uid"], setup["route"], 1, fare=0, pass_id=pass_id)
    r = sync(client, setup["device"], "daladala", [tap])
    assert r.json()["results"][0]["outcome"] == "POSTED", r.text
    assert balances(client, setup["student"]["id"])["transit"] == before
    with SessionLocal() as db:
        ride = _ride(db)
        assert ride.fare == 0 and ride.journal_entry_id is None
        assert ride.pass_id == uuid.UUID(pass_id)


def test_free_ride_without_pass_is_rejected(client, setup):
    tap = ride_tap(setup["card_uid"], setup["route"], 1, fare=0)
    r = sync(client, setup["device"], "daladala", [tap])
    result = r.json()["results"][0]
    assert result["outcome"] == "REJECTED" and result["code"] == "VALIDATION"


def test_tap_day_is_used_not_sync_day(client, setup, monkeypatch):
    """A ride at 23:59 synced at 00:05 counts towards the earlier day's cap."""
    today = datetime.now(DAR).date()
    late = datetime.combine(today - timedelta(days=1), time(23, 59), tzinfo=DAR)
    sync_time = datetime.combine(today, time(0, 5), tzinfo=DAR)
    monkeypatch.setattr(offline_service, "clock", lambda: sync_time)
    monkeypatch.setattr(transit_service, "clock", lambda: sync_time)
    tap = ride_tap(setup["card_uid"], setup["route"], 1, tapped_at=late)
    r = sync(client, setup["device"], "daladala", [tap])
    assert r.json()["results"][0]["outcome"] == "POSTED", r.text
    with SessionLocal() as db:
        ride = _ride(db)
        assert ride.created_at.astimezone(DAR).date() == today - timedelta(days=1)
        assert transit_service.rides_today(db, ride.student_id, sync_time) == 0
        assert transit_service.rides_today(db, ride.student_id, late) == 1
        assert db.scalar(select(TransitPass)) is None


def test_admin_rides_list_marks_offline(client, setup):
    sync(client, setup["device"], "daladala", [ride_tap(setup["card_uid"], setup["route"], 5)])
    item = client.get("/admin/rides").json()["items"][0]
    assert item["offline"] is True and item["device_seq"] == 5
