"""US1: a signed conductor terminal charges the Transit pocket once per ride."""

from datetime import datetime, timedelta

import pytest
from sqlalchemy import func, select, update

from app.db import SessionLocal
from app.models import Ride, Route, Vehicle
from app.schemas.common import DAR
from app.services import transit as service
from tests.factories import (
    balances,
    dev_credit,
    issue_card,
    key,
    make_operator,
    make_route,
    make_school,
    make_student,
    make_vehicle,
    register_vehicle_device,
    ride,
    signed,
    transit_setup,
)

RIDES = "/terminal/daladala/rides"


def _rides() -> int:
    with SessionLocal() as s:
        return s.scalar(select(func.count()).select_from(Ride))


def _trial(client) -> dict:
    return client.get("/ledger/trial-balance").json()


@pytest.fixture
def setup(client):
    return transit_setup(client)


@pytest.fixture
def fix_clock(monkeypatch):
    def set_time(moment: datetime) -> None:
        monkeypatch.setattr(service, "clock", lambda: moment)

    return set_time


def test_happy_ride(client, setup):
    dev_credit(client, setup["student"]["id"], 2000)  # Meals, must stay untouched
    k = key()
    r = ride(client, setup["device"], setup["card_uid"], 1, 3, k=k)
    assert r.status_code == 201, r.text
    body = r.json()
    assert body["client_ride_id"] == k and body["replayed"] is False
    assert body["status"] == "POSTED" and body["paid_with"] == "FARE"
    assert body["fare"] == 300 and body["stages"] == 2
    assert body["route_code"] == setup["route"]["latra_code"]
    assert body["boarding_stage"] == "Kimara" and body["alighting_stage"] == "Magomeni"
    assert body["first_name"] == "Asha" and body["transit_balance_after"] == 9700
    assert body["pass_valid_to"] is None and body["journal_entry_id"]

    assert balances(client, setup["student"]["id"]) == {"meals": 2000, "transit": 9700}
    line = client.get(
        f"/students/{setup['student']['id']}/statement", params={"pocket": "TRANSIT"}
    ).json()["items"][0]
    assert line["entry_type"] == "FARE_PAYMENT" and line["amount"] == -300
    assert line["description"] == f"Daladala {setup['route']['latra_code']}: Kimara → Magomeni"
    trial = _trial(client)
    assert trial["accounts_total"] == 0
    assert trial["by_kind"]["OPERATOR_PAYABLE"] == 300


def test_reverse_direction_costs_the_same(client, setup):
    r = ride(client, setup["device"], setup["card_uid"], 3, 1)
    assert r.status_code == 201, r.text
    assert r.json()["fare"] == 300 and r.json()["alighting_stage"] == "Kimara"


def test_uid_with_colons_and_lowercase(client, setup):
    uid = ":".join(setup["card_uid"][i : i + 2] for i in range(0, 12, 2)).lower()
    assert ride(client, setup["device"], uid).status_code == 201


def test_insufficient_transit_never_uses_meals(client):
    setup = transit_setup(client, transit=100)
    dev_credit(client, setup["student"]["id"], 5000)  # Meals
    r = ride(client, setup["device"], setup["card_uid"])
    assert r.status_code == 409 and r.json()["code"] == "INSUFFICIENT_FUNDS"
    assert _rides() == 0
    assert balances(client, setup["student"]["id"]) == {"meals": 5000, "transit": 100}


def test_unknown_card(client, setup):
    r = ride(client, setup["device"], "DEADBEEF00")
    assert r.status_code == 404 and r.json()["code"] == "CARD_UNKNOWN"


def test_blocked_card(client, setup):
    card_id = client.get(f"/cards/{setup['card_uid']}").json()["id"]
    assert client.post(f"/cards/{card_id}/block").status_code == 200
    r = ride(client, setup["device"], setup["card_uid"])
    assert r.status_code == 409 and r.json()["code"] == "CARD_BLOCKED"


def test_replaced_card_is_refused_new_card_works(client, setup):
    card_id = client.get(f"/cards/{setup['card_uid']}").json()["id"]
    r = client.post(f"/cards/{card_id}/replace", json={"new_nfc_uid": "AABBCCDD99"})
    assert r.status_code == 201, r.text
    r = ride(client, setup["device"], setup["card_uid"])
    assert r.status_code == 409 and r.json()["code"] == "CARD_BLOCKED"
    assert ride(client, setup["device"], "AABBCCDD99").status_code == 201


def test_student_of_any_school_may_ride(client, setup):
    other = make_student(client, school=make_school(client))
    dev_credit(client, other["id"], 1000, pocket="TRANSIT")
    uid = issue_card(client, other)
    assert ride(client, setup["device"], uid).status_code == 201


@pytest.mark.parametrize(
    ("boarding", "alighting"), [(0, 2), (1, 5), (5, 1), (2, 2), (1, None), (2, 41)]
)
def test_bad_stages(client, setup, boarding, alighting):
    r = ride(client, setup["device"], setup["card_uid"], boarding, alighting)
    assert r.status_code == 422, r.text
    assert r.json()["code"] in ("STAGE_INVALID", "VALIDATION")
    assert _rides() == 0


def test_vehicle_without_route(client, setup):
    vehicle = make_vehicle(client, setup["operator"])
    device = register_vehicle_device(client, vehicle)
    r = ride(client, device, setup["card_uid"])
    assert r.status_code == 409 and r.json()["code"] == "NO_ROUTE"


def test_inactive_vehicle_or_route(client, setup):
    with SessionLocal() as s:
        s.execute(update(Vehicle).values(active=False))
        s.commit()
    r = ride(client, setup["device"], setup["card_uid"])
    assert r.status_code == 409 and r.json()["code"] == "NO_ROUTE"
    with SessionLocal() as s:
        s.execute(update(Vehicle).values(active=True))
        s.execute(update(Route).values(active=False))
        s.commit()
    r = ride(client, setup["device"], setup["card_uid"])
    assert r.status_code == 409 and r.json()["code"] == "NO_ROUTE"


def test_route_without_fare(client, setup):
    route = make_route(client, setup["operator"], kind=None)
    vehicle = make_vehicle(client, setup["operator"], route=route)
    device = register_vehicle_device(client, vehicle)
    r = ride(client, device, setup["card_uid"])
    assert r.status_code == 409 and r.json()["code"] == "NO_ROUTE"


def test_replay_same_key_same_body(client, setup):
    k = key()
    first = ride(client, setup["device"], setup["card_uid"], k=k)
    again = ride(client, setup["device"], setup["card_uid"], k=k)
    assert first.status_code == 201 and again.status_code == 200
    assert again.json()["replayed"] is True and again.json()["id"] == first.json()["id"]
    assert again.json()["transit_balance_after"] == 9700
    assert _rides() == 1
    assert balances(client, setup["student"]["id"])["transit"] == 9700


def test_same_key_different_body_conflicts(client, setup):
    k = key()
    assert ride(client, setup["device"], setup["card_uid"], 1, 3, k=k).status_code == 201
    r = ride(client, setup["device"], setup["card_uid"], 1, 4, k=k)
    assert r.status_code == 409 and r.json()["code"] == "IDEMPOTENCY_CONFLICT"


def test_idempotency_key_required_and_must_be_uuid(client, setup):
    body = {"card_uid": setup["card_uid"], "boarding_seq": 1, "alighting_seq": 3}
    assert signed(client, setup["device"], "POST", RIDES, json=body).status_code == 422
    r = signed(
        client, setup["device"], "POST", RIDES, json=body, headers={"Idempotency-Key": "abc"}
    )
    assert r.status_code == 422
    assert _rides() == 0


def test_same_client_ride_id_on_two_vehicles_is_two_rides(client, setup):
    other = make_vehicle(client, setup["operator"], route=setup["route"])
    device = register_vehicle_device(client, other)
    k = key()
    assert ride(client, setup["device"], setup["card_uid"], k=k).status_code == 201
    assert ride(client, device, setup["card_uid"], k=k).status_code == 201
    assert _rides() == 2


def test_recent_tap_on_same_vehicle(client, setup, fix_clock):
    start = datetime.now(DAR)
    fix_clock(start)
    first = ride(client, setup["device"], setup["card_uid"])
    assert first.status_code == 201
    fix_clock(start + timedelta(seconds=60))
    r = ride(client, setup["device"], setup["card_uid"], 2, 4)
    assert r.status_code == 409 and r.json()["code"] == "RECENT_TAP"
    assert r.json()["ride_id"] == first.json()["id"]
    fix_clock(start + timedelta(seconds=121))
    assert ride(client, setup["device"], setup["card_uid"], 2, 4).status_code == 201


def test_recent_tap_on_another_vehicle_is_allowed(client, setup, fix_clock):
    start = datetime.now(DAR)
    fix_clock(start)
    assert ride(client, setup["device"], setup["card_uid"]).status_code == 201
    other = make_vehicle(client, setup["operator"], route=setup["route"])
    device = register_vehicle_device(client, other)
    fix_clock(start + timedelta(seconds=60))
    assert ride(client, device, setup["card_uid"]).status_code == 201


def test_flat_route_needs_no_destination(client, setup):
    operator = make_operator(client)
    route = make_route(client, operator, kind="FLAT", bands=((1, 500, 250),))
    vehicle = make_vehicle(client, operator, route=route)
    device = register_vehicle_device(client, vehicle)
    r = ride(client, device, setup["card_uid"], 2, None)
    assert r.status_code == 201, r.text
    assert r.json()["fare"] == 250 and r.json()["alighting_stage"] is None
    line = client.get(
        f"/students/{setup['student']['id']}/statement", params={"pocket": "TRANSIT"}
    ).json()["items"][0]
    assert line["description"] == f"Daladala {route['latra_code']}: Ubungo"
