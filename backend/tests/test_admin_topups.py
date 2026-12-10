"""Admin read-only top-up list (spec US4, FR-019)."""

from tests.factories import auth_headers, key, make_guardian, make_student


def _topup(client, headers, student_id, amount):
    r = client.post(
        "/me/topups",
        json={"student_id": student_id, "pocket": "MEALS", "amount": amount,
              "payer_phone": "0712345678"},
        headers={**headers, "Idempotency-Key": key()},
    )
    assert r.status_code == 201, r.text
    return r.json()


def test_list_filter_and_paging(client):
    guardian = make_guardian(client)
    student = make_student(client, guardian=guardian)
    headers = auth_headers(client, guardian)
    first = _topup(client, headers, student["id"], 2000)
    second = _topup(client, headers, student["id"], 3000)
    third = _topup(client, headers, student["id"], 4000)
    client.post(f"/dev/topups/{first['id']}/simulate", json={"outcome": "SUCCESS"})
    client.post(f"/dev/topups/{second['id']}/simulate", json={"outcome": "FAILED"})

    page = client.get("/admin/topups").json()
    assert page["total"] == 3
    assert [i["id"] for i in page["items"]] == [third["id"], second["id"], first["id"]]
    assert page["items"][0]["guardian_name"] == guardian["name"]

    failed = client.get("/admin/topups?status=FAILED").json()
    assert failed["total"] == 1 and failed["items"][0]["id"] == second["id"]

    paged = client.get("/admin/topups?page=2&page_size=2").json()
    assert paged["total"] == 3 and [i["id"] for i in paged["items"]] == [first["id"]]

    assert client.get("/admin/topups?status=BOGUS").status_code == 422
