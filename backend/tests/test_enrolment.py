"""US1: enrol a student with two pockets."""

from sqlalchemy import func, select

from app.models import Account
from tests.factories import make_guardian, make_school, make_student


def test_enrolment_creates_two_empty_pockets(client, db):
    student = make_student(client)
    assert student["balances"] == {"meals": 0, "transit": 0}
    kinds = db.scalars(select(Account.kind).where(Account.student_id == student["id"])).all()
    assert sorted(kinds) == ["STUDENT_MEALS", "STUDENT_TRANSIT"]


def test_student_appears_in_school_list(client):
    school = make_school(client)
    student = make_student(client, school=school)
    rows = client.get("/students", params={"school_id": school["id"]}).json()
    assert [r["id"] for r in rows] == [student["id"]]
    assert rows[0]["school_name"] == school["name"]
    assert rows[0]["balances"] == {"meals": 0, "transit": 0}
    assert rows[0]["active_card_uid"] is None


def test_enrolment_requires_name_school_and_guardian(client, db):
    school = make_school(client)
    guardian = make_guardian(client)
    base = {
        "school_id": school["id"],
        "full_name": "Asha",
        "class_name": "Std 5",
        "guardian_ids": [guardian["id"]],
    }
    for field, bad in [("full_name", ""), ("school_id", None), ("guardian_ids", [])]:
        r = client.post("/students", json={**base, field: bad})
        assert r.status_code == 422, (field, r.text)
    assert db.scalar(select(func.count()).select_from(Account).where(Account.student_id.is_not(None))) == 0


def test_unknown_school_or_guardian_is_404(client):
    school = make_school(client)
    guardian = make_guardian(client)
    missing = "00000000-0000-0000-0000-000000000000"
    body = {"full_name": "A", "class_name": "Std 1"}
    r = client.post("/students", json={**body, "school_id": missing, "guardian_ids": [guardian["id"]]})
    assert r.status_code == 404
    r = client.post("/students", json={**body, "school_id": school["id"], "guardian_ids": [missing]})
    assert r.status_code == 404


def test_phone_is_normalised(client):
    for raw in ["0712345678", "712345678", "255712345678", "+255 712 345 678"]:
        r = client.get("/guardians", params={"phone": raw})
        assert r.status_code == 200
    g = make_guardian(client, phone="0712345678")
    assert g["phone"] == "+255712345678"
    assert client.get("/guardians", params={"phone": "255712345678"}).json()[0]["id"] == g["id"]
    g2 = make_guardian(client, phone="+255 689 000 111")
    assert g2["phone"] == "+255689000111"


def test_invalid_phone_rejected(client):
    for raw in ["12345", "0812345678", "07123456789", "abc"]:
        r = client.post("/guardians", json={"name": "X", "phone": raw})
        assert r.status_code == 422, raw


def test_duplicates_rejected(client):
    make_guardian(client, phone="0711111111")
    r = client.post("/guardians", json={"name": "Y", "phone": "+255711111111"})
    assert r.status_code == 409 and r.json()["code"] == "DUPLICATE"
    make_school(client, name="Azania")
    r = client.post("/schools", json={"name": "Azania"})
    assert r.status_code == 409 and r.json()["code"] == "DUPLICATE"


def test_student_detail(client):
    student = make_student(client)
    r = client.get(f"/students/{student['id']}")
    assert r.status_code == 200
    body = r.json()
    assert body["full_name"] == "Asha Juma"
    assert len(body["guardians"]) == 1
    assert body["cards"] == []
    assert client.get("/students/00000000-0000-0000-0000-000000000000").status_code == 404
