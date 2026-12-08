"""US4: guardian-authorised transfers between a student's own pockets."""

from tests.factories import balances, dev_credit, key, make_guardian, make_student, transfer


def test_transfer_moves_money(client):
    s = make_student(client)
    dev_credit(client, s["id"], 10_000)
    r = transfer(client, s, 2_000)
    assert r.status_code == 201, r.text
    assert r.json()["entry_type"] == "POCKET_TRANSFER"
    assert balances(client, s["id"]) == {"meals": 8_000, "transit": 2_000}
    r = transfer(client, s, 500, src="TRANSIT", dst="MEALS")
    assert r.status_code == 201
    assert balances(client, s["id"]) == {"meals": 8_500, "transit": 1_500}


def test_insufficient_funds(client):
    s = make_student(client)
    dev_credit(client, s["id"], 8_000)
    r = transfer(client, s, 50_000)
    assert r.status_code == 409 and r.json()["code"] == "INSUFFICIENT_FUNDS"
    assert balances(client, s["id"]) == {"meals": 8_000, "transit": 0}


def test_requires_guardian_authorisation(client):
    s = make_student(client)
    dev_credit(client, s["id"], 8_000)
    r = transfer(client, s, 1_000, guardian_authorised=False)
    assert r.status_code == 403 and r.json()["code"] == "GUARDIAN_NOT_AUTHORISED"
    stranger = make_guardian(client)
    r = transfer(client, s, 1_000, guardian_id=stranger["id"])
    assert r.status_code == 403
    assert balances(client, s["id"]) == {"meals": 8_000, "transit": 0}


def test_invalid_transfer_requests(client):
    s = make_student(client)
    dev_credit(client, s["id"], 8_000)
    assert transfer(client, s, 1_000, dst="MEALS").status_code == 422
    assert transfer(client, s, 0).status_code == 422
    assert transfer(client, s, -100).status_code == 422
    assert transfer(client, s, 100, dst="SNACKS").status_code == 422


def test_transfer_replay(client):
    s = make_student(client)
    dev_credit(client, s["id"], 8_000)
    k = key()
    first = transfer(client, s, 1_000, k=k)
    second = transfer(client, s, 1_000, k=k)
    assert first.status_code == 201 and second.status_code == 200
    assert first.json()["id"] == second.json()["id"]
    assert balances(client, s["id"]) == {"meals": 7_000, "transit": 1_000}
