"""005 US4: a negative pocket is shown as owed, blocks online spending and is repaid first."""

from datetime import datetime, timedelta

import pytest

from app.schemas.common import DAR
from tests.factories import (
    auth_headers,
    balances,
    canteen_setup,
    key,
    make_item,
    make_operator,
    make_route,
    make_vehicle,
    register_vehicle_device,
    ride,
    ride_tap,
    sale_tap,
    sell,
    sync,
    transfer,
)


def ago(minutes: int) -> datetime:
    return datetime.now(DAR) - timedelta(minutes=minutes)


@pytest.fixture
def owing(client):
    """Meals at -700 through an offline sale (default offline limit 2,000)."""
    s = canteen_setup(client, meals=800)
    plate = make_item(client, s["canteen"], "Plate", 1500)
    r = sync(client, s["device"], "canteen", [sale_tap(s["card_uid"], [(plate, 1)], 1)])
    assert r.json()["results"][0]["outcome"] == "POSTED", r.text
    s["plate"] = plate
    return s


def test_online_debits_are_refused(client, owing):
    juice = make_item(client, owing["canteen"], "Juice", 100)
    r = sell(client, owing["device"], owing["card_uid"], [(juice, 1)])
    assert r.status_code == 409 and r.json()["code"] == "INSUFFICIENT_FUNDS"
    r = transfer(client, owing["student"], 100)
    assert r.status_code == 409 and r.json()["code"] == "INSUFFICIENT_FUNDS"
    assert balances(client, owing["student"]["id"])["meals"] == -700


def test_negative_transit_refuses_online_ride_and_pass(client, owing):
    # Take Transit negative with an offline ride, then try online.
    operator = make_operator(client)
    route = make_route(client, operator, pass_price=1000)
    vehicle = make_vehicle(client, operator, route=route)
    device = register_vehicle_device(client, vehicle)
    r = sync(client, device, "daladala", [ride_tap(owing["card_uid"], route, 1, fare=300, tapped_at=ago(10))])
    assert r.json()["results"][0]["outcome"] == "POSTED", r.text
    assert balances(client, owing["student"]["id"])["transit"] == -300
    r = ride(client, device, owing["card_uid"], boarding=2, alighting=4)
    assert r.status_code == 409 and r.json()["code"] == "INSUFFICIENT_FUNDS"
    headers = {**auth_headers(client, owing["guardian"]), "Idempotency-Key": key()}
    r = client.post(f"/me/students/{owing['student']['id']}/passes",
                    json={"route_id": route["id"]}, headers=headers)
    assert r.status_code == 409 and r.json()["code"] == "INSUFFICIENT_FUNDS"


def test_top_up_repays_the_debt_first(client, owing):
    headers = auth_headers(client, owing["guardian"])
    r = client.post(
        "/me/topups",
        json={"student_id": owing["student"]["id"], "pocket": "MEALS", "amount": 2000,
              "payer_phone": "0712345678"},
        headers={**headers, "Idempotency-Key": key()},
    )
    assert r.status_code == 201, r.text
    r = client.post(f"/dev/topups/{r.json()['id']}/simulate", json={"outcome": "SUCCESS"})
    assert r.status_code == 200, r.text
    assert balances(client, owing["student"]["id"])["meals"] == 1300


def test_guardian_and_admin_see_negative(client, owing):
    headers = auth_headers(client, owing["guardian"])
    r = client.get(f"/me/students/{owing['student']['id']}", headers=headers)
    assert r.status_code == 200
    assert r.json()["balances"]["meals"] == -700
    assert balances(client, owing["student"]["id"])["meals"] == -700


def test_negative_balances_list(client, owing):
    other = canteen_setup(client, meals=100)
    plate = make_item(client, other["canteen"], "Plate", 1100)
    sync(client, other["device"], "canteen", [sale_tap(other["card_uid"], [(plate, 1)], 1)])

    r = client.get("/admin/students/negative-balances")
    assert r.status_code == 200, r.text
    rows = r.json()
    # Most owed first: -1,000 before -700.
    assert [row["student_id"] for row in rows] == [other["student"]["id"], owing["student"]["id"]]
    assert rows[1]["meals"] == -700 and rows[1]["transit"] == 0
    assert rows[1]["full_name"] == "Asha Juma"

    client.post(
        "/dev/credit",
        json={"student_id": owing["student"]["id"], "pocket": "MEALS", "amount": 700},
        headers={"Idempotency-Key": key()},
    )
    ids = [row["student_id"] for row in client.get("/admin/students/negative-balances").json()]
    assert ids == [other["student"]["id"]]
