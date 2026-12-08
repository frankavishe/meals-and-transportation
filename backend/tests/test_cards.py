"""US3: issue, block, unblock, replace cards."""

from tests.factories import balances, dev_credit, make_student


def issue(client, student_id, uid):
    return client.post(f"/students/{student_id}/cards", json={"nfc_uid": uid})


def test_issue_normalises_uid_and_lookup(client):
    s = make_student(client)
    r = issue(client, s["id"], "04:a2:3b:1c")
    assert r.status_code == 201, r.text
    card = r.json()
    assert card["nfc_uid"] == "04A23B1C" and card["status"] == "ACTIVE"

    got = client.get("/cards/04-A2-3B-1C").json()
    assert got["id"] == card["id"] and got["student_id"] == s["id"]
    assert got["student_name"] == "Asha Juma"
    assert client.get("/cards/DEADBEEF").status_code == 404
    assert client.get(f"/students/{s['id']}").json()["cards"][0]["nfc_uid"] == "04A23B1C"


def test_invalid_uid_rejected(client):
    s = make_student(client)
    for bad in ["XYZ12345", "1234", "0" * 22]:
        assert issue(client, s["id"], bad).status_code == 422, bad


def test_uid_unique_and_one_active_card(client):
    a = make_student(client)
    b = make_student(client)
    issue(client, a["id"], "AABBCCDD")
    r = issue(client, b["id"], "aabbccdd")
    assert r.status_code == 409 and r.json()["code"] == "CARD_UID_TAKEN"
    r = issue(client, a["id"], "11223344")
    assert r.status_code == 409 and r.json()["code"] == "ACTIVE_CARD_EXISTS"


def test_block_and_unblock(client):
    s = make_student(client)
    card = issue(client, s["id"], "AABBCCDD").json()
    r = client.post(f"/cards/{card['id']}/block")
    assert r.status_code == 200 and r.json()["status"] == "BLOCKED"
    r = client.post(f"/cards/{card['id']}/block")
    assert r.status_code == 409 and r.json()["code"] == "INVALID_CARD_TRANSITION"
    # a blocked card frees the slot for a new card
    other = issue(client, s["id"], "11223344").json()
    r = client.post(f"/cards/{card['id']}/unblock")
    assert r.status_code == 409 and r.json()["code"] == "ACTIVE_CARD_EXISTS"
    client.post(f"/cards/{other['id']}/block")
    r = client.post(f"/cards/{card['id']}/unblock")
    assert r.status_code == 200 and r.json()["status"] == "ACTIVE"


def test_replace_keeps_balance(client):
    s = make_student(client)
    dev_credit(client, s["id"], 6_000)
    old = issue(client, s["id"], "AABBCCDD").json()
    r = client.post(f"/cards/{old['id']}/replace", json={"new_nfc_uid": "AABBCCDE"})
    assert r.status_code == 201, r.text
    body = r.json()
    assert body["old"]["status"] == "REPLACED"
    assert body["new"]["status"] == "ACTIVE"
    assert body["new"]["replaces_card_id"] == old["id"]
    assert balances(client, s["id"])["meals"] == 6_000
    assert client.get(f"/students/{s['id']}").json()["active_card_uid"] == "AABBCCDE"


def test_replaced_card_is_final(client):
    s = make_student(client)
    old = issue(client, s["id"], "AABBCCDD").json()
    client.post(f"/cards/{old['id']}/replace", json={"new_nfc_uid": "AABBCCDE"})
    for action in ["block", "unblock"]:
        r = client.post(f"/cards/{old['id']}/{action}")
        assert r.status_code == 409, action
    r = client.post(f"/cards/{old['id']}/replace", json={"new_nfc_uid": "AABBCCDF"})
    assert r.status_code == 409


def test_replace_blocked_card_and_taken_uid(client):
    s = make_student(client)
    old = issue(client, s["id"], "AABBCCDD").json()
    client.post(f"/cards/{old['id']}/block")
    r = client.post(f"/cards/{old['id']}/replace", json={"new_nfc_uid": "AABBCCDD"})
    assert r.status_code == 409 and r.json()["code"] == "CARD_UID_TAKEN"
    r = client.post(f"/cards/{old['id']}/replace", json={"new_nfc_uid": "01020304"})
    assert r.status_code == 201
