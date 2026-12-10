"""US3: canteen, sessions, menu, school limit and device life cycle."""

import uuid

import pytest
from sqlalchemy import select

from app.db import SessionLocal
from app.models import SaleItem
from tests.factories import (
    canteen_setup,
    make_canteen,
    make_item,
    make_school,
    make_session,
    register_device,
    sell,
    signed,
)


def _keys(value) -> set[str]:
    if isinstance(value, dict):
        return set(value) | set().union(*(_keys(v) for v in value.values()))
    if isinstance(value, list):
        return set().union(*(_keys(v) for v in value)) if value else set()
    return set()


# ---------------------------------------------------------------- canteens


def test_create_list_and_detail(client):
    school = make_school(client)
    canteen = make_canteen(client, school, "Mlimani Canteen")
    assert canteen["school_id"] == school["id"] and canteen["name"] == "Mlimani Canteen"
    make_canteen(client, make_school(client))  # another school's canteen

    listed = client.get("/admin/canteens", params={"school_id": school["id"]}).json()
    assert [c["id"] for c in listed] == [canteen["id"]]

    make_session(client, canteen, "LUNCH", "12:00", "14:00")
    make_item(client, canteen, "Peanut bar", 300, allergens=["PEANUT"])
    register_device(client, canteen)
    detail = client.get(f"/admin/canteens/{canteen['id']}").json()
    assert [s["code"] for s in detail["sessions"]] == ["LUNCH"]
    assert detail["sessions"][0]["start_time"] == "12:00"
    assert detail["items"][0]["allergens"] == ["PEANUT"]
    assert detail["devices"][0]["label"] == "Counter 1"
    assert "secret" not in _keys(detail)


def test_duplicate_canteen_name_in_a_school(client):
    school = make_school(client)
    make_canteen(client, school, "Main")
    r = client.post("/admin/canteens", json={"school_id": school["id"], "name": "Main"})
    assert r.status_code == 409 and r.json()["code"] == "DUPLICATE"
    make_canteen(client, make_school(client), "Main")  # fine at another school


def test_unknown_canteen_and_school(client):
    assert client.get(f"/admin/canteens/{uuid.uuid4()}").status_code == 404
    r = client.post("/admin/canteens", json={"school_id": str(uuid.uuid4()), "name": "X"})
    assert r.status_code == 404


# ---------------------------------------------------------------- sessions


def test_session_validation(client):
    canteen = make_canteen(client, make_school(client))
    url = f"/admin/canteens/{canteen['id']}/sessions"
    for body in (
        {"code": "lunch", "start_time": "12:00", "end_time": "14:00"},
        {"code": "L", "start_time": "12:00", "end_time": "14:00"},
        {"code": "LUNCH", "start_time": "14:00", "end_time": "12:00"},
        {"code": "LUNCH", "start_time": "12:00", "end_time": "12:00"},
    ):
        assert client.post(url, json=body).status_code == 422, body


def test_session_overlap_duplicate_patch_and_delete(client):
    canteen = make_canteen(client, make_school(client))
    url = f"/admin/canteens/{canteen['id']}/sessions"
    lunch = make_session(client, canteen, "LUNCH", "12:00", "14:00")
    breakfast = make_session(client, canteen, "BREAKFAST", "07:00", "09:00")

    r = client.post(url, json={"code": "BRUNCH", "start_time": "08:30", "end_time": "12:30"})
    assert r.status_code == 422 and r.json()["code"] == "SESSION_OVERLAP"
    r = client.post(url, json={"code": "LUNCH", "start_time": "15:00", "end_time": "16:00"})
    assert r.status_code == 409 and r.json()["code"] == "DUPLICATE"
    make_session(client, canteen, "TEA", "14:00", "15:00")  # touching is not overlapping

    r = client.patch(f"/admin/sessions/{lunch['id']}", json={"start_time": "11:30"})
    assert r.status_code == 200 and r.json()["start_time"] == "11:30"
    r = client.patch(f"/admin/sessions/{lunch['id']}", json={"end_time": "14:30"})
    assert r.status_code == 422 and r.json()["code"] == "SESSION_OVERLAP"
    r = client.patch(f"/admin/sessions/{breakfast['id']}", json={"end_time": "06:00"})
    assert r.status_code == 422

    assert client.delete(f"/admin/sessions/{breakfast['id']}").status_code == 204
    assert client.delete(f"/admin/sessions/{breakfast['id']}").status_code == 404
    codes = [s["code"] for s in client.get(f"/admin/canteens/{canteen['id']}").json()["sessions"]]
    assert codes == ["LUNCH", "TEA"]


# ---------------------------------------------------------------- items


@pytest.mark.parametrize(
    "body",
    [
        {"name": "X", "price": 0},
        {"name": "X", "price": -1},
        {"name": "X", "price": 10.5},
        {"name": "X", "price": "100"},
        {"name": "", "price": 100},
        {"name": "X", "price": 100, "allergens": ["GLUTEN"]},
        {"name": "X", "price": 100, "allergens": ["MILK", "MILK"]},
    ],
)
def test_item_validation(client, body):
    canteen = make_canteen(client, make_school(client))
    assert client.post(f"/admin/canteens/{canteen['id']}/items", json=body).status_code == 422


def test_deactivated_item_leaves_menu_but_past_sale_keeps_name(client):
    setup = canteen_setup(client)
    item = make_item(client, setup["canteen"], "Chapati", 300)
    sale = sell(client, setup["device"], setup["card_uid"], [(item, 1)]).json()

    r = client.patch(
        f"/admin/items/{item['id']}", json={"active": False, "name": "Chapati (old)", "price": 400}
    )
    assert r.status_code == 200
    assert r.json()["active"] is False and r.json()["price"] == 400

    menu = signed(client, setup["device"], "GET", "/terminal/canteen/menu").json()
    assert item["id"] not in {i["id"] for i in menu["items"]}
    with SessionLocal() as s:
        line = s.scalar(select(SaleItem).where(SaleItem.sale_id == uuid.UUID(sale["id"])))
    assert line.name == "Chapati" and line.unit_price == 300

    r = client.patch(f"/admin/items/{item['id']}", json={"allergens": ["EGG"], "active": True})
    assert r.json()["allergens"] == ["EGG"] and r.json()["active"] is True
    assert client.patch(f"/admin/items/{item['id']}", json={"price": 0}).status_code == 422
    assert client.patch(f"/admin/items/{uuid.uuid4()}", json={"active": False}).status_code == 404


# ---------------------------------------------------------------- devices


def test_device_secret_shown_once_and_revocation(client):
    setup = canteen_setup(client)
    r = client.post(f"/admin/canteens/{setup['canteen']['id']}/devices", json={"label": "Till 2"})
    assert r.status_code == 201
    assert len(r.json()["secret"]) == 64

    listed = client.get("/admin/devices", params={"canteen_id": setup["canteen"]["id"]}).json()
    assert {d["label"] for d in listed} == {"Counter 1", "Till 2"}
    assert "secret" not in _keys(listed)
    assert len(client.get("/admin/devices").json()) == 2

    assert signed(client, setup["device"], "GET", "/terminal/canteen/menu").status_code == 200
    revoked = client.post(f"/admin/devices/{setup['device']['id']}/revoke")
    assert revoked.status_code == 200 and revoked.json()["status"] == "REVOKED"
    assert revoked.json()["revoked_at"] is not None
    r = signed(client, setup["device"], "GET", "/terminal/canteen/menu")
    assert r.status_code == 401 and r.json()["code"] == "DEVICE_UNAUTHORISED"

    again = client.post(f"/admin/devices/{setup['device']['id']}/revoke")
    assert again.status_code == 200
    assert again.json()["revoked_at"] == revoked.json()["revoked_at"]  # idempotent
    assert client.post(f"/admin/devices/{uuid.uuid4()}/revoke").status_code == 404


def test_device_label_required(client):
    canteen = make_canteen(client, make_school(client))
    url = f"/admin/canteens/{canteen['id']}/devices"
    assert client.post(url, json={"label": ""}).status_code == 422
    assert client.post(f"/admin/canteens/{uuid.uuid4()}/devices", json={"label": "X"}).status_code == 404


# ---------------------------------------------------------------- school limit


def test_school_meal_limit(client):
    school = make_school(client)
    r = client.put(f"/schools/{school['id']}/meal-limit", json={"daily_meal_limit": 3000})
    assert r.status_code == 200 and r.json()["daily_meal_limit"] == 3000
    listed = {s["id"]: s for s in client.get("/schools").json()}
    assert listed[school["id"]]["daily_meal_limit"] == 3000
    r = client.put(f"/schools/{school['id']}/meal-limit", json={"daily_meal_limit": None})
    assert r.status_code == 200 and r.json()["daily_meal_limit"] is None
    for bad in (0, -5, 10.5):
        r = client.put(f"/schools/{school['id']}/meal-limit", json={"daily_meal_limit": bad})
        assert r.status_code == 422
    r = client.put(f"/schools/{uuid.uuid4()}/meal-limit", json={"daily_meal_limit": 1000})
    assert r.status_code == 404


def test_school_limit_applies_at_the_terminal(client):
    setup = canteen_setup(client)
    client.put(f"/schools/{setup['school']['id']}/meal-limit", json={"daily_meal_limit": 1000})
    item = make_item(client, setup["canteen"], "Combo", 1200)
    r = sell(client, setup["device"], setup["card_uid"], [(item, 1)])
    assert r.status_code == 409 and r.json()["code"] == "DAILY_LIMIT_EXCEEDED"


# ---------------------------------------------------------------- dev seed


def test_dev_seed(client):
    school = make_school(client)
    r = client.post("/dev/canteen/seed", json={"school_id": school["id"]})
    assert r.status_code == 201, r.text
    body = r.json()
    device = {"id": body["device"]["id"], "secret": body["secret"]}
    menu = signed(client, device, "GET", "/terminal/canteen/menu").json()
    assert menu["canteen"]["id"] == body["canteen"]["id"]
    assert [s["code"] for s in menu["sessions"]] == ["BREAKFAST", "LUNCH"]
    assert len(menu["items"]) == 4
    assert sum(1 for i in menu["items"] if i["is_meal"]) == 2

    # Seeding again reuses the canteen and adds a device.
    again = client.post("/dev/canteen/seed", json={"school_id": school["id"]}).json()
    assert again["canteen"]["id"] == body["canteen"]["id"]
    assert again["device"]["id"] != body["device"]["id"]
    detail = client.get(f"/admin/canteens/{body['canteen']['id']}").json()
    assert len(detail["items"]) == 4


def test_dev_seed_unavailable_outside_dev(client, monkeypatch):
    from app.config import settings

    monkeypatch.setattr(settings, "app_env", "production")
    r = client.post("/dev/canteen/seed", json={"school_id": str(uuid.uuid4())})
    assert r.status_code == 404
