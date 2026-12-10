"""US4: guardians set transit caps and buy weekly route passes from the Transit pocket."""

from datetime import date, datetime, time, timedelta

import pytest

from app.schemas.common import DAR
from app.services import transit as service
from tests.factories import (
    auth_headers,
    key,
    make_guardian,
    make_route,
    make_vehicle,
    register_vehicle_device,
    ride,
    signed,
    transit_setup,
)


@pytest.fixture
def setup(client):
    s = transit_setup(client)
    s["headers"] = auth_headers(client, s["guardian"])
    return s


def _url(student_id, tail):
    return f"/me/students/{student_id}/{tail}"


def _buy(client, setup, route=None, k=None):
    return client.post(
        _url(setup["student"]["id"], "passes"),
        json={"route_id": (route or setup["route"])["id"]},
        headers={**setup["headers"], "Idempotency-Key": k or key()},
    )


def _overview(client, setup):
    r = client.get(_url(setup["student"]["id"], "transit"), headers=setup["headers"])
    assert r.status_code == 200, r.text
    return r.json()


def _transit(client, setup):
    return _overview(client, setup)["transit_balance"]


def _today() -> date:
    return datetime.now(DAR).date()


# ---------------------------------------------------------------- overview and caps


def test_overview_shape(client, setup):
    make_route(client, setup["operator"], stages=("A", "B"))  # no pass price: not listed
    body = _overview(client, setup)
    assert body == {
        "transit_balance": 10_000,
        "caps": {"daily_ride_cap": None, "daily_spend_cap": None},
        "today": {"rides": 0, "spent": 0},
        "passes": [],
        "recent_rides": [],
        "pass_routes": [
            {
                "id": setup["route"]["id"],
                "latra_code": setup["route"]["latra_code"],
                "origin": setup["route"]["origin"],
                "destination": setup["route"]["destination"],
                "operator_name": setup["operator"]["name"],
                "pass_price": 5000,
            }
        ],
    }


def test_overview_today_and_recent_rides(client, setup):
    assert ride(client, setup["device"], setup["card_uid"], 1, 3).status_code == 201
    body = _overview(client, setup)
    assert body["today"] == {"rides": 1, "spent": 300}
    assert body["transit_balance"] == 9700
    [recent] = body["recent_rides"]
    assert recent["route_code"] == setup["route"]["latra_code"]
    assert (recent["boarding_stage"], recent["alighting_stage"]) == ("Kimara", "Magomeni")
    assert (recent["fare"], recent["paid_with"], recent["status"]) == (300, "FARE", "POSTED")


def test_recent_rides_at_most_20_newest_first(client, setup, monkeypatch):
    start = datetime.combine(_today(), time(6), tzinfo=DAR)
    for i in range(22):
        monkeypatch.setattr(service, "clock", lambda i=i: start + timedelta(minutes=3 * i))
        assert ride(client, setup["device"], setup["card_uid"], 1, 2).status_code == 201
    recent = _overview(client, setup)["recent_rides"]
    assert len(recent) == 20
    times = [r["created_at"] for r in recent]
    assert times == sorted(times, reverse=True)


def test_caps_set_clear_and_validate(client, setup):
    url = _url(setup["student"]["id"], "transit-caps")
    r = client.put(
        url, json={"daily_ride_cap": 4, "daily_spend_cap": 2000}, headers=setup["headers"]
    )
    assert r.status_code == 200, r.text
    assert r.json() == {"daily_ride_cap": 4, "daily_spend_cap": 2000}
    assert _overview(client, setup)["caps"] == {"daily_ride_cap": 4, "daily_spend_cap": 2000}
    r = client.put(
        url, json={"daily_ride_cap": None, "daily_spend_cap": None}, headers=setup["headers"]
    )
    assert r.json() == {"daily_ride_cap": None, "daily_spend_cap": None}
    for bad in (
        {"daily_ride_cap": 0, "daily_spend_cap": None},
        {"daily_ride_cap": -1, "daily_spend_cap": None},
        {"daily_ride_cap": 2.5, "daily_spend_cap": None},
        {"daily_ride_cap": 51, "daily_spend_cap": None},
        {"daily_ride_cap": None, "daily_spend_cap": 0},
        {"daily_ride_cap": None, "daily_spend_cap": 10.5},
    ):
        assert client.put(url, json=bad, headers=setup["headers"]).status_code == 422, bad


def test_caps_apply_to_terminal_rides(client, setup, monkeypatch):
    client.put(
        _url(setup["student"]["id"], "transit-caps"),
        json={"daily_ride_cap": 1, "daily_spend_cap": None},
        headers=setup["headers"],
    )
    assert ride(client, setup["device"], setup["card_uid"]).status_code == 201
    other = register_vehicle_device(
        client, make_vehicle(client, setup["operator"], route=setup["route"])
    )
    r = ride(client, other, setup["card_uid"])
    assert r.status_code == 409 and r.json()["code"] == "DAILY_LIMIT_EXCEEDED"


# ---------------------------------------------------------------- passes


def test_buy_pass(client, setup):
    r = _buy(client, setup)
    assert r.status_code == 201, r.text
    body = r.json()
    assert body["valid_from"] == _today().isoformat()
    assert body["valid_to"] == (_today() + timedelta(days=6)).isoformat()
    assert body["price"] == 5000 and body["active"] is True
    assert body["transit_balance_after"] == 5000 and body["replayed"] is False
    assert body["route_code"] == setup["route"]["latra_code"]
    assert body["operator_name"] == setup["operator"]["name"]

    statement = client.get(
        f"/students/{setup['student']['id']}/statement", params={"pocket": "TRANSIT"}
    ).json()["items"]
    assert statement[0]["entry_type"] == "PASS_PURCHASE" and statement[0]["amount"] == -5000
    trial = client.get("/ledger/trial-balance").json()
    assert trial["by_kind"]["OPERATOR_PAYABLE"] == 5000 and trial["accounts_total"] == 0
    [listed] = _overview(client, setup)["passes"]
    assert listed["id"] == body["id"] and listed["active"] is True


def test_buy_pass_idempotent(client, setup):
    k = key()
    first = _buy(client, setup, k=k)
    again = _buy(client, setup, k=k)
    assert again.status_code == 200 and again.json()["id"] == first.json()["id"]
    assert again.json()["replayed"] is True
    assert _transit(client, setup) == 5000
    other = make_route(client, setup["operator"], stages=("A", "B"), pass_price=3000)
    r = _buy(client, setup, route=other, k=k)
    assert r.status_code == 409 and r.json()["code"] == "IDEMPOTENCY_CONFLICT"


def test_buy_pass_refusals(client, setup):
    no_price = make_route(client, setup["operator"], stages=("A", "B"))
    r = _buy(client, setup, route=no_price)
    assert r.status_code == 409 and r.json()["code"] == "NO_PASS_PRICE"
    assert (
        _buy(client, setup, route={"id": "00000000-0000-0000-0000-000000000000"}).status_code == 404
    )
    inactive = make_route(client, setup["operator"], stages=("C", "D"), pass_price=2000)
    client.patch(f"/admin/routes/{inactive['id']}", json={"active": False})
    assert _buy(client, setup, route=inactive).status_code == 404

    assert _buy(client, setup).status_code == 201
    r = _buy(client, setup)
    assert r.status_code == 409 and r.json()["code"] == "PASS_ACTIVE"
    other = make_route(client, setup["operator"], stages=("E", "F"), pass_price=3000)
    assert _buy(client, setup, route=other).status_code == 201
    assert _transit(client, setup) == 2000


def test_buy_pass_insufficient_funds(client):
    setup = transit_setup(client, transit=4000)
    setup["headers"] = auth_headers(client, setup["guardian"])
    r = _buy(client, setup)
    assert r.status_code == 409 and r.json()["code"] == "INSUFFICIENT_FUNDS"
    assert _overview(client, setup)["passes"] == []


def test_pass_rides_are_free(client, setup):
    pass_ = _buy(client, setup).json()
    body = signed(
        client,
        setup["device"],
        "POST",
        "/terminal/daladala/lookup",
        json={"card_uid": setup["card_uid"], "boarding_seq": 1, "alighting_seq": 4},
    ).json()
    assert body["fare"] == 0 and body["pass_valid_to"] == pass_["valid_to"]

    entries_before = client.get("/ledger/trial-balance").json()
    r = ride(client, setup["device"], setup["card_uid"], 1, 4)
    assert r.status_code == 201, r.text
    assert (r.json()["fare"], r.json()["paid_with"]) == (0, "PASS")
    assert r.json()["pass_valid_to"] == pass_["valid_to"]
    assert r.json()["journal_entry_id"] is None
    assert r.json()["transit_balance_after"] == 5000
    assert client.get("/ledger/trial-balance").json() == entries_before
    assert _transit(client, setup) == 5000


def test_pass_covers_only_its_route(client, setup):
    _buy(client, setup)
    other = make_route(client, setup["operator"], stages=("Mbezi", "Kimara", "Ubungo"))
    device = register_vehicle_device(client, make_vehicle(client, setup["operator"], route=other))
    r = ride(client, device, setup["card_uid"], 1, 3)
    assert r.json()["fare"] == 300 and r.json()["paid_with"] == "FARE"


def test_pass_rides_count_rides_not_spend(client, setup, monkeypatch):
    _buy(client, setup)
    client.put(
        _url(setup["student"]["id"], "transit-caps"),
        json={"daily_ride_cap": 2, "daily_spend_cap": 100},
        headers=setup["headers"],
    )
    start = datetime.combine(_today(), time(7), tzinfo=DAR)
    for i in range(2):
        monkeypatch.setattr(service, "clock", lambda i=i: start + timedelta(minutes=5 * i))
        assert ride(client, setup["device"], setup["card_uid"]).status_code == 201
    monkeypatch.setattr(service, "clock", lambda: start + timedelta(minutes=10))
    r = ride(client, setup["device"], setup["card_uid"])
    assert r.status_code == 409 and r.json()["cap"] == "RIDES"


def test_pass_expires_after_seven_days(client, setup, monkeypatch):
    pass_ = _buy(client, setup).json()
    last = date.fromisoformat(pass_["valid_to"])
    monkeypatch.setattr(service, "clock", lambda: datetime.combine(last, time(18), tzinfo=DAR))
    assert ride(client, setup["device"], setup["card_uid"]).json()["fare"] == 0
    monkeypatch.setattr(
        service, "clock", lambda: datetime.combine(last + timedelta(days=1), time(7), tzinfo=DAR)
    )
    assert ride(client, setup["device"], setup["card_uid"]).json()["fare"] == 300


# ---------------------------------------------------------------- access


def test_unlinked_guardian_gets_404(client, setup):
    stranger = auth_headers(client, make_guardian(client))
    sid = setup["student"]["id"]
    assert client.get(_url(sid, "transit"), headers=stranger).status_code == 404
    r = client.put(
        _url(sid, "transit-caps"),
        json={"daily_ride_cap": 1, "daily_spend_cap": None},
        headers=stranger,
    )
    assert r.status_code == 404
    r = client.post(
        _url(sid, "passes"),
        json={"route_id": setup["route"]["id"]},
        headers={**stranger, "Idempotency-Key": key()},
    )
    assert r.status_code == 404


def test_no_token_is_401(client, setup):
    sid = setup["student"]["id"]
    assert client.get(_url(sid, "transit")).status_code == 401
    body = {"daily_ride_cap": 1, "daily_spend_cap": None}
    assert client.put(_url(sid, "transit-caps"), json=body).status_code == 401
    r = client.post(_url(sid, "passes"), json={"route_id": setup["route"]["id"]})
    assert r.status_code == 401
