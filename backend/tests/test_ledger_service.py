"""US2: money moves safely through the ledger (service level)."""

import uuid

import pytest
from sqlalchemy import func, select

from app.ledger import service
from app.ledger.errors import DomainError
from app.models import Posting
from tests.factories import make_student


@pytest.fixture
def student(client):
    return make_student(client)


def _sid(student) -> uuid.UUID:
    return uuid.UUID(student["id"])


def _count_postings(db) -> int:
    return db.scalar(select(func.count()).select_from(Posting))


def test_dev_credit_posts_balanced_entry(db, student):
    entry, replayed = service.dev_credit(
        db, key="k1", student_id=_sid(student), pocket="MEALS", amount=10_000
    )
    assert not replayed
    assert sorted(p.amount for p in entry.postings) == [-10_000, 10_000]
    assert service.balances(db, _sid(student)) == {"meals": 10_000, "transit": 0}


def test_post_entry_rejects_unbalanced_and_bad_lines(db, student):
    meals = service.pocket_account(db, _sid(student), "MEALS").id
    clearing = service.system_account(db, "TOPUP_CLEARING").id
    bad = [
        [(clearing, -100), (meals, 90)],
        [(meals, 100)],
        [(clearing, 0), (meals, 0)],
        [(clearing, -10.5), (meals, 10.5)],
        [(clearing, -20_000_000), (meals, 20_000_000)],
    ]
    for i, lines in enumerate(bad):
        with pytest.raises(DomainError) as exc:
            service.post_entry(
                db, key=f"bad-{i}", entry_type="DEV_CREDIT", description="", postings=lines,
                payload={"i": i},
            )
        assert exc.value.code == "VALIDATION"
    assert _count_postings(db) == 0


def test_pocket_cannot_go_negative(db, student):
    service.dev_credit(db, key="c", student_id=_sid(student), pocket="MEALS", amount=1_000)
    meals = service.pocket_account(db, _sid(student), "MEALS").id
    merchant = service.system_account(db, "MERCHANT_PAYABLE").id
    with pytest.raises(DomainError) as exc:
        service.post_entry(
            db, key="spend", entry_type="DEV_CREDIT", description="",
            postings=[(meals, -1_001), (merchant, 1_001)], payload={},
        )
    assert exc.value.code == "INSUFFICIENT_FUNDS"
    assert service.balances(db, _sid(student))["meals"] == 1_000


def test_meals_funds_cannot_pay_transit_debit(db, student):
    service.dev_credit(db, key="c", student_id=_sid(student), pocket="MEALS", amount=5_000)
    transit = service.pocket_account(db, _sid(student), "TRANSIT").id
    operator = service.system_account(db, "OPERATOR_PAYABLE").id
    with pytest.raises(DomainError) as exc:
        service.post_entry(
            db, key="fare", entry_type="DEV_CREDIT", description="",
            postings=[(transit, -500), (operator, 500)], payload={},
        )
    assert exc.value.code == "INSUFFICIENT_FUNDS"


def test_replay_same_key_returns_same_entry(db, student):
    args = {"student_id": _sid(student), "pocket": "MEALS", "amount": 10_000}
    first, r1 = service.dev_credit(db, key="same", **args)
    for _ in range(10):
        again, replayed = service.dev_credit(db, key="same", **args)
        assert replayed and again.id == first.id
    assert not r1
    assert _count_postings(db) == 2
    assert service.balances(db, _sid(student))["meals"] == 10_000


def test_same_key_different_payload_conflicts(db, student):
    service.dev_credit(db, key="k", student_id=_sid(student), pocket="MEALS", amount=10_000)
    with pytest.raises(DomainError) as exc:
        service.dev_credit(db, key="k", student_id=_sid(student), pocket="MEALS", amount=9_000)
    assert exc.value.code == "IDEMPOTENCY_CONFLICT"
    assert service.balances(db, _sid(student))["meals"] == 10_000


def test_reversal_restores_balance_once(db, student):
    entry, _ = service.dev_credit(db, key="c", student_id=_sid(student), pocket="MEALS", amount=10_000)
    rev, _ = service.reverse_entry(db, key="r1", entry_id=entry.id, reason="mistake")
    assert rev.reverses_entry_id == entry.id
    assert rev.entry_type == "REVERSAL"
    assert service.balances(db, _sid(student))["meals"] == 0

    with pytest.raises(DomainError) as exc:
        service.reverse_entry(db, key="r2", entry_id=entry.id, reason="again")
    assert exc.value.code == "ALREADY_REVERSED"

    with pytest.raises(DomainError) as exc:
        service.reverse_entry(db, key="r3", entry_id=rev.id, reason="undo undo")
    assert exc.value.code == "NOT_REVERSIBLE"

    # replaying the original reversal request is fine
    again, replayed = service.reverse_entry(db, key="r1", entry_id=entry.id, reason="mistake")
    assert replayed and again.id == rev.id


def test_reversal_that_would_overdraw_is_refused(db, student):
    sid = _sid(student)
    credit, _ = service.dev_credit(db, key="c", student_id=sid, pocket="MEALS", amount=10_000)
    guardian_id = uuid.UUID(student["guardians"][0]["id"])
    service.transfer_between_pockets(
        db, key="t", student_id=sid, from_pocket="MEALS", to_pocket="TRANSIT", amount=4_000,
        guardian_id=guardian_id, guardian_authorised=True,
    )
    with pytest.raises(DomainError) as exc:
        service.reverse_entry(db, key="r", entry_id=credit.id, reason="x")
    assert exc.value.code == "INSUFFICIENT_FUNDS"


def test_reverse_unknown_entry(db):
    with pytest.raises(DomainError) as exc:
        service.reverse_entry(db, key="r", entry_id=uuid.uuid4(), reason="x")
    assert exc.value.code == "NOT_FOUND"


def test_trial_balance_is_zero(db, student):
    service.dev_credit(db, key="a", student_id=_sid(student), pocket="MEALS", amount=7_000)
    service.dev_credit(db, key="b", student_id=_sid(student), pocket="TRANSIT", amount=3_000)
    tb = service.trial_balance(db)
    assert tb["accounts_total"] == 0
    assert tb["by_kind"]["STUDENT_MEALS"] == 7_000
    assert tb["by_kind"]["TOPUP_CLEARING"] == -10_000
