"""US1: the terminal menu and the privacy-minimal card lookup (research R9)."""

import uuid

from app.db import SessionLocal
from app.models import MenuItem
from tests.factories import (
    canteen_setup,
    issue_card,
    make_item,
    make_school,
    make_student,
    sell,
    signed,
)

LOOKUP = "/terminal/canteen/lookup"
MENU = "/terminal/canteen/menu"


def _keys(value) -> set[str]:
    """Every key anywhere in a JSON document."""
    if isinstance(value, dict):
        return set(value) | set().union(*(_keys(v) for v in value.values()))
    if isinstance(value, list):
        return set().union(*(_keys(v) for v in value)) if value else set()
    return set()


def test_menu_lists_active_items_without_allergens(client):
    setup = canteen_setup(client)
    lunch = make_item(client, setup["canteen"], "Wali maharage", 1500, is_meal=True)
    snack = make_item(client, setup["canteen"], "Peanut bar", 300, allergens=["PEANUT"])
    gone = make_item(client, setup["canteen"], "Old item", 100)
    with SessionLocal() as s:
        s.get(MenuItem, uuid.UUID(gone["id"])).active = False
        s.commit()

    r = signed(client, setup["device"], "GET", MENU)
    assert r.status_code == 200, r.text
    menu = r.json()
    assert menu["canteen"] == {"id": setup["canteen"]["id"], "name": setup["canteen"]["name"]}
    assert menu["device"] == {"id": setup["device"]["id"], "label": "Counter 1"}
    assert menu["current_session"]["code"] == "ALLDAY"
    assert menu["current_session"]["start_time"] == "00:00"
    assert [s["code"] for s in menu["sessions"]] == ["ALLDAY"]
    assert {i["id"] for i in menu["items"]} == {lunch["id"], snack["id"]}
    assert set(menu["items"][0]) == {"id", "name", "price", "is_meal"}
    assert "allergens" not in _keys(menu)
    assert menu["server_time"].endswith("+03:00")


def test_lookup_returns_only_what_the_cashier_needs(client):
    setup = canteen_setup(client)
    r = signed(client, setup["device"], "POST", LOOKUP, json={"card_uid": setup["card_uid"]})
    assert r.status_code == 200, r.text
    body = r.json()
    assert body == {
        "first_name": "Asha",
        "class_name": "Std 5",
        "meals_balance": 5000,
        "daily_limit": None,
        "spent_today": 0,
        "remaining_today": None,
        "current_session": "ALLDAY",
        "meal_taken_this_session": False,
    }
    for forbidden in ("allergens", "full_name", "guardians", "transit", "phone", "student_id"):
        assert forbidden not in _keys(body)


def test_lookup_after_a_meal(client):
    setup = canteen_setup(client)
    lunch = make_item(client, setup["canteen"], "Pilau", 1500, is_meal=True)
    assert sell(client, setup["device"], setup["card_uid"], [(lunch, 1)]).status_code == 201
    body = signed(
        client, setup["device"], "POST", LOOKUP, json={"card_uid": setup["card_uid"]}
    ).json()
    assert body["meals_balance"] == 3500 and body["spent_today"] == 1500
    assert body["meal_taken_this_session"] is True


def test_lookup_uses_the_same_card_refusals(client):
    setup = canteen_setup(client)

    r = signed(client, setup["device"], "POST", LOOKUP, json={"card_uid": "DEADBEEF00"})
    assert r.status_code == 404 and r.json()["code"] == "CARD_UNKNOWN"

    outsider = make_student(client, school=make_school(client))
    uid = issue_card(client, outsider)
    r = signed(client, setup["device"], "POST", LOOKUP, json={"card_uid": uid})
    assert r.status_code == 403 and r.json()["code"] == "WRONG_SCHOOL"

    card_id = client.get(f"/cards/{setup['card_uid']}").json()["id"]
    client.post(f"/cards/{card_id}/block")
    r = signed(client, setup["device"], "POST", LOOKUP, json={"card_uid": setup["card_uid"]})
    assert r.status_code == 409 and r.json()["code"] == "CARD_BLOCKED"

    r = signed(client, setup["device"], "POST", LOOKUP, json={"card_uid": "xyz"})
    assert r.status_code == 422
