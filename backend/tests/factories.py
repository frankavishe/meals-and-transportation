"""Small helpers that build data through the public API."""

import itertools
import json as jsonlib
import time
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


def sign_in(client, guardian: dict) -> str:
    """Phone-OTP sign-in through the API (dev mode returns the code); returns the token."""
    r = client.post("/auth/otp/request", json={"phone": guardian["phone"]})
    assert r.status_code == 202, r.text
    r = client.post(
        "/auth/otp/verify", json={"phone": guardian["phone"], "code": r.json()["dev_code"]}
    )
    assert r.status_code == 200, r.text
    return r.json()["token"]


def auth_headers(client, guardian: dict) -> dict:
    return {"Authorization": f"Bearer {sign_in(client, guardian)}"}


def balances(client, student_id: str) -> dict:
    r = client.get(f"/students/{student_id}/balances")
    assert r.status_code == 200, r.text
    return r.json()


# ---------------------------------------------------------------- canteen (Phase 3)


def make_canteen(client, school: dict, name: str | None = None) -> dict:
    r = client.post(
        "/admin/canteens",
        json={"school_id": school["id"], "name": name or f"Canteen {next(_counter)}"},
    )
    assert r.status_code == 201, r.text
    return r.json()


def make_session(client, canteen: dict, code: str, start: str, end: str) -> dict:
    r = client.post(
        f"/admin/canteens/{canteen['id']}/sessions",
        json={"code": code, "start_time": start, "end_time": end},
    )
    assert r.status_code == 201, r.text
    return r.json()


def make_item(
    client, canteen: dict, name: str, price: int, is_meal: bool = False, allergens=()
) -> dict:
    r = client.post(
        f"/admin/canteens/{canteen['id']}/items",
        json={"name": name, "price": price, "is_meal": is_meal, "allergens": list(allergens)},
    )
    assert r.status_code == 201, r.text
    return r.json()


def register_device(client, canteen: dict, label: str = "Counter 1") -> dict:
    r = client.post(f"/admin/canteens/{canteen['id']}/devices", json={"label": label})
    assert r.status_code == 201, r.text
    body = r.json()
    return {"id": body["device"]["id"], "secret": body["secret"], "label": label}


def issue_card(client, student: dict, uid: str | None = None) -> str:
    uid = uid or f"04A2{next(_counter):08X}"
    r = client.post(f"/students/{student['id']}/cards", json={"nfc_uid": uid})
    assert r.status_code == 201, r.text
    return r.json()["nfc_uid"]


def signed(
    client,
    device: dict,
    method: str,
    path: str,
    json=None,
    headers: dict | None = None,
    ts: int | None = None,
    nonce: str | None = None,
    *,
    secret: str | None = None,
    sign_path: str | None = None,
    sign_body: bytes | None = None,
    drop=(),
):
    """Send a request signed like the terminal does. The body is serialised here and the
    exact bytes are signed. `secret`, `sign_path`, `sign_body` and `drop` exist to forge
    bad requests in tests."""
    from app.services.device_auth import sign

    body = b"" if json is None else jsonlib.dumps(json).encode()
    ts_text = str(int(time.time()) if ts is None else ts)
    nonce = nonce or str(uuid.uuid4())
    signature = sign(
        secret or device["secret"],
        method,
        sign_path or path,
        ts_text,
        nonce,
        body if sign_body is None else sign_body,
    )
    sent = {
        "X-Device-Id": device["id"],
        "X-Timestamp": ts_text,
        "X-Nonce": nonce,
        "X-Signature": signature,
    }
    if json is not None:
        sent["Content-Type"] = "application/json"
    sent.update(headers or {})
    for name in drop:
        sent.pop(name, None)
    return client.request(method, path, content=body or None, headers=sent)


def sell(client, device: dict, card_uid: str, items: list, k: str | None = None):
    """POST /terminal/canteen/sales with [(item, qty), ...]."""
    body = {
        "card_uid": card_uid,
        "items": [{"menu_item_id": item["id"], "qty": qty} for item, qty in items],
    }
    return signed(
        client,
        device,
        "POST",
        "/terminal/canteen/sales",
        json=body,
        headers={"Idempotency-Key": k or key()},
    )


def canteen_setup(client, meals: int = 5000) -> dict:
    """A school with a guardian, a student (Meals credited) holding a card, and a canteen with
    an all-day session and a registered device, so the time of day never makes tests flaky."""
    school = make_school(client)
    guardian = make_guardian(client)
    student = make_student(client, school=school, guardian=guardian)
    if meals:
        r = dev_credit(client, student["id"], meals)
        assert r.status_code == 201, r.text
    card_uid = issue_card(client, student)
    canteen = make_canteen(client, school)
    session = make_session(client, canteen, "ALLDAY", "00:00", "23:59:59.999999")
    device = register_device(client, canteen)
    return {
        "school": school,
        "guardian": guardian,
        "student": student,
        "card_uid": card_uid,
        "canteen": canteen,
        "session": session,
        "device": device,
    }


# ---------------------------------------------------------------- daladala (Phase 4)

STAGES = ("Kimara", "Ubungo", "Magomeni", "Posta")
BANDS = ((1, 400, 200), (2, 600, 300), (3, 800, 400))


def make_operator(client, name: str | None = None, kind: str = "SACCO") -> dict:
    r = client.post(
        "/admin/operators", json={"name": name or f"SACCO {next(_counter)}", "kind": kind}
    )
    assert r.status_code == 201, r.text
    return r.json()


def make_conductor(client, operator: dict, name: str = "Juma", phone: str | None = None) -> dict:
    phone = phone or f"0713{next(_counter):06d}"
    r = client.post(
        f"/admin/operators/{operator['id']}/conductors", json={"name": name, "phone": phone}
    )
    assert r.status_code == 201, r.text
    return r.json()


def fare_body(kind: str = "STAGE", bands=BANDS) -> dict:
    return {
        "kind": kind,
        "bands": [{"stages": s, "adult_fare": a, "student_fare": f} for s, a, f in bands],
    }


def make_route(
    client,
    operator: dict,
    code: str | None = None,
    stages=STAGES,
    kind: str | None = "STAGE",
    bands=BANDS,
    pass_price: int | None = None,
) -> dict:
    body = {
        "latra_code": code or f"R-{next(_counter)}",
        "origin": stages[0],
        "destination": stages[-1],
        "stages": list(stages),
        "pass_price": pass_price,
    }
    if kind is not None:
        body["fare"] = fare_body(kind, bands)
    r = client.post(f"/admin/operators/{operator['id']}/routes", json=body)
    assert r.status_code == 201, r.text
    return r.json()


def make_vehicle(
    client, operator: dict, plate: str | None = None, route=None, conductor=None
) -> dict:
    r = client.post(
        f"/admin/operators/{operator['id']}/vehicles",
        json={"plate": plate or f"T{next(_counter):03d}ABC"},
    )
    assert r.status_code == 201, r.text
    vehicle = r.json()
    patch = {}
    if route is not None:
        patch["route_id"] = route["id"]
    if conductor is not None:
        patch["conductor_id"] = conductor["id"]
    if patch:
        r = client.patch(f"/admin/vehicles/{vehicle['id']}", json=patch)
        assert r.status_code == 200, r.text
        vehicle = r.json()
    return vehicle


def register_vehicle_device(client, vehicle: dict, label: str = "Conductor 1") -> dict:
    r = client.post(f"/admin/vehicles/{vehicle['id']}/devices", json={"label": label})
    assert r.status_code == 201, r.text
    body = r.json()
    return {"id": body["device"]["id"], "secret": body["secret"], "label": label}


def ride(client, device: dict, card_uid: str, boarding=1, alighting=3, k: str | None = None):
    """POST /terminal/daladala/rides."""
    return signed(
        client,
        device,
        "POST",
        "/terminal/daladala/rides",
        json={"card_uid": card_uid, "boarding_seq": boarding, "alighting_seq": alighting},
        headers={"Idempotency-Key": k or key()},
    )


def transit_setup(client, transit: int = 10_000, pass_price: int | None = 5000) -> dict:
    """A student (Transit credited) with a card, and an operator with a conductor, a 4-stage
    STAGE route (student fares 200/300/400), a vehicle on it and its registered device."""
    school = make_school(client)
    guardian = make_guardian(client)
    student = make_student(client, school=school, guardian=guardian)
    if transit:
        r = dev_credit(client, student["id"], transit, pocket="TRANSIT")
        assert r.status_code == 201, r.text
    card_uid = issue_card(client, student)
    operator = make_operator(client)
    conductor = make_conductor(client, operator)
    route = make_route(client, operator, pass_price=pass_price)
    vehicle = make_vehicle(client, operator, route=route, conductor=conductor)
    device = register_vehicle_device(client, vehicle)
    return {
        "school": school,
        "guardian": guardian,
        "student": student,
        "card_uid": card_uid,
        "operator": operator,
        "conductor": conductor,
        "route": route,
        "vehicle": vehicle,
        "device": device,
    }


# ---------------------------------------------------------------- offline sync (Phase 5)


def _iso(moment) -> str:
    from datetime import datetime

    from app.schemas.common import DAR

    return (moment or datetime.now(DAR)).isoformat()


def sale_tap(
    card_uid: str,
    items: list,
    seq: int,
    *,
    tapped_at=None,
    snapshot_at=None,
    client_id: str | None = None,
) -> dict:
    """A queued canteen tap. `items` is [(item, qty)] or [(item, qty, unit_price)]."""
    from datetime import datetime, timedelta

    from app.schemas.common import DAR

    tapped = tapped_at or datetime.now(DAR) - timedelta(minutes=1)
    return {
        "client_id": client_id or key(),
        "seq": seq,
        "tapped_at": _iso(tapped),
        "snapshot_issued_at": _iso(snapshot_at or tapped - timedelta(minutes=10)),
        "card_uid": card_uid,
        "items": [
            {
                "menu_item_id": line[0]["id"],
                "qty": line[1],
                "unit_price": line[2] if len(line) > 2 else line[0]["price"],
            }
            for line in items
        ],
    }


def ride_tap(
    card_uid: str,
    route: dict,
    seq: int,
    *,
    boarding: int = 1,
    alighting: int | None = 3,
    fare: int = 300,
    pass_id: str | None = None,
    tapped_at=None,
    snapshot_at=None,
    client_id: str | None = None,
) -> dict:
    from datetime import datetime, timedelta

    from app.schemas.common import DAR

    tapped = tapped_at or datetime.now(DAR) - timedelta(minutes=1)
    return {
        "client_id": client_id or key(),
        "seq": seq,
        "tapped_at": _iso(tapped),
        "snapshot_issued_at": _iso(snapshot_at or tapped - timedelta(minutes=10)),
        "card_uid": card_uid,
        "route_id": route["id"],
        "boarding_seq": boarding,
        "alighting_seq": alighting,
        "fare": fare,
        "pass_id": pass_id,
    }


def sync(client, device: dict, kind: str, taps: list, queue_length: int | None = None):
    """POST /terminal/{kind}/sync."""
    body = {"queue_length": len(taps) if queue_length is None else queue_length, "taps": taps}
    return signed(client, device, "POST", f"/terminal/{kind}/sync", json=body)
