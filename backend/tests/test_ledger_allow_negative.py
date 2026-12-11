"""005: only offline sync may take a student pocket below zero (research R3)."""

import uuid

import pytest

from app.ledger import service as ledger
from app.ledger.errors import DomainError
from app.models.ledger import MEAL_PURCHASE, MERCHANT_PAYABLE
from tests.factories import balances, dev_credit, make_student, transfer


def _offline_debit(db, student_id, amount: int, allow_negative: bool = True):
    meals = ledger.pocket_account(db, uuid.UUID(student_id), "MEALS")
    merchant = ledger.system_account(db, MERCHANT_PAYABLE)
    return ledger.post_entry(
        db,
        key=f"test:{uuid.uuid4()}",
        entry_type=MEAL_PURCHASE,
        description="offline",
        postings=[(meals.id, -amount), (merchant.id, amount)],
        payload={"n": str(uuid.uuid4())},
        allow_negative=allow_negative,
    )


def test_default_refuses_negative(client, db):
    s = make_student(client)
    dev_credit(client, s["id"], 500)
    with pytest.raises(DomainError) as exc:
        _offline_debit(db, s["id"], 1_000, allow_negative=False)
    assert exc.value.code == "INSUFFICIENT_FUNDS"
    assert balances(client, s["id"])["meals"] == 500


def test_allow_negative_goes_below_zero(client, db):
    s = make_student(client)
    dev_credit(client, s["id"], 500)
    _offline_debit(db, s["id"], 1_000)
    assert balances(client, s["id"])["meals"] == -500


def test_negative_pocket_refuses_online_debits_and_credit_repays(client, db):
    s = make_student(client)
    dev_credit(client, s["id"], 500)
    _offline_debit(db, s["id"], 1_000)
    r = transfer(client, s, 100)
    assert r.status_code == 409 and r.json()["code"] == "INSUFFICIENT_FUNDS"
    assert dev_credit(client, s["id"], 2_000).status_code == 201
    assert balances(client, s["id"])["meals"] == 1_500
    assert ledger.trial_balance(db)["accounts_total"] == 0
