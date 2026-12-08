"""Small helpers that build data through the public API."""

import itertools
import uuid

_counter = itertools.count(1)


def make_school(client, name: str | None = None) -> dict:
    r = client.post("/schools", json={"name": name or f"Shule {next(_counter)}"})
    assert r.status_code == 201, r.text
    return r.json()


def make_guardian(client, phone: str | None = None) -> dict:
    phone = phone or f"07{next(_counter):08d}"
    r = client.post("/guardians", json={"name": "Mama Asha", "phone": phone})
    assert r.status_code == 201, r.text
    return r.json()


def make_student(client, school: dict | None = None, guardian: dict | None = None) -> dict:
    school = school or make_school(client)
    guardian = guardian or make_guardian(client)
    r = client.post(
        "/students",
        json={
            "school_id": school["id"],
            "full_name": "Asha Juma",
            "class_name": "Std 5",
            "guardian_ids": [guardian["id"]],
        },
    )
    assert r.status_code == 201, r.text
    return r.json()


def key() -> str:
    return str(uuid.uuid4())


def dev_credit(client, student_id: str, amount: int, pocket: str = "MEALS", k: str | None = None):
    return client.post(
        "/dev/credit",
        json={"student_id": student_id, "pocket": pocket, "amount": amount},
        headers={"Idempotency-Key": k or key()},
    )


def transfer(client, student: dict, amount: int, src="MEALS", dst="TRANSIT", k=None, **extra):
    body = {
        "student_id": student["id"],
        "from_pocket": src,
        "to_pocket": dst,
        "amount": amount,
        "guardian_id": student["guardians"][0]["id"],
        "guardian_authorised": True,
    }
    body.update(extra)
    return client.post("/ledger/transfers", json=body, headers={"Idempotency-Key": k or key()})


def balances(client, student_id: str) -> dict:
    r = client.get(f"/students/{student_id}/balances")
    assert r.status_code == 200, r.text
    return r.json()
