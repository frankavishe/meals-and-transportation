"""005 US5: per-device sync status, gaps, exceptions and rejections for administrators."""

import uuid
from datetime import datetime, timedelta

from sqlalchemy import update

from app.db import SessionLocal
from app.models import Card, Device
from app.schemas.common import DAR
from tests.factories import (
    canteen_setup,
    make_item,
    register_device,
    ride_tap,
    sale_tap,
    sync,
    transit_setup,
)


def _status(client, device_id, kind=None):
    r = client.get("/admin/devices/sync", params={"kind": kind} if kind else None)
    assert r.status_code == 200, r.text
    return next(d for d in r.json() if d["id"] == device_id)


def _setup(client):
    s = canteen_setup(client, meals=5000)
    s["juice"] = make_item(client, s["canteen"], "Juice", 500)
    return s


def test_max_seq_gaps_and_counts(client):
    s = _setup(client)
    with SessionLocal() as db:
        db.execute(update(Card).where(Card.nfc_uid == s["card_uid"]).values(status="BLOCKED"))
        db.commit()
    taps = [
        sale_tap(s["card_uid"], [(s["juice"], 1)], 1),
        sale_tap(s["card_uid"], [(s["juice"], 1)], 2),
        sale_tap("04DEADBEEF00", [(s["juice"], 1)], 4),
    ]
    sync(client, s["device"], "canteen", taps, queue_length=3)
    d = _status(client, s["device"]["id"])
    assert d["kind"] == "CANTEEN" and d["place"] == s["canteen"]["name"]
    assert d["max_seq"] == 4 and d["gaps"] == [3] and d["gap_count"] == 1
    assert d["rejected_count"] == 1 and d["open_exceptions"] == 2
    assert d["last_sync_at"] is not None and d["reported_queue_length"] == 0
    assert d["lagging"] is False


def test_gaps_are_capped_at_50(client):
    s = _setup(client)
    sync(client, s["device"], "canteen", [sale_tap(s["card_uid"], [(s["juice"], 1)], 200)])
    d = _status(client, s["device"]["id"])
    assert d["gap_count"] == 199 and len(d["gaps"]) == 50 and d["gaps"][:3] == [1, 2, 3]


def test_lagging(client):
    s = _setup(client)
    sync(client, s["device"], "canteen", [], queue_length=4)
    assert _status(client, s["device"]["id"])["lagging"] is False
    with SessionLocal() as db:
        db.execute(
            update(Device)
            .where(Device.id == uuid.UUID(s["device"]["id"]))
            .values(last_sync_at=datetime.now(DAR) - timedelta(hours=25))
        )
        db.commit()
    assert _status(client, s["device"]["id"])["lagging"] is True


def test_kind_filter(client):
    s = _setup(client)
    t = transit_setup(client)
    canteens = client.get("/admin/devices/sync", params={"kind": "CANTEEN"}).json()
    assert {d["id"] for d in canteens} == {s["device"]["id"]}
    daladala = client.get("/admin/devices/sync", params={"kind": "DALADALA"}).json()
    assert {d["id"] for d in daladala} == {t["device"]["id"]}
    assert daladala[0]["place"].startswith(t["vehicle"]["plate"])


def test_exceptions_list_filter_and_review(client):
    s = _setup(client)
    other = register_device(client, s["canteen"], label="Counter 2")
    with SessionLocal() as db:
        db.execute(update(Card).where(Card.nfc_uid == s["card_uid"]).values(status="BLOCKED"))
        db.commit()
    sync(client, s["device"], "canteen", [sale_tap(s["card_uid"], [(s["juice"], 1)], 1)])
    sync(client, other, "canteen", [sale_tap(s["card_uid"], [(s["juice"], 2)], 1)])

    page = client.get("/admin/offline/exceptions").json()
    assert page["total"] == 2
    newest = page["items"][0]
    assert newest["device_label"] == "Counter 2" and newest["amount"] == 1000
    assert newest["kind"] == "SALE" and newest["codes"] == ["CARD_BLOCKED"]
    assert newest["student_name"] == "Asha Juma" and newest["record_status"] == "POSTED"

    only = client.get("/admin/offline/exceptions", params={"device_id": s["device"]["id"]}).json()
    assert only["total"] == 1
    today = datetime.now(DAR).date().isoformat()
    assert client.get("/admin/offline/exceptions", params={"day": today}).json()["total"] == 2

    r = client.post(f"/admin/offline/exceptions/{newest['id']}/review", json={"note": "Checked"})
    assert r.status_code == 200, r.text
    assert r.json()["status"] == "REVIEWED" and r.json()["note"] == "Checked"
    assert r.json()["reviewed_at"] is not None
    again = client.post(f"/admin/offline/exceptions/{newest['id']}/review", json={"note": "x"})
    assert again.status_code == 409 and again.json()["code"] == "ALREADY_REVIEWED"
    assert client.post(f"/admin/offline/exceptions/{newest['id']}/review", json={"note": ""}).status_code == 422

    open_ = client.get("/admin/offline/exceptions", params={"status": "OPEN"}).json()
    assert open_["total"] == 1
    reviewed = client.get("/admin/offline/exceptions", params={"status": "REVIEWED"}).json()
    assert reviewed["total"] == 1
    assert _status(client, other["id"])["open_exceptions"] == 0


def test_ride_exception_and_rejections_list(client):
    t = transit_setup(client)
    with SessionLocal() as db:
        db.execute(update(Card).where(Card.nfc_uid == t["card_uid"]).values(status="BLOCKED"))
        db.commit()
    sync(client, t["device"], "daladala", [
        ride_tap(t["card_uid"], t["route"], 1),
        ride_tap("04DEADBEEF00", t["route"], 2),
    ])
    item = client.get("/admin/offline/exceptions").json()["items"][0]
    assert item["kind"] == "RIDE" and item["ride_id"] and item["amount"] == 300

    page = client.get("/admin/offline/rejections", params={"device_id": t["device"]["id"]}).json()
    assert page["total"] == 1
    row = page["items"][0]
    assert row["code"] == "CARD_UNKNOWN" and row["seq"] == 2
    assert row["payload"]["card_uid"] == "04DEADBEEF00" and row["device_label"] == t["device"]["label"]


def test_unknown_exception_is_404(client):
    r = client.post(f"/admin/offline/exceptions/{uuid.uuid4()}/review", json={"note": "x"})
    assert r.status_code == 404
