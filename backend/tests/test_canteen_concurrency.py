"""US2: the rules hold when terminals race (research R1: the student row lock serialises sales)."""

import uuid
from concurrent.futures import ThreadPoolExecutor
from threading import Barrier

from sqlalchemy import func, select, update

from app.db import SessionLocal
from app.ledger.errors import DomainError
from app.models import Device, JournalEntry, School
from app.services import canteen as service
from tests.factories import balances, canteen_setup, make_item, register_device


def _race(calls):
    """Run each (device_id, uid, items, client_sale_id) at the same instant."""
    barrier = Barrier(len(calls))

    def run(call):
        device_id, uid, items, client_sale_id = call
        with SessionLocal() as s:
            device = s.get(Device, uuid.UUID(device_id))
            barrier.wait()
            try:
                sale, _ = service.charge(
                    s,
                    device=device,
                    card_uid=uid,
                    items=[(uuid.UUID(item["id"]), qty) for item, qty in items],
                    client_sale_id=client_sale_id or uuid.uuid4(),
                )
                return "OK", sale.id
            except DomainError as exc:
                return exc.code, None

    with ThreadPoolExecutor(len(calls)) as pool:
        return list(pool.map(run, calls))


def _consistent(client, student_id):
    assert client.get("/ledger/trial-balance").json()["accounts_total"] == 0
    assert balances(client, student_id)["meals"] >= 0


def test_two_devices_one_meal(client):
    setup = canteen_setup(client)
    lunch = make_item(client, setup["canteen"], "Pilau", 1500, is_meal=True)
    other = register_device(client, setup["canteen"], "Counter 2")
    results = _race(
        [
            (setup["device"]["id"], setup["card_uid"], [(lunch, 1)], None),
            (other["id"], setup["card_uid"], [(lunch, 1)], None),
        ]
    )
    assert sorted(code for code, _ in results) == ["MEAL_ALREADY_TAKEN", "OK"]
    assert balances(client, setup["student"]["id"])["meals"] == 3500
    _consistent(client, setup["student"]["id"])


def test_daily_limit_under_race(client):
    setup = canteen_setup(client)
    with SessionLocal() as s:
        s.execute(
            update(School)
            .where(School.id == uuid.UUID(setup["school"]["id"]))
            .values(daily_meal_limit=1000)
        )
        s.commit()
    snack = make_item(client, setup["canteen"], "Chips", 600)
    other = register_device(client, setup["canteen"], "Counter 2")
    results = _race(
        [
            (setup["device"]["id"], setup["card_uid"], [(snack, 1)], None),
            (other["id"], setup["card_uid"], [(snack, 1)], None),
        ]
    )
    assert sorted(code for code, _ in results) == ["DAILY_LIMIT_EXCEEDED", "OK"]
    _consistent(client, setup["student"]["id"])


def test_overdraw_under_race(client):
    setup = canteen_setup(client, meals=1000)
    snack = make_item(client, setup["canteen"], "Chips", 600)
    other = register_device(client, setup["canteen"], "Counter 2")
    results = _race(
        [
            (setup["device"]["id"], setup["card_uid"], [(snack, 1)], None),
            (other["id"], setup["card_uid"], [(snack, 1)], None),
        ]
    )
    assert sorted(code for code, _ in results) == ["INSUFFICIENT_FUNDS", "OK"]
    assert balances(client, setup["student"]["id"])["meals"] == 400
    _consistent(client, setup["student"]["id"])


def test_same_client_sale_id_concurrently_charges_once(client):
    setup = canteen_setup(client)
    snack = make_item(client, setup["canteen"], "Chips", 600)
    sale_id = uuid.uuid4()
    calls = [(setup["device"]["id"], setup["card_uid"], [(snack, 1)], sale_id)] * 6
    results = _race(calls)
    assert {code for code, _ in results} == {"OK"}
    assert len({sid for _, sid in results}) == 1
    assert balances(client, setup["student"]["id"])["meals"] == 4400
    with SessionLocal() as s:
        count = s.scalar(
            select(func.count())
            .select_from(JournalEntry)
            .where(JournalEntry.entry_type == "MEAL_PURCHASE")
        )
    assert count == 1
    _consistent(client, setup["student"]["id"])
