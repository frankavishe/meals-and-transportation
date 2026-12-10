"""Guardians see and act only on their linked students (spec US1, US3; FR-006, FR-017, FR-018)."""

from tests.factories import auth_headers, dev_credit, key, make_guardian, make_student


def test_lists_only_linked_students(client):
    a, b = make_guardian(client), make_guardian(client)
    sa = make_student(client, guardian=a)
    make_student(client, guardian=b)
    dev_credit(client, sa["id"], 3000)

    r = client.get("/me/students", headers=auth_headers(client, a))
    assert r.status_code == 200
    students = r.json()
    assert [s["id"] for s in students] == [sa["id"]]
    assert students[0]["balances"] == {"meals": 3000, "transit": 0}


def test_other_guardians_student_is_not_found(client):
    a, b = make_guardian(client), make_guardian(client)
    sa = make_student(client, guardian=a)
    hb = auth_headers(client, b)
    assert client.get(f"/me/students/{sa['id']}", headers=hb).status_code == 404
    r = client.get(f"/me/students/{sa['id']}/statement?pocket=MEALS", headers=hb)
    assert r.status_code == 404


def test_statement_for_linked_student(client):
    a = make_guardian(client)
    sa = make_student(client, guardian=a)
    dev_credit(client, sa["id"], 3000)
    ha = auth_headers(client, a)
    assert client.get(f"/me/students/{sa['id']}", headers=ha).json()["id"] == sa["id"]
    r = client.get(f"/me/students/{sa['id']}/statement?pocket=MEALS", headers=ha)
    assert r.status_code == 200 and r.json()["total"] == 1


def test_routes_require_token(client):
    assert client.get("/me/students").status_code == 401


# ---------------------------------------------------------------- US3 transfers


def _transfer(client, headers, student_id, amount, k=None, src="MEALS", dst="TRANSIT"):
    return client.post(
        "/me/transfers",
        json={"student_id": student_id, "from_pocket": src, "to_pocket": dst, "amount": amount},
        headers={**headers, "Idempotency-Key": k or key()},
    )


def test_guardian_transfer_moves_money_idempotently(client):
    a = make_guardian(client)
    sa = make_student(client, guardian=a)
    dev_credit(client, sa["id"], 5000)
    ha = auth_headers(client, a)
    k = key()
    r = _transfer(client, ha, sa["id"], 2000, k=k)
    assert r.status_code == 201, r.text
    assert _transfer(client, ha, sa["id"], 2000, k=k).status_code == 200
    balances = client.get(f"/me/students/{sa['id']}", headers=ha).json()["balances"]
    assert balances == {"meals": 3000, "transit": 2000}


def test_guardian_transfer_insufficient_funds(client):
    a = make_guardian(client)
    sa = make_student(client, guardian=a)
    dev_credit(client, sa["id"], 1000)
    r = _transfer(client, auth_headers(client, a), sa["id"], 2000)
    assert r.status_code == 409 and r.json()["code"] == "INSUFFICIENT_FUNDS"


def test_guardian_cannot_transfer_for_other_student(client):
    a, b = make_guardian(client), make_guardian(client)
    sa = make_student(client, guardian=a)
    dev_credit(client, sa["id"], 5000)
    assert _transfer(client, auth_headers(client, b), sa["id"], 1000).status_code == 404
