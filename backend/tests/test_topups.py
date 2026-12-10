"""Top-up lifecycle and exactly-once crediting (spec US2; FR-007..FR-015)."""

import re
import uuid

import pytest
from sqlalchemy import func, select, text

from app.db import SessionLocal, engine
from app.models import JournalEntry, TopUp
from app.payments.base import FAILED, PENDING, SUCCEEDED, ProviderResult
from app.services import topups as service
from tests.factories import auth_headers, balances, key, make_guardian, make_student


@pytest.fixture
def family(client):
    guardian = make_guardian(client)
    student = make_student(client, guardian=guardian)
    return guardian, student, auth_headers(client, guardian)


def start(client, headers, student_id, amount=5000, pocket="MEALS", payer="0712345678", k=None):
    return client.post(
        "/me/topups",
        json={"student_id": student_id, "pocket": pocket, "amount": amount, "payer_phone": payer},
        headers={**headers, "Idempotency-Key": k or key()},
    )


def apply(order_reference, status, amount=None, message=None):
    with SessionLocal() as s:
        return service.apply_provider_result(
            s,
            order_reference,
            ProviderResult(status=status, raw_status=status, amount=amount, message=message),
        )


def topup_entries() -> int:
    with SessionLocal() as s:
        return s.scalar(
            select(func.count()).select_from(JournalEntry).where(JournalEntry.entry_type == "TOPUP")
        )


def get(client, headers, topup_id):
    r = client.get(f"/me/topups/{topup_id}", headers=headers)
    assert r.status_code == 200, r.text
    return r.json()


# ---------------------------------------------------------------- starting


def test_start_creates_pending_topup(client, family):
    guardian, student, headers = family
    r = start(client, headers, student["id"])
    assert r.status_code == 201, r.text
    body = r.json()
    assert body["status"] == "PENDING" and body["provider"] == "MOCK"
    assert re.fullmatch(r"KM[0-9A-F]{18}", body["order_reference"])
    assert body["payer_phone"] == "+255712345678"
    assert body["guardian_id"] == guardian["id"] and body["student_name"] == "Asha Juma"
    assert body["journal_entry_id"] is None and body["replayed"] is False


def test_idempotent_start(client, family):
    _, student, headers = family
    k = key()
    first = start(client, headers, student["id"], k=k).json()
    again = start(client, headers, student["id"], k=k)
    assert again.status_code == 200
    assert again.json()["id"] == first["id"] and again.json()["replayed"] is True
    conflict = start(client, headers, student["id"], amount=6000, k=k)
    assert conflict.status_code == 409 and conflict.json()["code"] == "IDEMPOTENCY_CONFLICT"
    with SessionLocal() as s:
        assert s.scalar(select(func.count()).select_from(TopUp)) == 1


@pytest.mark.parametrize("amount", [999, 500_001])
def test_amount_limits(client, family, amount):
    _, student, headers = family
    r = start(client, headers, student["id"], amount=amount)
    assert r.status_code == 422 and r.json()["code"] == "TOPUP_LIMIT"


@pytest.mark.parametrize("amount", [1000, 500_000])
def test_amount_limits_inclusive(client, family, amount):
    _, student, headers = family
    assert start(client, headers, student["id"], amount=amount).status_code == 201


def test_fractional_amount_and_bad_phone_rejected(client, family):
    _, student, headers = family
    assert start(client, headers, student["id"], amount=5000.5).status_code == 422
    assert start(client, headers, student["id"], payer="12345").status_code == 422


def test_unlinked_student_not_found(client, family):
    _, _, headers = family
    other = make_student(client)
    assert start(client, headers, other["id"]).status_code == 404
    assert start(client, headers, str(uuid.uuid4())).status_code == 404


def test_provider_refusal_marks_failed(client, family):
    _, student, headers = family
    r = start(client, headers, student["id"], payer="0712340000")
    assert r.status_code == 201
    assert r.json()["status"] == "FAILED" and r.json()["failure_reason"]
    assert balances(client, student["id"]) == {"meals": 0, "transit": 0}


# ---------------------------------------------------------------- settling


def test_success_credits_pocket_once(client, family):
    _, student, headers = family
    t = start(client, headers, student["id"], pocket="TRANSIT").json()
    apply(t["order_reference"], SUCCEEDED, amount=5000)
    apply(t["order_reference"], SUCCEEDED, amount=5000)
    assert balances(client, student["id"]) == {"meals": 0, "transit": 5000}
    assert topup_entries() == 1

    settled = get(client, headers, t["id"])
    assert settled["status"] == "SUCCEEDED" and settled["journal_entry_id"]
    entry = client.get(f"/ledger/entries/{settled['journal_entry_id']}").json()
    assert entry["entry_type"] == "TOPUP"
    assert sorted((p["account_kind"], p["amount"]) for p in entry["postings"]) == [
        ("STUDENT_TRANSIT", 5000),
        ("TOPUP_CLEARING", -5000),
    ]
    statement = client.get(
        f"/me/students/{student['id']}/statement?pocket=TRANSIT", headers=headers
    ).json()
    assert [(i["entry_type"], i["amount"]) for i in statement["items"]] == [("TOPUP", 5000)]


def test_failure_never_credits(client, family):
    _, student, headers = family
    t = start(client, headers, student["id"]).json()
    apply(t["order_reference"], FAILED, message="Insufficient balance")
    settled = get(client, headers, t["id"])
    assert settled["status"] == "FAILED" and settled["failure_reason"] == "Insufficient balance"
    assert balances(client, student["id"])["meals"] == 0 and topup_entries() == 0


def test_late_success_after_failure_credits_once(client, family):
    _, student, headers = family
    t = start(client, headers, student["id"]).json()
    apply(t["order_reference"], FAILED, message="timeout")
    apply(t["order_reference"], SUCCEEDED, amount=5000)
    assert get(client, headers, t["id"])["status"] == "SUCCEEDED"
    assert balances(client, student["id"])["meals"] == 5000


def test_failure_after_success_is_ignored(client, family):
    _, student, headers = family
    t = start(client, headers, student["id"]).json()
    apply(t["order_reference"], SUCCEEDED, amount=5000)
    apply(t["order_reference"], FAILED, message="late failure")
    assert get(client, headers, t["id"])["status"] == "SUCCEEDED"
    assert balances(client, student["id"])["meals"] == 5000


def test_amount_mismatch_is_never_credited(client, family):
    _, student, headers = family
    t = start(client, headers, student["id"]).json()
    apply(t["order_reference"], SUCCEEDED, amount=500)
    settled = get(client, headers, t["id"])
    assert settled["status"] == "FAILED"
    assert settled["failure_reason"].startswith("AMOUNT_MISMATCH")
    apply(t["order_reference"], SUCCEEDED, amount=5000)
    assert get(client, headers, t["id"])["status"] == "FAILED"
    assert balances(client, student["id"])["meals"] == 0 and topup_entries() == 0


def test_pending_and_unknown_reference_are_no_ops(client, family):
    _, student, headers = family
    t = start(client, headers, student["id"]).json()
    apply(t["order_reference"], PENDING)
    assert get(client, headers, t["id"])["status"] == "PENDING"
    assert apply("KMUNKNOWN", SUCCEEDED, amount=5000) is None


# ---------------------------------------------------------------- refresh / expiry


def _age(topup_id: str, minutes: int):
    with engine.begin() as conn:
        conn.execute(
            text("UPDATE topups SET created_at = now() - make_interval(mins => :m) WHERE id = :id"),
            {"m": minutes, "id": topup_id},
        )


def test_refresh_keeps_recent_pending(client, family):
    _, student, headers = family
    t = start(client, headers, student["id"]).json()
    r = client.post(f"/me/topups/{t['id']}/refresh", headers=headers)
    assert r.status_code == 200 and r.json()["status"] == "PENDING"


def test_refresh_expires_old_pending(client, family):
    _, student, headers = family
    t = start(client, headers, student["id"]).json()
    _age(t["id"], 31)
    r = client.post(f"/me/topups/{t['id']}/refresh", headers=headers)
    assert r.json()["status"] == "EXPIRED"
    # Money arriving late is still credited exactly once (spec edge case).
    apply(t["order_reference"], SUCCEEDED, amount=5000)
    assert get(client, headers, t["id"])["status"] == "SUCCEEDED"
    assert balances(client, student["id"])["meals"] == 5000


# ---------------------------------------------------------------- scoping / totals


def test_guardian_sees_only_own_topups(client, family):
    _, student, headers = family
    t = start(client, headers, student["id"]).json()
    other = make_guardian(client)
    hb = auth_headers(client, other)
    assert client.get(f"/me/topups/{t['id']}", headers=hb).status_code == 404
    assert client.post(f"/me/topups/{t['id']}/refresh", headers=hb).status_code == 404
    assert client.get("/me/topups", headers=hb).json() == []
    mine = client.get(f"/me/topups?student_id={student['id']}", headers=headers).json()
    assert [x["id"] for x in mine] == [t["id"]]


def test_trial_balance_stays_zero(client, family):
    _, student, headers = family
    ok = start(client, headers, student["id"], amount=7000).json()
    bad = start(client, headers, student["id"], amount=3000).json()
    apply(ok["order_reference"], SUCCEEDED, amount=7000)
    apply(bad["order_reference"], FAILED)
    tb = client.get("/ledger/trial-balance").json()
    assert tb["accounts_total"] == 0
    assert tb["by_kind"]["STUDENT_MEALS"] == 7000
