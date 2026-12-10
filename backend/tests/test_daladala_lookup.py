"""US1: the conductor terminal's route view and the privacy-minimal lookup (research R9)."""

import pytest

from tests.factories import make_vehicle, register_vehicle_device, signed, transit_setup

LOOKUP = "/terminal/daladala/lookup"


@pytest.fixture
def setup(client):
    return transit_setup(client)


def _lookup(client, device, uid, boarding=1, alighting=3):
    return signed(
        client,
        device,
        "POST",
        LOOKUP,
        json={"card_uid": uid, "boarding_seq": boarding, "alighting_seq": alighting},
    )


def _keys(value) -> set:
    if isinstance(value, dict):
        return set(value) | set().union(*(_keys(v) for v in value.values()))
    if isinstance(value, list):
        return set().union(*(_keys(v) for v in value)) if value else set()
    return set()


def test_route_view(client, setup):
    r = signed(client, setup["device"], "GET", "/terminal/daladala/route")
    assert r.status_code == 200, r.text
    body = r.json()
    assert body["device"] == {"id": setup["device"]["id"], "label": "Conductor 1"}
    assert body["vehicle"]["plate"] == setup["vehicle"]["plate"]
    assert body["operator"]["name"] == setup["operator"]["name"]
    assert body["conductor"] == {"name": "Juma"}
    route = body["route"]
    assert route["latra_code"] == setup["route"]["latra_code"]
    assert route["fare_kind"] == "STAGE"
    assert [s["name"] for s in route["stages"]] == ["Kimara", "Ubungo", "Magomeni", "Posta"]
    assert [s["seq"] for s in route["stages"]] == [1, 2, 3, 4]
    assert route["bands"] == [
        {"stages": 1, "student_fare": 200},
        {"stages": 2, "student_fare": 300},
        {"stages": 3, "student_fare": 400},
    ]
    assert "adult_fare" not in _keys(body)
    assert body["server_time"]


def test_route_view_without_route(client, setup):
    vehicle = make_vehicle(client, setup["operator"])
    device = register_vehicle_device(client, vehicle)
    r = signed(client, device, "GET", "/terminal/daladala/route")
    assert r.status_code == 200 and r.json()["route"] is None
    assert r.json()["conductor"] is None


def test_lookup_shape(client, setup):
    r = _lookup(client, setup["device"], setup["card_uid"])
    assert r.status_code == 200, r.text
    assert r.json() == {
        "first_name": "Asha",
        "transit_balance": 10_000,
        "stages": 2,
        "fare": 300,
        "pass_valid_to": None,
        "rides_today": 0,
        "rides_remaining_today": None,
        "spend_remaining_today": None,
        "recent_tap": False,
    }


def test_lookup_reveals_nothing_else(client, setup):
    body = _lookup(client, setup["device"], setup["card_uid"]).json()
    forbidden = {"class_name", "school", "school_id", "meals_balance", "meals", "full_name",
                 "guardians", "guardian", "student_id"}
    assert not (_keys(body) & forbidden)


def test_lookup_refusals_match_rides(client, setup):
    r = _lookup(client, setup["device"], "DEADBEEF00")
    assert r.status_code == 404 and r.json()["code"] == "CARD_UNKNOWN"
    r = _lookup(client, setup["device"], setup["card_uid"], 2, 2)
    assert r.status_code == 422 and r.json()["code"] == "STAGE_INVALID"
    card_id = client.get(f"/cards/{setup['card_uid']}").json()["id"]
    client.post(f"/cards/{card_id}/block")
    r = _lookup(client, setup["device"], setup["card_uid"])
    assert r.status_code == 409 and r.json()["code"] == "CARD_BLOCKED"


def test_lookup_reports_recent_tap(client, setup):
    from tests.factories import ride

    assert ride(client, setup["device"], setup["card_uid"]).status_code == 201
    body = _lookup(client, setup["device"], setup["card_uid"]).json()
    assert body["recent_tap"] is True and body["rides_today"] == 1
    assert body["transit_balance"] == 9700
