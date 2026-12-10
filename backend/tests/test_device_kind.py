"""A device may call only the terminal routes of its own kind (004 research R3)."""

from tests.factories import make_canteen, make_school, register_device, signed, transit_setup


def test_daladala_device_is_refused_on_canteen_routes(client):
    setup = transit_setup(client)
    r = signed(client, setup["device"], "GET", "/terminal/canteen/menu")
    assert r.status_code == 401
    assert r.json()["code"] == "DEVICE_UNAUTHORISED"


def test_canteen_device_is_refused_on_daladala_routes(client):
    device = register_device(client, make_canteen(client, make_school(client)))
    r = signed(client, device, "GET", "/terminal/daladala/route")
    assert r.status_code == 401
    assert r.json()["code"] == "DEVICE_UNAUTHORISED"


def test_each_kind_works_on_its_own_routes(client):
    canteen_device = register_device(client, make_canteen(client, make_school(client)))
    assert signed(client, canteen_device, "GET", "/terminal/canteen/menu").status_code == 200
    setup = transit_setup(client)
    r = signed(client, setup["device"], "GET", "/terminal/daladala/route")
    assert r.status_code == 200, r.text
    assert r.json()["vehicle"]["plate"] == setup["vehicle"]["plate"]
