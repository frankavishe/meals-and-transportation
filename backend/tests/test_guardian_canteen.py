"""US4: guardians set allergens and a daily meal limit for their linked students."""

import pytest

from app.models.canteen import ALLERGENS
from tests.factories import (
    auth_headers,
    canteen_setup,
    make_guardian,
    make_item,
    sell,
)


def _url(student_id: str, tail: str) -> str:
    return f"/me/students/{student_id}/{tail}"


@pytest.fixture
def setup(client):
    setup = canteen_setup(client, meals=20_000)
    setup["headers"] = auth_headers(client, setup["guardian"])
    return setup


def test_settings_shape(client, setup):
    client.put(f"/schools/{setup['school']['id']}/meal-limit", json={"daily_meal_limit": 3000})
    r = client.get(_url(setup["student"]["id"], "canteen-settings"), headers=setup["headers"])
    assert r.status_code == 200, r.text
    assert r.json() == {
        "allergens": [],
        "guardian_daily_meal_limit": None,
        "school_daily_meal_limit": 3000,
        "effective_daily_meal_limit": 3000,
        "allergen_options": list(ALLERGENS),
    }


def test_allergens_replace_and_clear(client, setup):
    url = _url(setup["student"]["id"], "allergens")
    r = client.put(url, json={"allergens": ["PEANUT", "MILK"]}, headers=setup["headers"])
    assert r.status_code == 200 and sorted(r.json()["allergens"]) == ["MILK", "PEANUT"]
    r = client.put(url, json={"allergens": ["EGG"]}, headers=setup["headers"])
    assert r.json()["allergens"] == ["EGG"]
    r = client.put(url, json={"allergens": []}, headers=setup["headers"])
    assert r.json()["allergens"] == []


@pytest.mark.parametrize("bad", [["GLUTEN"], ["peanut"], ["MILK", "MILK"], "PEANUT"])
def test_bad_allergens(client, setup, bad):
    r = client.put(
        _url(setup["student"]["id"], "allergens"), json={"allergens": bad}, headers=setup["headers"]
    )
    assert r.status_code == 422


def test_meal_limit_set_and_clear(client, setup):
    url = _url(setup["student"]["id"], "meal-limit")
    r = client.put(url, json={"daily_meal_limit": 2000}, headers=setup["headers"])
    assert r.status_code == 200
    assert r.json()["guardian_daily_meal_limit"] == 2000
    assert r.json()["effective_daily_meal_limit"] == 2000
    r = client.put(url, json={"daily_meal_limit": None}, headers=setup["headers"])
    assert r.json()["guardian_daily_meal_limit"] is None
    assert r.json()["effective_daily_meal_limit"] is None
    for bad in (0, -5, 10.5, "2000"):
        r = client.put(url, json={"daily_meal_limit": bad}, headers=setup["headers"])
        assert r.status_code == 422, bad


def test_unlinked_guardian_gets_404(client, setup):
    stranger = auth_headers(client, make_guardian(client))
    sid = setup["student"]["id"]
    assert client.get(_url(sid, "canteen-settings"), headers=stranger).status_code == 404
    r = client.put(_url(sid, "allergens"), json={"allergens": ["EGG"]}, headers=stranger)
    assert r.status_code == 404
    r = client.put(_url(sid, "meal-limit"), json={"daily_meal_limit": 1000}, headers=stranger)
    assert r.status_code == 404


def test_no_token_is_401(client, setup):
    sid = setup["student"]["id"]
    assert client.get(_url(sid, "canteen-settings")).status_code == 401
    assert client.put(_url(sid, "allergens"), json={"allergens": []}).status_code == 401
    assert client.put(_url(sid, "meal-limit"), json={"daily_meal_limit": None}).status_code == 401


def test_two_guardians_last_saved_wins(client, setup):
    second = make_guardian(client)
    r = client.post(
        "/students",
        json={
            "school_id": setup["school"]["id"],
            "full_name": "Juma Ali",
            "class_name": "Std 3",
            "guardian_ids": [setup["guardian"]["id"], second["id"]],
        },
    )
    student = r.json()
    url = _url(student["id"], "meal-limit")
    client.put(url, json={"daily_meal_limit": 3000}, headers=setup["headers"])
    client.put(url, json={"daily_meal_limit": 1500}, headers=auth_headers(client, second))
    r = client.get(_url(student["id"], "canteen-settings"), headers=setup["headers"])
    assert r.json()["guardian_daily_meal_limit"] == 1500


def test_settings_apply_at_the_terminal(client, setup):
    sid = setup["student"]["id"]
    client.put(_url(sid, "allergens"), json={"allergens": ["PEANUT"]}, headers=setup["headers"])
    client.put(_url(sid, "meal-limit"), json={"daily_meal_limit": 2000}, headers=setup["headers"])
    bar = make_item(client, setup["canteen"], "Peanut bar", 300, allergens=["PEANUT"])
    combo = make_item(client, setup["canteen"], "Big combo", 2500)
    r = sell(client, setup["device"], setup["card_uid"], [(bar, 1)])
    assert r.status_code == 409 and r.json()["code"] == "ITEM_NOT_ALLOWED"
    r = sell(client, setup["device"], setup["card_uid"], [(combo, 1)])
    assert r.status_code == 409 and r.json()["code"] == "DAILY_LIMIT_EXCEEDED"
    assert r.json()["remaining_today"] == 2000
