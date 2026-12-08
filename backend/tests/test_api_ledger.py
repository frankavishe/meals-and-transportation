"""US2 over HTTP: dev credit, replay, reversal, trial balance."""

from app.config import settings
from tests.factories import balances, dev_credit, key, make_student


def test_dev_credit_and_replay(client):
    s = make_student(client)
    k = key()
    r1 = dev_credit(client, s["id"], 10_000, k=k)
    assert r1.status_code == 201, r1.text
    assert r1.json()["replayed"] is False
    r2 = dev_credit(client, s["id"], 10_000, k=k)
    assert r2.status_code == 200
    assert r2.json()["id"] == r1.json()["id"] and r2.json()["replayed"] is True
    assert balances(client, s["id"]) == {"meals": 10_000, "transit": 0}

    r3 = dev_credit(client, s["id"], 9_999, k=k)
    assert r3.status_code == 409 and r3.json()["code"] == "IDEMPOTENCY_CONFLICT"


def test_idempotency_key_header_required(client):
    s = make_student(client)
    r = client.post("/dev/credit", json={"student_id": s["id"], "pocket": "MEALS", "amount": 100})
    assert r.status_code == 422


def test_amount_must_be_positive_whole_shillings(client):
    s = make_student(client)
    for bad in [0, -5, 10.5, "100", 10_000_001]:
        r = client.post(
            "/dev/credit",
            json={"student_id": s["id"], "pocket": "MEALS", "amount": bad},
            headers={"Idempotency-Key": key()},
        )
        assert r.status_code == 422, bad


def test_reverse_and_get_entry(client):
    s = make_student(client)
    entry = dev_credit(client, s["id"], 4_000).json()
    r = client.post(
        f"/ledger/entries/{entry['id']}/reverse",
        json={"reason": "wrong student"},
        headers={"Idempotency-Key": key()},
    )
    assert r.status_code == 201, r.text
    assert r.json()["reverses_entry_id"] == entry["id"]
    assert balances(client, s["id"])["meals"] == 0

    got = client.get(f"/ledger/entries/{entry['id']}").json()
    assert {p["account_kind"] for p in got["postings"]} == {"STUDENT_MEALS", "TOPUP_CLEARING"}
    assert got["created_at"].endswith("+03:00")

    r = client.post(
        f"/ledger/entries/{entry['id']}/reverse",
        json={"reason": "again"},
        headers={"Idempotency-Key": key()},
    )
    assert r.status_code == 409 and r.json()["code"] == "ALREADY_REVERSED"


def test_trial_balance(client):
    s = make_student(client)
    dev_credit(client, s["id"], 2_500)
    tb = client.get("/ledger/trial-balance").json()
    assert tb["accounts_total"] == 0


def test_dev_credit_unavailable_outside_dev(client, monkeypatch):
    s = make_student(client)
    monkeypatch.setattr(settings, "app_env", "production")
    r = dev_credit(client, s["id"], 1_000)
    assert r.status_code == 404
