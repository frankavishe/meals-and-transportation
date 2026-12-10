"""US5: admins list canteen sales and void mistakes through a ledger reversal."""

import uuid
from concurrent.futures import ThreadPoolExecutor
from datetime import timedelta
from threading import Barrier

from sqlalchemy import func, select, update

from app.db import SessionLocal
from app.ledger.errors import DomainError
from app.models import Device, JournalEntry, Sale
from app.services import canteen as service
from tests.factories import (
    balances,
    canteen_setup,
    key,
    make_canteen,
    make_item,
    register_device,
    sell,
)


def _void(client, sale_id, reason="Wrong item", k=None):
    return client.post(
        f"/admin/sales/{sale_id}/void", json={"reason": reason}, headers={"Idempotency-Key": k or key()}
    )


def _trial(client):
    return client.get("/ledger/trial-balance").json()


def _reversals() -> int:
    with SessionLocal() as s:
        return s.scalar(
            select(func.count()).select_from(JournalEntry).where(JournalEntry.entry_type == "REVERSAL")
        )


def test_list_filters_and_paging(client):
    setup = canteen_setup(client, meals=50_000)
    juice = make_item(client, setup["canteen"], "Juice", 500)
    ids = [sell(client, setup["device"], setup["card_uid"], [(juice, 1)]).json()["id"] for _ in range(3)]

    other_canteen = make_canteen(client, setup["school"])
    other_item = make_item(client, other_canteen, "Chips", 700)
    sell(client, register_device(client, other_canteen), setup["card_uid"], [(other_item, 1)])

    with SessionLocal() as s:  # one sale yesterday
        s.execute(
            update(Sale)
            .where(Sale.id == uuid.UUID(ids[0]))
            .values(created_at=Sale.created_at - timedelta(days=1))
        )
        s.commit()
    _void(client, ids[1])

    params = {"canteen_id": setup["canteen"]["id"]}
    page = client.get("/admin/sales", params=params).json()
    assert page["total"] == 3 and page["page"] == 1
    assert [s["id"] for s in page["items"]] == [ids[2], ids[1], ids[0]]  # newest first
    assert page["items"][0]["student_name"] == "Asha Juma"
    assert page["items"][0]["items"][0]["name"] == "Juice"

    assert client.get("/admin/sales").json()["total"] == 4
    voided = client.get("/admin/sales", params={**params, "status": "VOIDED"}).json()
    assert [s["id"] for s in voided["items"]] == [ids[1]]
    yesterday = page["items"][2]["created_at"][:10]
    by_day = client.get("/admin/sales", params={**params, "date": yesterday}).json()
    assert [s["id"] for s in by_day["items"]] == [ids[0]]
    paged = client.get("/admin/sales", params={**params, "page": 2, "page_size": 2}).json()
    assert [s["id"] for s in paged["items"]] == [ids[0]] and paged["total"] == 3
    assert client.get("/admin/sales", params={"status": "NOPE"}).status_code == 422


def test_void_restores_meals(client):
    setup = canteen_setup(client)
    lunch = make_item(client, setup["canteen"], "Pilau", 1500, is_meal=True)
    sale = sell(client, setup["device"], setup["card_uid"], [(lunch, 1)]).json()
    assert _trial(client)["by_kind"]["MERCHANT_PAYABLE"] == 1500

    k = key()
    r = _void(client, sale["id"], "Cashier picked the wrong item", k=k)
    assert r.status_code == 200, r.text
    body = r.json()
    assert body["status"] == "VOIDED" and body["replayed"] is False
    assert body["void_reason"] == "Cashier picked the wrong item"
    assert body["void_entry_id"] and body["voided_at"]
    assert balances(client, setup["student"]["id"])["meals"] == 5000

    line = client.get(
        f"/students/{setup['student']['id']}/statement", params={"pocket": "MEALS"}
    ).json()["items"][0]
    assert line["entry_type"] == "REVERSAL" and line["amount"] == 1500
    trial = _trial(client)
    assert trial["accounts_total"] == 0 and trial["by_kind"]["MERCHANT_PAYABLE"] == 0

    with SessionLocal() as s:
        entry = s.get(JournalEntry, uuid.UUID(body["void_entry_id"]))
        assert entry.idempotency_key == k
        assert str(entry.reverses_entry_id) == sale["journal_entry_id"]


def test_void_is_idempotent_by_key(client):
    setup = canteen_setup(client)
    juice = make_item(client, setup["canteen"], "Juice", 500)
    sale = sell(client, setup["device"], setup["card_uid"], [(juice, 1)]).json()
    k = key()
    first = _void(client, sale["id"], k=k)
    again = _void(client, sale["id"], k=k)
    assert first.status_code == 200 and again.status_code == 200
    assert again.json()["replayed"] is True
    assert again.json()["void_entry_id"] == first.json()["void_entry_id"]
    assert _reversals() == 1
    assert balances(client, setup["student"]["id"])["meals"] == 5000


def test_second_void_with_another_key_is_refused(client):
    setup = canteen_setup(client)
    juice = make_item(client, setup["canteen"], "Juice", 500)
    sale = sell(client, setup["device"], setup["card_uid"], [(juice, 1)]).json()
    assert _void(client, sale["id"]).status_code == 200
    r = _void(client, sale["id"])
    assert r.status_code == 409 and r.json()["code"] == "ALREADY_VOIDED"
    assert _reversals() == 1


def test_key_used_by_another_sales_void_conflicts(client):
    setup = canteen_setup(client)
    juice = make_item(client, setup["canteen"], "Juice", 500)
    a = sell(client, setup["device"], setup["card_uid"], [(juice, 1)]).json()
    b = sell(client, setup["device"], setup["card_uid"], [(juice, 1)]).json()
    k = key()
    assert _void(client, a["id"], k=k).status_code == 200
    r = _void(client, b["id"], k=k)
    assert r.status_code == 409 and r.json()["code"] == "IDEMPOTENCY_CONFLICT"
    assert client.get("/admin/sales", params={"status": "POSTED"}).json()["total"] == 1


def test_unknown_sale_and_bad_reason(client):
    assert _void(client, uuid.uuid4()).status_code == 404
    setup = canteen_setup(client)
    juice = make_item(client, setup["canteen"], "Juice", 500)
    sale = sell(client, setup["device"], setup["card_uid"], [(juice, 1)]).json()
    assert _void(client, sale["id"], reason="").status_code == 422
    assert _void(client, sale["id"], reason="   ").status_code == 422
    assert _void(client, sale["id"], reason="x" * 301).status_code == 422
    r = client.post(f"/admin/sales/{sale['id']}/void", json={"reason": "x"})
    assert r.status_code == 422  # Idempotency-Key required


def test_meal_allowed_again_after_void(client):
    setup = canteen_setup(client)
    lunch = make_item(client, setup["canteen"], "Pilau", 1500, is_meal=True)
    sale = sell(client, setup["device"], setup["card_uid"], [(lunch, 1)]).json()
    assert sell(client, setup["device"], setup["card_uid"], [(lunch, 1)]).status_code == 409
    _void(client, sale["id"])
    assert sell(client, setup["device"], setup["card_uid"], [(lunch, 1)]).status_code == 201


def _in_threads(*fns):
    barrier = Barrier(len(fns))

    def run(fn):
        barrier.wait()
        try:
            return fn()
        except DomainError as exc:
            return exc.code

    with ThreadPoolExecutor(len(fns)) as pool:
        return list(pool.map(run, fns))


def test_concurrent_voids_with_different_keys(client):
    setup = canteen_setup(client)
    juice = make_item(client, setup["canteen"], "Juice", 500)
    sale_id = uuid.UUID(sell(client, setup["device"], setup["card_uid"], [(juice, 1)]).json()["id"])

    def void():
        with SessionLocal() as s:
            sale, _ = service.void_sale(s, sale_id=sale_id, reason="race", key=key())
            return sale.status

    results = _in_threads(void, void)
    assert sorted(results) == ["ALREADY_VOIDED", "VOIDED"]
    assert _reversals() == 1
    assert balances(client, setup["student"]["id"])["meals"] == 5000
    assert _trial(client)["accounts_total"] == 0


def test_void_racing_a_new_sale_does_not_deadlock(client):
    setup = canteen_setup(client, meals=10_000)
    juice = make_item(client, setup["canteen"], "Juice", 500)
    sales = [
        uuid.UUID(sell(client, setup["device"], setup["card_uid"], [(juice, 1)]).json()["id"])
        for _ in range(3)
    ]

    def void(sale_id):
        def run():
            with SessionLocal() as s:
                return service.void_sale(s, sale_id=sale_id, reason="race", key=key())[0].status

        return run

    def buy(uid):
        def run():
            with SessionLocal() as s:
                device = s.get(Device, uuid.UUID(setup["device"]["id"]))
                sale, _ = service.charge(
                    s,
                    device=device,
                    card_uid=uid,
                    items=[(uuid.UUID(juice["id"]), 1)],
                    client_sale_id=uuid.uuid4(),
                )
                return sale.status

        return run

    results = _in_threads(
        void(sales[0]), buy(setup["card_uid"]), void(sales[1]), buy(setup["card_uid"]), void(sales[2])
    )
    assert results == ["VOIDED", "POSTED", "VOIDED", "POSTED", "VOIDED"]
    assert balances(client, setup["student"]["id"])["meals"] == 10_000 - 2 * 500
    trial = _trial(client)
    assert trial["accounts_total"] == 0 and trial["by_kind"]["MERCHANT_PAYABLE"] == 1000
