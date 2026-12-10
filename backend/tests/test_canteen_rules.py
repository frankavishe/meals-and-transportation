"""US2: the school's meal rules, checked at the counter (research R5, R6).

The service clock is fixed with monkeypatch, so session times are deterministic. Limits and
allergens are set directly in the database, so these tests don't depend on US3/US4.
"""

import uuid
from datetime import datetime, time, timedelta

import pytest
from sqlalchemy import update

from app.db import SessionLocal
from app.models import MealSession, Sale, School, Student, StudentAllergen
from app.schemas.common import DAR
from app.services import canteen as service
from tests.factories import (
    balances,
    canteen_setup,
    key,
    make_item,
    make_session,
    sell,
    signed,
)


def at(hour: int, minute: int = 0) -> datetime:
    return datetime.combine(datetime.now(DAR).date(), time(hour, minute), tzinfo=DAR)


@pytest.fixture
def fix_clock(monkeypatch):
    def set_time(moment: datetime) -> None:
        monkeypatch.setattr(service, "clock", lambda: moment)

    return set_time


@pytest.fixture
def setup(client):
    return canteen_setup(client, meals=20_000)


@pytest.fixture
def timed(client):
    """A canteen with BREAKFAST 07:00-09:00 and LUNCH 12:00-14:00 (no all-day session)."""
    setup = canteen_setup(client, meals=20_000)
    with SessionLocal() as s:
        s.query(MealSession).filter_by(code="ALLDAY").delete()
        s.commit()
    make_session(client, setup["canteen"], "BREAKFAST", "07:00", "09:00")
    make_session(client, setup["canteen"], "LUNCH", "12:00", "14:00")
    return setup


def _limit(setup, *, school=None, guardian=None):
    with SessionLocal() as s:
        s.execute(
            update(School)
            .where(School.id == uuid.UUID(setup["school"]["id"]))
            .values(daily_meal_limit=school)
        )
        s.execute(
            update(Student)
            .where(Student.id == uuid.UUID(setup["student"]["id"]))
            .values(guardian_daily_meal_limit=guardian)
        )
        s.commit()


def _allergens(setup, *allergens):
    with SessionLocal() as s:
        for a in allergens:
            s.add(StudentAllergen(student_id=uuid.UUID(setup["student"]["id"]), allergen=a))
        s.commit()


def _sell(client, setup, items):
    return sell(client, setup["device"], setup["card_uid"], items)


def _code(r):
    return r.json().get("code")


# ---------------------------------------------------------------- one meal per session


def test_second_meal_in_same_session_is_refused(client, setup):
    lunch = make_item(client, setup["canteen"], "Pilau", 1500, is_meal=True)
    assert _sell(client, setup, [(lunch, 1)]).status_code == 201
    r = _sell(client, setup, [(lunch, 1)])
    assert r.status_code == 409 and _code(r) == "MEAL_ALREADY_TAKEN"
    assert balances(client, setup["student"]["id"])["meals"] == 18_500


def test_two_meals_in_one_sale_are_refused(client, setup):
    lunch = make_item(client, setup["canteen"], "Pilau", 1500, is_meal=True)
    r = _sell(client, setup, [(lunch, 2)])
    assert r.status_code == 409 and _code(r) == "MEAL_ALREADY_TAKEN"
    other = make_item(client, setup["canteen"], "Ugali", 1200, is_meal=True)
    r = _sell(client, setup, [(lunch, 1), (other, 1)])
    assert r.status_code == 409 and _code(r) == "MEAL_ALREADY_TAKEN"


def test_snacks_do_not_count_as_meals(client, setup):
    lunch = make_item(client, setup["canteen"], "Pilau", 1500, is_meal=True)
    juice = make_item(client, setup["canteen"], "Juice", 500)
    assert _sell(client, setup, [(lunch, 1), (juice, 2)]).status_code == 201
    assert _sell(client, setup, [(juice, 3)]).status_code == 201


def test_meal_in_another_session_same_day_is_allowed(client, timed, fix_clock):
    lunch = make_item(client, timed["canteen"], "Chai na mkate", 800, is_meal=True)
    fix_clock(at(8))
    r = _sell(client, timed, [(lunch, 1)])
    assert r.status_code == 201 and r.json()["session_code"] == "BREAKFAST"
    fix_clock(at(12, 30))
    r = _sell(client, timed, [(lunch, 1)])
    assert r.status_code == 201 and r.json()["session_code"] == "LUNCH"


# ---------------------------------------------------------------- sessions


def test_meal_only_inside_a_session(client, timed, fix_clock):
    lunch = make_item(client, timed["canteen"], "Pilau", 1500, is_meal=True)
    fix_clock(at(11, 59))
    r = _sell(client, timed, [(lunch, 1)])
    assert r.status_code == 409 and _code(r) == "NO_MEAL_SESSION"
    fix_clock(at(14))
    r = _sell(client, timed, [(lunch, 1)])
    assert r.status_code == 409 and _code(r) == "NO_MEAL_SESSION"
    fix_clock(at(12))
    assert _sell(client, timed, [(lunch, 1)]).status_code == 201


def test_snack_outside_sessions_is_allowed(client, timed, fix_clock):
    juice = make_item(client, timed["canteen"], "Juice", 500)
    fix_clock(at(15))
    r = _sell(client, timed, [(juice, 1)])
    assert r.status_code == 201 and r.json()["session_code"] is None


# ---------------------------------------------------------------- daily limit


def test_school_limit_only(client, setup):
    _limit(setup, school=2000)
    juice = make_item(client, setup["canteen"], "Juice", 500)
    lunch = make_item(client, setup["canteen"], "Pilau", 1500, is_meal=True)
    assert _sell(client, setup, [(lunch, 1)]).status_code == 201
    r = _sell(client, setup, [(juice, 2)])
    assert r.status_code == 409 and _code(r) == "DAILY_LIMIT_EXCEEDED"
    assert r.json()["remaining_today"] == 500
    assert _sell(client, setup, [(juice, 1)]).status_code == 201  # exactly at the limit


def test_guardian_limit_only(client, setup):
    _limit(setup, guardian=1000)
    juice = make_item(client, setup["canteen"], "Juice", 600)
    assert _sell(client, setup, [(juice, 1)]).status_code == 201
    r = _sell(client, setup, [(juice, 1)])
    assert _code(r) == "DAILY_LIMIT_EXCEEDED" and r.json()["remaining_today"] == 400


@pytest.mark.parametrize(("school", "guardian"), [(3000, 1500), (1500, 3000)])
def test_lower_of_both_limits_applies(client, setup, school, guardian):
    _limit(setup, school=school, guardian=guardian)
    item = make_item(client, setup["canteen"], "Combo", 1600)
    r = _sell(client, setup, [(item, 1)])
    assert _code(r) == "DAILY_LIMIT_EXCEEDED" and r.json()["remaining_today"] == 1500


def test_no_limit_means_unlimited(client, setup):
    item = make_item(client, setup["canteen"], "Big order", 9000)
    assert _sell(client, setup, [(item, 2)]).status_code == 201


def test_voided_sales_do_not_count(client, setup):
    _limit(setup, school=2000)
    lunch = make_item(client, setup["canteen"], "Pilau", 1500, is_meal=True)
    sale = _sell(client, setup, [(lunch, 1)]).json()
    reversal = client.post(
        f"/ledger/entries/{sale['journal_entry_id']}/reverse",
        json={"reason": "test"},
        headers={"Idempotency-Key": key()},
    ).json()
    with SessionLocal() as s:
        s.execute(
            update(Sale)
            .where(Sale.id == uuid.UUID(sale["id"]))
            .values(status="VOIDED", void_entry_id=uuid.UUID(reversal["id"]))
        )
        s.commit()
    assert _sell(client, setup, [(lunch, 1)]).status_code == 201  # meal and limit both free again


def test_yesterdays_sales_do_not_count(client, setup):
    _limit(setup, school=2000)
    lunch = make_item(client, setup["canteen"], "Pilau", 1500, is_meal=True)
    sale = _sell(client, setup, [(lunch, 1)]).json()
    with SessionLocal() as s:
        s.execute(
            update(Sale)
            .where(Sale.id == uuid.UUID(sale["id"]))
            .values(created_at=Sale.created_at - timedelta(days=1))
        )
        s.commit()
    assert _sell(client, setup, [(lunch, 1)]).status_code == 201


def test_day_boundary_is_dar_midnight(client, setup, fix_clock):
    _limit(setup, school=1000)
    juice = make_item(client, setup["canteen"], "Juice", 1000)
    fix_clock(at(23, 59))
    assert _sell(client, setup, [(juice, 1)]).status_code == 201
    fix_clock(at(0, 0) + timedelta(days=1))  # 00:00 Dar = 21:00 UTC the previous day
    assert _sell(client, setup, [(juice, 1)]).status_code == 201


# ---------------------------------------------------------------- allergens


def test_allergen_blocks_the_sale_without_naming_it(client, setup):
    _allergens(setup, "PEANUT")
    juice = make_item(client, setup["canteen"], "Juice", 500)
    bar = make_item(client, setup["canteen"], "Peanut bar", 300, allergens=["PEANUT", "SOY"])
    r = _sell(client, setup, [(juice, 1), (bar, 1)])
    assert r.status_code == 409 and _code(r) == "ITEM_NOT_ALLOWED"
    assert r.json()["menu_item_id"] == bar["id"]
    assert "PEANUT" not in r.text.upper().replace("PEANUT BAR", "")
    assert balances(client, setup["student"]["id"])["meals"] == 20_000


def test_other_allergens_are_allowed(client, setup):
    _allergens(setup, "MILK")
    bar = make_item(client, setup["canteen"], "Peanut bar", 300, allergens=["PEANUT"])
    assert _sell(client, setup, [(bar, 1)]).status_code == 201


def test_allergen_checked_before_other_rules(client, setup):
    _allergens(setup, "EGG")
    _limit(setup, school=100)
    cake = make_item(client, setup["canteen"], "Cake", 500, allergens=["EGG"])
    r = _sell(client, setup, [(cake, 1)])
    assert _code(r) == "ITEM_NOT_ALLOWED"


# ---------------------------------------------------------------- lookup


def test_lookup_reflects_the_rules(client, setup):
    _limit(setup, school=3000, guardian=2500)
    lunch = make_item(client, setup["canteen"], "Pilau", 1500, is_meal=True)

    def look():
        r = signed(
            client, setup["device"], "POST", "/terminal/canteen/lookup",
            json={"card_uid": setup["card_uid"]},
        )
        assert r.status_code == 200, r.text
        return r.json()

    before = look()
    assert before["daily_limit"] == 2500 and before["remaining_today"] == 2500
    assert before["meal_taken_this_session"] is False
    assert _sell(client, setup, [(lunch, 1)]).status_code == 201
    after = look()
    assert after["spent_today"] == 1500 and after["remaining_today"] == 1000
    assert after["meal_taken_this_session"] is True
