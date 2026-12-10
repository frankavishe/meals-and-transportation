"""US3: operators, conductors, vehicles, routes, fares and conductor terminals."""

import pytest

from tests.factories import (
    fare_body,
    make_conductor,
    make_operator,
    make_route,
    make_vehicle,
    register_vehicle_device,
    ride,
    signed,
    transit_setup,
)


def _route_body(code="R-1", stages=("A", "B", "C"), fare=None, pass_price=None):
    body = {
        "latra_code": code,
        "origin": stages[0] if stages else "A",
        "destination": stages[-1] if stages else "C",
        "stages": list(stages),
        "pass_price": pass_price,
    }
    if fare is not None:
        body["fare"] = fare
    return body


def _keys(value) -> set:
    if isinstance(value, dict):
        return set(value) | set().union(*(_keys(v) for v in value.values()))
    if isinstance(value, list):
        return set().union(*(_keys(v) for v in value)) if value else set()
    return set()


# ---------------------------------------------------------------- operators and conductors


def test_operator_create_list_detail(client):
    op = make_operator(client, "Kimara Posta SACCO")
    assert op["kind"] == "SACCO"
    make_operator(client, "Mzee Ali", kind="OWNER")
    names = [o["name"] for o in client.get("/admin/operators").json()]
    assert names == sorted(names) and "Mzee Ali" in names
    detail = client.get(f"/admin/operators/{op['id']}").json()
    assert detail["vehicles"] == [] and detail["routes"] == [] and detail["devices"] == []


def test_operator_validation(client):
    make_operator(client, "Same Name")
    r = client.post("/admin/operators", json={"name": "Same Name", "kind": "SACCO"})
    assert r.status_code == 409 and r.json()["code"] == "DUPLICATE"
    assert client.post("/admin/operators", json={"name": "X", "kind": "BUS"}).status_code == 422
    assert client.post("/admin/operators", json={"name": " ", "kind": "OWNER"}).status_code == 422
    assert client.get("/admin/operators/00000000-0000-0000-0000-000000000000").status_code == 404


def test_conductors(client):
    op = make_operator(client)
    c = make_conductor(client, op, phone="0712000111")
    assert c["phone"] == "+255712000111" and c["operator_id"] == op["id"]
    r = client.post(
        f"/admin/operators/{op['id']}/conductors", json={"name": "Two", "phone": "+255712000111"}
    )
    assert r.status_code == 409
    r = client.post(f"/admin/operators/{op['id']}/conductors", json={"name": "Bad", "phone": "12"})
    assert r.status_code == 422
    other = make_operator(client)
    assert make_conductor(client, other, phone="0712000111")["operator_id"] == other["id"]


# ---------------------------------------------------------------- vehicles


def test_plates(client):
    op = make_operator(client)
    assert make_vehicle(client, op, plate="t 123 abc")["plate"] == "T123ABC"
    for bad in ("T1", "T-123", "T123ABCDEFGH"):
        r = client.post(f"/admin/operators/{op['id']}/vehicles", json={"plate": bad})
        assert r.status_code == 422, bad
    r = client.post(f"/admin/operators/{op['id']}/vehicles", json={"plate": "T123ABC"})
    assert r.status_code == 409 and r.json()["code"] == "DUPLICATE"


def test_vehicle_assignment_rules(client):
    op = make_operator(client)
    other = make_operator(client)
    route = make_route(client, op)
    foreign_route = make_route(client, other)
    conductor = make_conductor(client, op)
    foreign_conductor = make_conductor(client, other)
    vehicle = make_vehicle(client, op, route=route, conductor=conductor)
    assert vehicle["route_id"] == route["id"] and vehicle["conductor_id"] == conductor["id"]

    patch = f"/admin/vehicles/{vehicle['id']}"
    assert client.patch(patch, json={"route_id": foreign_route["id"]}).status_code == 422
    assert client.patch(patch, json={"conductor_id": foreign_conductor["id"]}).status_code == 422
    second = make_vehicle(client, op)
    r = client.patch(f"/admin/vehicles/{second['id']}", json={"conductor_id": conductor["id"]})
    assert r.status_code == 409 and r.json()["code"] == "DUPLICATE"
    # unassign and deactivate
    r = client.patch(patch, json={"route_id": None, "conductor_id": None, "active": False})
    assert r.status_code == 200
    assert r.json()["route_id"] is None and r.json()["conductor_id"] is None
    assert r.json()["active"] is False


# ---------------------------------------------------------------- routes and fares


def test_route_create_and_get(client):
    op = make_operator(client)
    route = make_route(client, op, code="r-101", pass_price=5000)
    assert route["latra_code"] == "R-101" and route["fare_kind"] == "STAGE"
    assert [s["name"] for s in route["stages"]] == ["Kimara", "Ubungo", "Magomeni", "Posta"]
    assert [s["seq"] for s in route["stages"]] == [1, 2, 3, 4]
    assert route["bands"] == [
        {"stages": 1, "adult_fare": 400, "student_fare": 200},
        {"stages": 2, "adult_fare": 600, "student_fare": 300},
        {"stages": 3, "adult_fare": 800, "student_fare": 400},
    ]
    assert route["pass_price"] == 5000 and route["active"] is True
    assert client.get(f"/admin/routes/{route['id']}").json() == route
    detail = client.get(f"/admin/operators/{op['id']}").json()
    assert [r["latra_code"] for r in detail["routes"]] == ["R-101"]


def _bands(*rows):
    return fare_body("STAGE", rows)


@pytest.mark.parametrize(
    "body",
    [
        _route_body(stages=("A",)),
        _route_body(stages=tuple(f"S{i}" for i in range(41))),
        _route_body(stages=("A", "B", "a")),
        _route_body(fare=_bands((1, 400, 200), (3, 800, 400))),
        _route_body(fare=fare_body("FLAT", ((1, 400, 200), (2, 500, 300)))),
        _route_body(fare=_bands((1, 0, 0))),
        _route_body(fare=_bands((1, -1, -1))),
        _route_body(fare=_bands((1, 10.5, 5))),
        _route_body(fare=_bands((1, 300, 400))),
        _route_body(code="R 1"),
        _route_body(pass_price=0),
    ],
)
def test_route_validation(client, body):
    op = make_operator(client)
    r = client.post(f"/admin/operators/{op['id']}/routes", json=body)
    assert r.status_code == 422, r.text


def test_route_code_unique_per_operator(client):
    op = make_operator(client)
    make_route(client, op, code="R-7")
    r = client.post(f"/admin/operators/{op['id']}/routes", json=_route_body(code="R-7"))
    assert r.status_code == 409 and r.json()["code"] == "DUPLICATE"
    assert make_route(client, make_operator(client), code="R-7")["latra_code"] == "R-7"


def test_put_stages_fare_pass_price_and_patch(client):
    route = make_route(client, make_operator(client))
    base = f"/admin/routes/{route['id']}"
    r = client.put(f"{base}/stages", json={"stages": ["Kimara", "Ubungo", "Posta"]})
    assert r.status_code == 200 and [s["name"] for s in r.json()["stages"]] == [
        "Kimara", "Ubungo", "Posta"
    ]
    r = client.put(f"{base}/fare", json=fare_body("FLAT", ((1, 500, 200),)))
    assert r.status_code == 200
    assert r.json()["fare_kind"] == "FLAT" and len(r.json()["bands"]) == 1
    assert client.put(f"{base}/fare", json=_bands((2, 400, 200))).status_code == 422
    assert client.put(f"{base}/pass-price", json={"pass_price": 4000}).json()["pass_price"] == 4000
    assert client.put(f"{base}/pass-price", json={"pass_price": None}).json()["pass_price"] is None
    assert client.put(f"{base}/pass-price", json={"pass_price": 0}).status_code == 422
    assert client.patch(base, json={"active": False}).json()["active"] is False
    assert client.put(f"{base}/stages", json={"stages": ["Only"]}).status_code == 422


# ---------------------------------------------------------------- terminals


def test_device_register_list_and_revoke(client):
    setup = transit_setup(client)
    detail = client.get(f"/admin/operators/{setup['operator']['id']}").json()
    assert [d["id"] for d in detail["devices"]] == [setup["device"]["id"]]
    assert detail["devices"][0]["kind"] == "DALADALA"
    assert detail["devices"][0]["vehicle_id"] == setup["vehicle"]["id"]
    listed = client.get("/admin/devices", params={"kind": "DALADALA"}).json()
    assert [d["id"] for d in listed] == [setup["device"]["id"]]
    assert client.get("/admin/devices", params={"kind": "CANTEEN"}).json() == []
    assert "secret" not in _keys(detail) and "secret" not in _keys(listed)

    assert client.post(f"/admin/devices/{setup['device']['id']}/revoke").status_code == 200
    r = signed(client, setup["device"], "GET", "/terminal/daladala/route")
    assert r.status_code == 401 and r.json()["code"] == "DEVICE_UNAUTHORISED"


def test_fare_change_applies_to_next_ride_only(client):
    setup = transit_setup(client)
    first = ride(client, setup["device"], setup["card_uid"], 1, 3)
    assert first.json()["fare"] == 300
    r = client.put(
        f"/admin/routes/{setup['route']['id']}/fare",
        json=fare_body("STAGE", ((1, 400, 250), (2, 700, 350))),
    )
    assert r.status_code == 200
    other = register_vehicle_device(
        client, make_vehicle(client, setup["operator"], route=setup["route"])
    )
    assert ride(client, other, setup["card_uid"], 1, 3).json()["fare"] == 350
    rides = client.get("/admin/rides").json()["items"]
    assert sorted(x["fare"] for x in rides) == [300, 350]


def test_moving_a_vehicle_changes_the_terminal_route(client):
    setup = transit_setup(client)
    new_route = make_route(client, setup["operator"], stages=("Mbezi", "Kimara", "Ubungo"))
    client.patch(f"/admin/vehicles/{setup['vehicle']['id']}", json={"route_id": new_route["id"]})
    view = signed(client, setup["device"], "GET", "/terminal/daladala/route").json()
    assert view["route"]["id"] == new_route["id"]
    assert [s["name"] for s in view["route"]["stages"]] == ["Mbezi", "Kimara", "Ubungo"]


# ---------------------------------------------------------------- dev seed


def test_dev_seed(client):
    r = client.post("/dev/daladala/seed")
    assert r.status_code == 201, r.text
    body = r.json()
    assert body["vehicle"]["plate"] == "T123ABC" and body["route"]["latra_code"] == "R-101"
    assert body["route"]["pass_price"] == 5000
    device = {"id": body["device"]["id"], "secret": body["secret"]}
    view = signed(client, device, "GET", "/terminal/daladala/route").json()
    assert view["conductor"] == {"name": "Juma"}
    assert [b["student_fare"] for b in view["route"]["bands"]] == [200, 300, 400]
    again = client.post("/dev/daladala/seed").json()
    assert again["operator"]["id"] == body["operator"]["id"]
    assert again["device"]["id"] != body["device"]["id"]


def test_dev_seed_unavailable_outside_dev(client, monkeypatch):
    from app.config import settings

    monkeypatch.setattr(settings, "app_env", "production")
    assert client.post("/dev/daladala/seed").status_code == 404
