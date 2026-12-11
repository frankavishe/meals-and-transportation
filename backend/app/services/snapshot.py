"""The offline data a terminal downloads (spec 005, research R1).

Everything a terminal needs to decide a tap without the server, for the cards it may serve,
built with a fixed number of grouped queries however many cards there are. It never contains
allergens (only which items a student may not have), guardians, or the other pocket.
"""

import uuid
from collections import defaultdict
from datetime import datetime

from sqlalchemy import func, select
from sqlalchemy.orm import Session

from app.ledger import service as ledger
from app.models import (
    Canteen,
    Card,
    Device,
    MenuItem,
    Ride,
    Sale,
    SaleItem,
    School,
    Student,
    StudentAllergen,
    SyncRejection,
    TransitPass,
)
from app.models.canteen import POSTED
from app.schemas.common import DAR
from app.services import canteen, offline, transit
from app.services.clock import today_bounds

WINDOW_HOURS = int(offline.OFFLINE_WINDOW.total_seconds() // 3600)


def _now() -> datetime:
    return offline.clock().astimezone(DAR)


def last_seq(session: Session, device_id: uuid.UUID) -> int:
    """The highest sequence number received from this device, over sales, rides and
    rejections."""
    parts = [
        select(func.max(Sale.device_seq)).where(Sale.device_id == device_id),
        select(func.max(Ride.device_seq)).where(Ride.device_id == device_id),
        select(func.max(SyncRejection.seq)).where(SyncRejection.device_id == device_id),
    ]
    values = [session.scalar(p) for p in parts]
    return max((int(v) for v in values if v is not None), default=0)


def _blocked(card: Card) -> dict:
    return {"uid": card.nfc_uid, "status": "BLOCKED"}


def _mark_refreshed(session: Session, device: Device, now: datetime) -> None:
    fresh = session.get(Device, device.id, with_for_update=True)
    fresh.last_refresh_at = now
    session.commit()


def _envelope(session: Session, device: Device, now: datetime) -> dict:
    return {
        "issued_at": now,
        "day": now.date(),
        "last_seq": last_seq(session, device.id),
        "offline_window_hours": WINDOW_HOURS,
    }


# ---------------------------------------------------------------- canteen


def canteen_snapshot(session: Session, device: Device) -> dict:
    now = _now()
    start, end = today_bounds(now)
    place = canteen.get_canteen(session, device.canteen_id)
    school = session.get(School, place.school_id)
    defaults = offline.get_defaults(session)

    rows = session.execute(
        select(Card, Student)
        .join(Student, Student.id == Card.student_id)
        .where(Student.school_id == place.school_id)
        .order_by(Card.nfc_uid)
    ).all()
    active_ids = list({student.id for card, student in rows if card.status == "ACTIVE"})
    balances = ledger.balances_for(session, active_ids)

    today_sales = (
        Sale.status == POSTED,
        Sale.created_at >= start,
        Sale.created_at < end,
        Sale.canteen_id.in_(
            select(Canteen.id).where(Canteen.school_id == place.school_id)
        ),
    )
    spent = dict(
        session.execute(
            select(Sale.student_id, func.sum(Sale.total)).where(*today_sales).group_by(Sale.student_id)
        ).all()
    )
    used: dict[uuid.UUID, set[str]] = defaultdict(set)
    for student_id, code in session.execute(
        select(Sale.student_id, Sale.session_code)
        .join(SaleItem, SaleItem.sale_id == Sale.id)
        .where(*today_sales, Sale.session_code.is_not(None), SaleItem.is_meal.is_(True))
        .distinct()
    ):
        used[student_id].add(code)

    marked: dict[uuid.UUID, set[str]] = defaultdict(set)
    for student_id, allergen in session.execute(
        select(StudentAllergen.student_id, StudentAllergen.allergen)
        .join(Student, Student.id == StudentAllergen.student_id)
        .where(Student.school_id == place.school_id)
    ):
        marked[student_id].add(allergen)
    items = session.scalars(
        select(MenuItem).where(MenuItem.canteen_id == place.id, MenuItem.active.is_(True))
    ).all()

    cards = []
    for card, student in rows:
        if card.status != "ACTIVE":
            cards.append(_blocked(card))
            continue
        limits = [v for v in (school.daily_meal_limit, student.guardian_daily_meal_limit) if v is not None]
        cards.append(
            {
                "uid": card.nfc_uid,
                "status": "ACTIVE",
                "first_name": canteen.first_name(student.full_name),
                "class_name": student.class_name,
                "balance": balances.get(student.id, {}).get("meals", 0),
                "offline_limit": offline.effective_limit(card, "MEALS", defaults),
                "daily_limit": min(limits) if limits else None,
                "spent_today": int(spent.get(student.id, 0)),
                "sessions_used": sorted(used.get(student.id, ())),
                "disallowed_item_ids": sorted(
                    (str(i.id) for i in items if marked.get(student.id, set()) & set(i.allergens)),
                ),
            }
        )

    result = {
        **_envelope(session, device, now),
        "menu": canteen.menu(session, device, now),
        "cards": cards,
    }
    _mark_refreshed(session, device, now)
    return result


# ---------------------------------------------------------------- daladala


def daladala_snapshot(session: Session, device: Device) -> dict:
    now = _now()
    today = now.date()
    start, end = today_bounds(now)
    defaults = offline.get_defaults(session)
    vr = transit.load_vehicle_route(session, device)

    rows = session.execute(
        select(Card, Student).join(Student, Student.id == Card.student_id).order_by(Card.nfc_uid)
    ).all()
    active_ids = list({student.id for card, student in rows if card.status == "ACTIVE"})
    balances = ledger.balances_for(session, active_ids)

    today_rides = (Ride.status == POSTED, Ride.created_at >= start, Ride.created_at < end)
    counts = {
        student_id: (int(n), int(total))
        for student_id, n, total in session.execute(
            select(Ride.student_id, func.count(), func.coalesce(func.sum(Ride.fare), 0))
            .where(*today_rides)
            .group_by(Ride.student_id)
        )
    }
    last_ride = dict(
        session.execute(
            select(Ride.card_id, func.max(Ride.created_at))
            .where(*today_rides, Ride.vehicle_id == vr.vehicle.id)
            .group_by(Ride.card_id)
        ).all()
    )
    passes: dict[uuid.UUID, TransitPass] = {}
    if vr.route is not None:
        for pass_ in session.scalars(
            select(TransitPass)
            .where(TransitPass.route_id == vr.route.id, TransitPass.valid_to >= today)
            .order_by(TransitPass.valid_from)
        ):
            current = passes.get(pass_.student_id)
            # Prefer the pass that covers today; otherwise the next one to start.
            if current is None or (current.valid_from > today and pass_.valid_from <= today):
                passes[pass_.student_id] = pass_

    cards = []
    for card, student in rows:
        if card.status != "ACTIVE":
            cards.append(_blocked(card))
            continue
        rides_n, spent = counts.get(student.id, (0, 0))
        pass_ = passes.get(student.id)
        cards.append(
            {
                "uid": card.nfc_uid,
                "status": "ACTIVE",
                "first_name": canteen.first_name(student.full_name),
                "balance": balances.get(student.id, {}).get("transit", 0),
                "offline_limit": offline.effective_limit(card, "TRANSIT", defaults),
                "ride_cap": student.transit_daily_ride_cap,
                "spend_cap": student.transit_daily_spend_cap,
                "rides_today": rides_n,
                "spent_today": spent,
                "last_ride_at": last_ride.get(card.id),
                "pass_": None
                if pass_ is None
                else {"id": pass_.id, "valid_from": pass_.valid_from, "valid_to": pass_.valid_to},
            }
        )

    result = {
        **_envelope(session, device, now),
        "route": transit.route_view(session, device, now),
        "cards": cards,
    }
    _mark_refreshed(session, device, now)
    return result

