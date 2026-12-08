"""US5: paginated statement per pocket."""

from datetime import datetime, timedelta
from zoneinfo import ZoneInfo

from tests.factories import dev_credit, make_student, transfer

DAR = ZoneInfo("Africa/Dar_es_Salaam")


def statement(client, sid, **params):
    r = client.get(f"/students/{sid}/statement", params={"pocket": "MEALS", **params})
    assert r.status_code == 200, r.text
    return r.json()


def test_pagination_newest_first_with_running_balance(client):
    s = make_student(client)
    for i in range(1, 31):
        dev_credit(client, s["id"], i * 100)
    page1 = statement(client, s["id"])
    assert page1["total"] == 30 and page1["page"] == 1 and page1["page_size"] == 20
    assert len(page1["items"]) == 20
    assert page1["items"][0]["amount"] == 3_000
    assert page1["items"][0]["balance_after"] == sum(i * 100 for i in range(1, 31))
    page2 = statement(client, s["id"], page=2)
    assert len(page2["items"]) == 10
    assert page2["items"][-1]["amount"] == 100 and page2["items"][-1]["balance_after"] == 100
    assert page2["items"][-1]["entry_type"] == "DEV_CREDIT"


def test_statement_per_pocket(client):
    s = make_student(client)
    dev_credit(client, s["id"], 10_000)
    transfer(client, s, 2_000)
    meals = statement(client, s["id"])["items"]
    assert [i["amount"] for i in meals] == [-2_000, 10_000]
    assert meals[0]["balance_after"] == 8_000
    transit = statement(client, s["id"], pocket="TRANSIT")["items"]
    assert [i["amount"] for i in transit] == [2_000]


def test_date_filter_uses_dar_es_salaam_days(client):
    s = make_student(client)
    dev_credit(client, s["id"], 1_000)
    today = datetime.now(DAR).date()
    assert statement(client, s["id"], **{"from": today, "to": today})["total"] == 1
    tomorrow = today + timedelta(days=1)
    assert statement(client, s["id"], **{"from": tomorrow})["total"] == 0
    yesterday = today - timedelta(days=1)
    assert statement(client, s["id"], to=yesterday)["total"] == 0


def test_bad_params(client):
    s = make_student(client)
    base = f"/students/{s['id']}/statement"
    assert client.get(base, params={"pocket": "MEALS", "page_size": 101}).status_code == 422
    assert client.get(base, params={"pocket": "SNACKS"}).status_code == 422
    assert client.get(base, params={"pocket": "MEALS", "page": 0}).status_code == 422
    missing = "00000000-0000-0000-0000-000000000000"
    assert client.get(f"/students/{missing}/statement", params={"pocket": "MEALS"}).status_code == 404
