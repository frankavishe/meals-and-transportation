"""US1: a signed terminal charges the Meals pocket for chosen items exactly once."""

import uuid

from sqlalchemy import func, select

from app.db import SessionLocal
from app.models import Sale
from tests.factories import (
    balances,
    canteen_setup,
    dev_credit,
    issue_card,
    key,
    make_canteen,
    make_item,
    make_school,
    make_student,
    register_device,
    sell,
    signed,
)

SALES = "/terminal/canteen/sales"


def _sales() -> int:
    with SessionLocal() as s:
        return s.scalar(select(func.count()).select_from(Sale))


def _trial(client) -> int:
    return client.get("/ledger/trial-balance").json()["accounts_total"]


def test_happy_sale(client):
    setup = canteen_setup(client)
    lunch = make_item(client, setup["canteen"], "Wali maharage", 1500, is_meal=True)
    k = key()
    r = sell(client, setup["device"], setup["card_uid"], [(lunch, 1)], k=k)
    assert r.status_code == 201, r.text
    sale = r.json()
    assert sale["status"] == "POSTED" and sale["replayed"] is False
    assert sale["client_sale_id"] == k
    assert sale["total"] == 1500 and sale["meals_balance_after"] == 3500
    assert sale["first_name"] == "Asha" and sale["session_code"] == "ALLDAY"
    assert sale["device_id"] == setup["device"]["id"] and sale["device_label"] == "Counter 1"
    assert sale["canteen_id"] == setup["canteen"]["id"]
    assert sale["items"] == [
        {
            "menu_item_id": lunch["id"],
            "name": "Wali maharage",
            "unit_price": 1500,
            "is_meal": True,
            "qty": 1,
        }
    ]
    assert sale["void_entry_id"] is None and sale["voided_at"] is None

    assert balances(client, setup["student"]["id"]) == {"meals": 3500, "transit": 0}
    line = client.get(
        f"/students/{setup['student']['id']}/statement", params={"pocket": "MEALS"}
    ).json()["items"][0]
    assert line["entry_type"] == "MEAL_PURCHASE" and line["amount"] == -1500
    assert line["description"] == f"Canteen: {setup['canteen']['name']}"
    trial = client.get("/ledger/trial-balance").json()
    assert trial["accounts_total"] == 0
    assert trial["by_kind"]["MERCHANT_PAYABLE"] == 1500


def test_quantities_add_up(client):
    setup = canteen_setup(client)
    juice = make_item(client, setup["canteen"], "Juice", 500)
    bun = make_item(client, setup["canteen"], "Maandazi", 200)
    r = sell(client, setup["device"], setup["card_uid"], [(juice, 2), (bun, 3)])
    assert r.status_code == 201, r.text
    assert r.json()["total"] == 1600 and r.json()["meals_balance_after"] == 3400


def test_uid_with_colons_and_lowercase(client):
    setup = canteen_setup(client)
    item = make_item(client, setup["canteen"], "Juice", 500)
    uid = ":".join(setup["card_uid"][i : i + 2] for i in range(0, len(setup["card_uid"]), 2))
    r = sell(client, setup["device"], uid.lower(), [(item, 1)])
    assert r.status_code == 201, r.text


def test_insufficient_funds(client):
    setup = canteen_setup(client, meals=1000)
    lunch = make_item(client, setup["canteen"], "Pilau", 1500, is_meal=True)
    r = sell(client, setup["device"], setup["card_uid"], [(lunch, 1)])
    assert r.status_code == 409 and r.json()["code"] == "INSUFFICIENT_FUNDS"
    assert _sales() == 0
    assert balances(client, setup["student"]["id"])["meals"] == 1000


def test_unknown_card(client):
    setup = canteen_setup(client)
    item = make_item(client, setup["canteen"], "Juice", 500)
    r = sell(client, setup["device"], "DEADBEEF00", [(item, 1)])
    assert r.status_code == 404 and r.json()["code"] == "CARD_UNKNOWN"


def test_blocked_card(client):
    setup = canteen_setup(client)
    item = make_item(client, setup["canteen"], "Juice", 500)
    card_id = client.get(f"/cards/{setup['card_uid']}").json()["id"]
    assert client.post(f"/cards/{card_id}/block").status_code == 200
    r = sell(client, setup["device"], setup["card_uid"], [(item, 1)])
    assert r.status_code == 409 and r.json()["code"] == "CARD_BLOCKED"


def test_replaced_card_is_refused_new_card_works(client):
    setup = canteen_setup(client)
    item = make_item(client, setup["canteen"], "Juice", 500)
    card_id = client.get(f"/cards/{setup['card_uid']}").json()["id"]
    r = client.post(f"/cards/{card_id}/replace", json={"new_nfc_uid": "AABBCCDD99"})
    assert r.status_code == 201, r.text
    r = sell(client, setup["device"], setup["card_uid"], [(item, 1)])
    assert r.status_code == 409 and r.json()["code"] == "CARD_BLOCKED"
    assert sell(client, setup["device"], "AABBCCDD99", [(item, 1)]).status_code == 201


def test_student_of_another_school(client):
    setup = canteen_setup(client)
    item = make_item(client, setup["canteen"], "Juice", 500)
    outsider = make_student(client, school=make_school(client))
    dev_credit(client, outsider["id"], 5000)
    uid = issue_card(client, outsider)
    r = sell(client, setup["device"], uid, [(item, 1)])
    assert r.status_code == 403 and r.json()["code"] == "WRONG_SCHOOL"
    assert balances(client, outsider["id"])["meals"] == 5000


def test_inactive_item_is_unavailable(client):
    setup = canteen_setup(client)
    item = make_item(client, setup["canteen"], "Juice", 500)
    from app.models import MenuItem

    with SessionLocal() as s:
        s.get(MenuItem, uuid.UUID(item["id"])).active = False
        s.commit()
    r = sell(client, setup["device"], setup["card_uid"], [(item, 1)])
    assert r.status_code == 409
    assert r.json()["code"] == "ITEM_UNAVAILABLE" and r.json()["menu_item_id"] == item["id"]


def test_item_of_another_canteen_is_unavailable(client):
    setup = canteen_setup(client)
    other = make_canteen(client, setup["school"])
    foreign = make_item(client, other, "Chips", 1000)
    r = sell(client, setup["device"], setup["card_uid"], [(foreign, 1)])
    assert r.status_code == 409
    assert r.json()["code"] == "ITEM_UNAVAILABLE" and r.json()["menu_item_id"] == foreign["id"]
    r = sell(client, setup["device"], setup["card_uid"], [({"id": str(uuid.uuid4())}, 1)])
    assert r.status_code == 409 and r.json()["code"] == "ITEM_UNAVAILABLE"


def test_replay_same_key_same_body(client):
    setup = canteen_setup(client)
    item = make_item(client, setup["canteen"], "Juice", 500)
    k = key()
    first = sell(client, setup["device"], setup["card_uid"], [(item, 1)], k=k)
    again = sell(client, setup["device"], setup["card_uid"], [(item, 1)], k=k)
    assert first.status_code == 201 and again.status_code == 200
    assert again.json()["replayed"] is True and again.json()["id"] == first.json()["id"]
    assert balances(client, setup["student"]["id"])["meals"] == 4500
    assert _sales() == 1


def test_same_key_different_body_conflicts(client):
    setup = canteen_setup(client)
    item = make_item(client, setup["canteen"], "Juice", 500)
    k = key()
    assert sell(client, setup["device"], setup["card_uid"], [(item, 1)], k=k).status_code == 201
    r = sell(client, setup["device"], setup["card_uid"], [(item, 2)], k=k)
    assert r.status_code == 409 and r.json()["code"] == "IDEMPOTENCY_CONFLICT"
    assert balances(client, setup["student"]["id"])["meals"] == 4500


def test_same_client_sale_id_on_two_devices_is_two_sales(client):
    setup = canteen_setup(client)
    item = make_item(client, setup["canteen"], "Juice", 500)
    second = register_device(client, setup["canteen"], "Counter 2")
    k = key()
    a = sell(client, setup["device"], setup["card_uid"], [(item, 1)], k=k)
    b = sell(client, second, setup["card_uid"], [(item, 1)], k=k)
    assert a.status_code == 201 and b.status_code == 201
    assert a.json()["id"] != b.json()["id"]
    assert balances(client, setup["student"]["id"])["meals"] == 4000


def test_idempotency_key_required_and_must_be_uuid(client):
    setup = canteen_setup(client)
    item = make_item(client, setup["canteen"], "Juice", 500)
    body = {"card_uid": setup["card_uid"], "items": [{"menu_item_id": item["id"], "qty": 1}]}
    r = signed(client, setup["device"], "POST", SALES, json=body)
    assert r.status_code == 422
    r = signed(client, setup["device"], "POST", SALES, json=body, headers={"Idempotency-Key": "x"})
    assert r.status_code == 422
    assert _sales() == 0


def test_bad_carts_are_422(client):
    setup = canteen_setup(client)
    item = make_item(client, setup["canteen"], "Juice", 500)
    line = {"menu_item_id": item["id"], "qty": 1}
    for items in ([], [{**line, "qty": 0}], [{**line, "qty": 21}], [line, line]):
        body = {"card_uid": setup["card_uid"], "items": items}
        r = signed(
            client, setup["device"], "POST", SALES, json=body, headers={"Idempotency-Key": key()}
        )
        assert r.status_code == 422, items
    assert _sales() == 0


def test_tampered_post_body_is_refused(client):
    setup = canteen_setup(client)
    item = make_item(client, setup["canteen"], "Juice", 500)
    body = {"card_uid": setup["card_uid"], "items": [{"menu_item_id": item["id"], "qty": 1}]}
    forged = {**body, "items": [{"menu_item_id": item["id"], "qty": 9}]}
    r = signed(
        client,
        setup["device"],
        "POST",
        SALES,
        json=body,
        headers={"Idempotency-Key": key()},
        sign_body=str(forged).encode(),
    )
    assert r.status_code == 401 and r.json()["code"] == "DEVICE_UNAUTHORISED"
    assert _sales() == 0


def test_transit_is_untouched_and_trial_balance_zero(client):
    setup = canteen_setup(client)
    dev_credit(client, setup["student"]["id"], 3000, pocket="TRANSIT")
    item = make_item(client, setup["canteen"], "Juice", 500)
    assert sell(client, setup["device"], setup["card_uid"], [(item, 1)]).status_code == 201
    assert balances(client, setup["student"]["id"]) == {"meals": 4500, "transit": 3000}
    assert _trial(client) == 0
