"""US5: admins list daladala rides and void mistakes through a ledger reversal (research R5)."""

import uuid
from concurrent.futures import ThreadPoolExecutor
from datetime import datetime, time, timedelta
from threading import Barrier

import pytest
from sqlalchemy import func, select, update

from app.db import SessionLocal
from app.ledger.errors import DomainError
from app.models import Device, JournalEntry, Ride, Student
from app.schemas.common import DAR
from app.services import transit as service
from tests.factories import (
    auth_headers,
    balances,
    key,
    make_operator,
    make_route,
    make_vehicle,
    register_vehicle_device,
    ride,
    transit_setup,
)


def _void(client, ride_id, reason="Wrong stage", k=None):
    return client.post(
        f"/admin/rides/{ride_id}/void",
        json={"reason": reason},
        headers={"Idempotency-Key": k or key()},
    )


def _trial(client):
    return client.get("/ledger/trial-balance").json()


def _reversals() -> int:
    with SessionLocal() as s:
        return s.scalar(
            select(func.count())
            .select_from(JournalEntry)
            .where(JournalEntry.entry_type == "REVERSAL")
        )


def _entries() -> int:
    with SessionLocal() as s:
        return s.scalar(select(func.count()).select_from(JournalEntry))


@pytest.fixture
def setup(client):
    return transit_setup(client)


@pytest.fixture
def clock(monkeypatch):
    state = {"now": datetime.combine(datetime.now(DAR).date(), time(7), tzinfo=DAR)}
    monkeypatch.setattr(service, "clock", lambda: state["now"])

    def advance(**delta):
        state["now"] += timedelta(**delta)
        return state["now"]

    return advance


def _ride(client, setup, clock, device=None, a=1, b=3):
    clock(minutes=5)
    r = ride(client, device or setup["device"], setup["card_uid"], a, b)
    assert r.status_code == 201, r.text
    return r.json()


# ---------------------------------------------------------------- list


def test_list_filters_and_paging(client, setup, clock):
    ids = [_ride(client, setup, clock)["id"] for _ in range(3)]
    other_op = make_operator(client)
    other_route = make_route(client, other_op, stages=("Mbezi", "Kimara", "Ubungo"))
    other = register_vehicle_device(client, make_vehicle(client, other_op, route=other_route))
    _ride(client, setup, clock, device=other)

    with SessionLocal() as s:  # one ride yesterday
        s.execute(
            update(Ride)
            .where(Ride.id == uuid.UUID(ids[0]))
            .values(created_at=Ride.created_at - timedelta(days=1))
        )
        s.commit()
    _void(client, ids[1])

    all_rides = client.get("/admin/rides").json()
    assert all_rides["total"] == 4
    times = [r["created_at"] for r in all_rides["items"]]
    assert times == sorted(times, reverse=True)
    first = all_rides["items"][0]
    assert first["student_name"] == setup["student"]["full_name"]
    assert first["operator_name"] == other_op["name"]
    assert first["vehicle_plate"]

    mine = client.get("/admin/rides", params={"operator_id": setup["operator"]["id"]}).json()
    assert mine["total"] == 3
    today = datetime.now(DAR).date()
    on_day = client.get(
        "/admin/rides", params={"operator_id": setup["operator"]["id"], "date": today.isoformat()}
    ).json()
    assert on_day["total"] == 2
    yesterday = (today - timedelta(days=1)).isoformat()
    assert [
        r["id"] for r in client.get("/admin/rides", params={"date": yesterday}).json()["items"]
    ] == [ids[0]]
    voided = client.get("/admin/rides", params={"status": "VOIDED"}).json()
    assert [r["id"] for r in voided["items"]] == [ids[1]]
    page = client.get("/admin/rides", params={"limit": 2, "offset": 2}).json()
    assert page["total"] == 4 and len(page["items"]) == 2
    assert client.get("/admin/rides", params={"status": "LOST"}).status_code == 422


# ---------------------------------------------------------------- void


def test_void_paid_ride(client, setup, clock):
    r = _ride(client, setup, clock)
    assert balances(client, setup["student"]["id"])["transit"] == 9700
    v = _void(client, r["id"])
    assert v.status_code == 200, v.text
    body = v.json()
    assert body["status"] == "VOIDED" and body["void_reason"] == "Wrong stage"
    assert body["void_entry_id"] and body["voided_at"]
    assert balances(client, setup["student"]["id"])["transit"] == 10_000
    statement = client.get(
        f"/students/{setup['student']['id']}/statement", params={"pocket": "TRANSIT"}
    ).json()["items"]
    assert statement[0]["entry_type"] == "REVERSAL" and statement[0]["amount"] == 300
    trial = _trial(client)
    assert trial["by_kind"]["OPERATOR_PAYABLE"] == 0 and trial["accounts_total"] == 0


def test_void_pass_ride(client, setup, clock):
    headers = {**auth_headers(client, setup["guardian"]), "Idempotency-Key": key()}
    r = client.post(
        f"/me/students/{setup['student']['id']}/passes",
        json={"route_id": setup["route"]["id"]},
        headers=headers,
    )
    assert r.status_code == 201, r.text
    free = _ride(client, setup, clock)
    assert free["fare"] == 0
    before = _entries()
    v = _void(client, free["id"])
    assert v.status_code == 200, v.text
    assert v.json()["status"] == "VOIDED" and v.json()["void_entry_id"] is None
    assert _entries() == before


def test_void_idempotency(client, setup, clock):
    r = _ride(client, setup, clock)
    k = key()
    first = _void(client, r["id"], k=k)
    again = _void(client, r["id"], k=k)
    assert again.status_code == 200 and again.json() == first.json()
    assert _reversals() == 1
    other = _void(client, r["id"])
    assert other.status_code == 409 and other.json()["code"] == "ALREADY_VOIDED"

    second = _ride(client, setup, clock)
    used = _void(client, second["id"], k=k)  # key already belongs to the first reversal
    assert used.status_code == 409 and used.json()["code"] == "IDEMPOTENCY_CONFLICT"
    assert balances(client, setup["student"]["id"])["transit"] == 9700


def test_void_errors(client, setup, clock):
    assert _void(client, uuid.uuid4()).status_code == 404
    r = _ride(client, setup, clock)
    assert _void(client, r["id"], reason="").status_code == 422
    assert _void(client, r["id"], reason="   ").status_code == 422
    resp = client.post(f"/admin/rides/{r['id']}/void", json={"reason": "x"})
    assert resp.status_code == 422  # Idempotency-Key required


def test_voided_rides_free_the_caps(client, setup, clock):
    with SessionLocal() as s:
        s.execute(
            update(Student)
            .where(Student.id == uuid.UUID(setup["student"]["id"]))
            .values(transit_daily_ride_cap=1, transit_daily_spend_cap=300)
        )
        s.commit()
    r = _ride(client, setup, clock)
    clock(minutes=5)
    assert ride(client, setup["device"], setup["card_uid"]).status_code == 409
    _void(client, r["id"])
    _ride(client, setup, clock)


# ---------------------------------------------------------------- concurrency


def _run_together(*calls):
    barrier = Barrier(len(calls))

    def run(fn):
        with SessionLocal() as s:
            barrier.wait()
            try:
                fn(s)
                return "OK"
            except DomainError as exc:
                return exc.code

    with ThreadPoolExecutor(len(calls)) as pool:
        return list(pool.map(run, calls))


def test_concurrent_voids(client, setup, clock):
    r = _ride(client, setup, clock)
    rid = uuid.UUID(r["id"])
    results = _run_together(
        lambda s: service.void_ride(s, ride_id=rid, reason="a", key=key()),
        lambda s: service.void_ride(s, ride_id=rid, reason="b", key=key()),
    )
    assert sorted(results) == ["ALREADY_VOIDED", "OK"]
    assert _reversals() == 1
    assert balances(client, setup["student"]["id"])["transit"] == 10_000


def test_void_racing_a_new_ride(client, setup, clock):
    r = _ride(client, setup, clock)
    rid = uuid.UUID(r["id"])
    clock(minutes=5)
    other = register_vehicle_device(
        client, make_vehicle(client, setup["operator"], route=setup["route"])
    )
    device_id = uuid.UUID(other["id"])

    def new_ride(s):
        service.ride(
            s,
            device=s.get(Device, device_id),
            card_uid=setup["card_uid"],
            boarding_seq=1,
            alighting_seq=3,
            client_ride_id=uuid.uuid4(),
        )

    results = _run_together(
        lambda s: service.void_ride(s, ride_id=rid, reason="race", key=key()), new_ride
    )
    assert results == ["OK", "OK"]
    assert balances(client, setup["student"]["id"])["transit"] == 9700
    assert _trial(client)["accounts_total"] == 0
