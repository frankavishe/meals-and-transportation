"""US2: the caps and the balance hold when conductor terminals race (research R8)."""

import uuid
from concurrent.futures import ThreadPoolExecutor
from threading import Barrier

from sqlalchemy import func, select, update

from app.db import SessionLocal
from app.ledger.errors import DomainError
from app.models import Device, Ride, Student
from app.services import transit as service
from tests.factories import balances, make_vehicle, register_vehicle_device, transit_setup


def _race(calls):
    """Run each (device_id, uid, boarding, alighting, client_ride_id) at the same instant."""
    barrier = Barrier(len(calls))

    def run(call):
        device_id, uid, boarding, alighting, client_ride_id = call
        with SessionLocal() as s:
            device = s.get(Device, uuid.UUID(device_id))
            barrier.wait()
            try:
                new, _ = service.ride(
                    s,
                    device=device,
                    card_uid=uid,
                    boarding_seq=boarding,
                    alighting_seq=alighting,
                    client_ride_id=client_ride_id or uuid.uuid4(),
                )
                return "OK", new.id
            except DomainError as exc:
                return exc.code, None

    with ThreadPoolExecutor(len(calls)) as pool:
        return list(pool.map(run, calls))


def _second_device(client, setup):
    vehicle = make_vehicle(client, setup["operator"], route=setup["route"])
    return register_vehicle_device(client, vehicle, "Conductor 2")


def _caps(student_id, rides=None, spend=None):
    with SessionLocal() as s:
        s.execute(
            update(Student)
            .where(Student.id == uuid.UUID(student_id))
            .values(transit_daily_ride_cap=rides, transit_daily_spend_cap=spend)
        )
        s.commit()


def _consistent(client, student_id):
    assert client.get("/ledger/trial-balance").json()["accounts_total"] == 0
    assert balances(client, student_id)["transit"] >= 0


def _rides() -> int:
    with SessionLocal() as s:
        return s.scalar(select(func.count()).select_from(Ride))


def test_ride_cap_under_race(client):
    setup = transit_setup(client)
    _caps(setup["student"]["id"], rides=1)
    other = _second_device(client, setup)
    uid = setup["card_uid"]
    results = _race([(setup["device"]["id"], uid, 1, 3, None), (other["id"], uid, 1, 3, None)])
    assert sorted(code for code, _ in results) == ["DAILY_LIMIT_EXCEEDED", "OK"]
    assert balances(client, setup["student"]["id"])["transit"] == 9700
    _consistent(client, setup["student"]["id"])


def test_spend_cap_under_race(client):
    setup = transit_setup(client)
    _caps(setup["student"]["id"], spend=400)
    other = _second_device(client, setup)
    uid = setup["card_uid"]
    results = _race([(setup["device"]["id"], uid, 1, 3, None), (other["id"], uid, 1, 3, None)])
    assert sorted(code for code, _ in results) == ["DAILY_LIMIT_EXCEEDED", "OK"]
    _consistent(client, setup["student"]["id"])


def test_overdraw_under_race(client):
    setup = transit_setup(client, transit=300)
    other = _second_device(client, setup)
    uid = setup["card_uid"]
    results = _race([(setup["device"]["id"], uid, 1, 3, None), (other["id"], uid, 1, 3, None)])
    assert sorted(code for code, _ in results) == ["INSUFFICIENT_FUNDS", "OK"]
    assert balances(client, setup["student"]["id"])["transit"] == 0
    _consistent(client, setup["student"]["id"])


def test_same_client_ride_id_concurrently_charges_once(client):
    setup = transit_setup(client)
    rid = uuid.uuid4()
    uid = setup["card_uid"]
    results = _race([(setup["device"]["id"], uid, 1, 3, rid)] * 3)
    assert [code for code, _ in results] == ["OK"] * 3
    assert len({ride_id for _, ride_id in results}) == 1
    assert _rides() == 1
    assert balances(client, setup["student"]["id"])["transit"] == 9700
    _consistent(client, setup["student"]["id"])
