"""US2 / SC-004: simultaneous debits never overdraw a pocket."""

import uuid
from concurrent.futures import ThreadPoolExecutor

from app.db import SessionLocal
from app.ledger import service
from app.ledger.errors import DomainError
from tests.factories import make_student


def test_parallel_transfers_never_overdraw(client):
    student = make_student(client)
    sid = uuid.UUID(student["id"])
    gid = uuid.UUID(student["guardians"][0]["id"])
    with SessionLocal() as db:
        service.dev_credit(db, key="seed", student_id=sid, pocket="MEALS", amount=20_000)

    def debit(i: int) -> bool:
        with SessionLocal() as db:
            try:
                service.transfer_between_pockets(
                    db, key=f"t-{i}", student_id=sid, from_pocket="MEALS", to_pocket="TRANSIT",
                    amount=1_000, guardian_id=gid, guardian_authorised=True,
                )
                return True
            except DomainError as e:
                assert e.code == "INSUFFICIENT_FUNDS"
                return False

    with ThreadPoolExecutor(max_workers=16) as pool:
        results = list(pool.map(debit, range(50)))

    assert sum(results) == 20
    with SessionLocal() as db:
        assert service.balances(db, sid) == {"meals": 0, "transit": 20_000}
        assert service.trial_balance(db)["accounts_total"] == 0


def test_parallel_replays_of_one_key_post_once(client):
    student = make_student(client)
    sid = uuid.UUID(student["id"])

    def credit(_: int):
        with SessionLocal() as db:
            entry, _replayed = service.dev_credit(
                db, key="same-key", student_id=sid, pocket="MEALS", amount=5_000
            )
            return entry.id

    with ThreadPoolExecutor(max_workers=10) as pool:
        ids = set(pool.map(credit, range(10)))

    assert len(ids) == 1
    with SessionLocal() as db:
        assert service.balances(db, sid)["meals"] == 5_000
