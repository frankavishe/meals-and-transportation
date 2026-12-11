"""Offline terminals and sync (spec 005).

Offline limits, the terminal's offline data snapshot, the sync loop that posts queued taps
through the canteen and transit services in offline mode, and the administrator's views of
sync health, exceptions, rejections and negative balances.
"""

import uuid
from dataclasses import dataclass
from datetime import date, datetime, time, timedelta

from sqlalchemy import func, or_, select, text
from sqlalchemy.orm import Session

from app.ledger import service as ledger
from app.ledger.errors import DomainError, not_found
from app.models import (
    Account,
    Canteen,
    Card,
    Device,
    OfflineException,
    OfflineLimitDefault,
    Posting,
    Ride,
    Route,
    Sale,
    Student,
    SyncRejection,
    Vehicle,
)
from app.models.offline import OPEN, REVIEWED
from app.schemas.common import DAR
from app.services.clock import clock, today_bounds  # tests patch app.services.offline.clock

OFFLINE_WINDOW = timedelta(hours=24)
CLOCK_TOLERANCE = timedelta(minutes=5)
POCKETS = ("MEALS", "TRANSIT")


# ---------------------------------------------------------------- limits


def get_defaults(session: Session) -> dict[str, int]:
    rows = session.scalars(select(OfflineLimitDefault)).all()
    found = {row.pocket: int(row.amount) for row in rows}
    return {pocket: found.get(pocket, 0) for pocket in POCKETS}


def effective_limit(card: Card, pocket: str, defaults: dict[str, int]) -> int:
    override = card.offline_limit_meals if pocket == "MEALS" else card.offline_limit_transit
    return defaults[pocket] if override is None else int(override)


# ---------------------------------------------------------------- offline taps


@dataclass(frozen=True)
class OfflineTap:
    """Where a synced tap came from, as the canteen and transit services need it."""

    seq: int
    tapped_at: datetime
    snapshot_issued_at: datetime
    synced_at: datetime


def effective_time(tap: OfflineTap) -> tuple[datetime, bool]:
    """The time a tap is recorded at, and whether the device clock looked wrong (FR-018).

    A tap later than the sync, earlier than the offline data it was decided with, or more
    than the offline window after that data, cannot be right: it is recorded at the sync time.
    """
    suspicious = (
        tap.tapped_at > tap.synced_at + CLOCK_TOLERANCE
        or tap.tapped_at < tap.snapshot_issued_at - CLOCK_TOLERANCE
        or tap.tapped_at > tap.snapshot_issued_at + OFFLINE_WINDOW
    )
    return (tap.synced_at if suspicious else tap.tapped_at), suspicious


def offline_limit_breached(
    session: Session, card: Card, pocket: str, account_id: uuid.UUID
) -> bool:
    """After an offline tap's entry is flushed: is the pocket below the card's offline floor?"""
    limit = effective_limit(card, pocket, get_defaults(session))
    return ledger.account_balance(session, account_id) < -limit


def record_exception(
    session: Session,
    *,
    device_id: uuid.UUID,
    student_id: uuid.UUID,
    codes: list[str],
    sale_id: uuid.UUID | None = None,
    ride_id: uuid.UUID | None = None,
) -> None:
    """Flag a posted offline tap (FR-017). Called inside the tap's own transaction."""
    unique = list(dict.fromkeys(codes))
    if unique:
        session.add(
            OfflineException(
                device_id=device_id,
                student_id=student_id,
                sale_id=sale_id,
                ride_id=ride_id,
                codes=unique,
            )
        )


# ---------------------------------------------------------------- admin: limits


def set_defaults(session: Session, *, meals: int, transit: int) -> dict[str, int]:
    for pocket, amount in (("MEALS", meals), ("TRANSIT", transit)):
        row = session.get(OfflineLimitDefault, pocket, with_for_update=True)
        if row is None:
            session.add(OfflineLimitDefault(pocket=pocket, amount=amount))
        else:
            row.amount = amount
    session.commit()
    return get_defaults(session)


def card_limits_view(session: Session, card: Card) -> dict:
    defaults = get_defaults(session)
    return {
        "id": card.id,
        "nfc_uid": card.nfc_uid,
        "status": card.status,
        "offline_limit_meals": card.offline_limit_meals,
        "offline_limit_transit": card.offline_limit_transit,
        "effective_offline_limit_meals": effective_limit(card, "MEALS", defaults),
        "effective_offline_limit_transit": effective_limit(card, "TRANSIT", defaults),
    }


def set_card_limits(
    session: Session, card_id: uuid.UUID, *, meals: int | None, transit: int | None
) -> dict:
    card = session.get(Card, card_id, with_for_update=True)
    if card is None:
        raise not_found("Card")
    card.offline_limit_meals = meals
    card.offline_limit_transit = transit
    session.commit()
    return card_limits_view(session, card)


# ---------------------------------------------------------------- admin: device sync status

GAPS_SHOWN = 50
LAGGING_AFTER = timedelta(hours=24)

_RECEIVED = """
    SELECT device_id, device_seq AS seq FROM sales WHERE device_seq IS NOT NULL
    UNION SELECT device_id, device_seq FROM rides WHERE device_seq IS NOT NULL
    UNION SELECT device_id, seq FROM sync_rejections
"""

_GAPS = text(
    f"""
    WITH received AS ({_RECEIVED}),
    top AS (SELECT device_id, max(seq) AS m FROM received GROUP BY device_id)
    SELECT top.device_id, top.m AS max_seq, g.s AS gap
    FROM top
    LEFT JOIN LATERAL (
        SELECT s FROM generate_series(1, top.m) AS s
        WHERE NOT EXISTS (
            SELECT 1 FROM received r WHERE r.device_id = top.device_id AND r.seq = s
        )
        ORDER BY s
    ) g ON true
    """
)


def device_sync_status(session: Session, kind: str | None = None) -> list[dict]:
    now = clock().astimezone(DAR)
    query = select(Device).order_by(Device.created_at, Device.id)
    if kind:
        query = query.where(Device.kind == kind)
    devices = session.scalars(query).all()

    max_seq: dict[uuid.UUID, int] = {}
    gaps: dict[uuid.UUID, list[int]] = {}
    for device_id, top, gap in session.execute(_GAPS):
        max_seq[device_id] = int(top)
        if gap is not None:
            gaps.setdefault(device_id, []).append(int(gap))
    rejected = dict(
        session.execute(
            select(SyncRejection.device_id, func.count()).group_by(SyncRejection.device_id)
        ).all()
    )
    open_counts = dict(
        session.execute(
            select(OfflineException.device_id, func.count())
            .where(OfflineException.status == OPEN)
            .group_by(OfflineException.device_id)
        ).all()
    )
    canteens = {c.id: c.name for c in session.scalars(select(Canteen))}
    vehicles = {
        v.id: (v.plate, code)
        for v, code in session.execute(
            select(Vehicle, Route.latra_code).outerjoin(Route, Route.id == Vehicle.route_id)
        )
    }

    out = []
    for d in devices:
        if d.kind == "CANTEEN":
            place = canteens.get(d.canteen_id, "")
        else:
            plate, code = vehicles.get(d.vehicle_id, ("", None))
            place = f"{plate} · {code}" if code else plate
        device_gaps = gaps.get(d.id, [])
        stale = d.last_sync_at is None or d.last_sync_at < now - LAGGING_AFTER
        out.append(
            {
                "id": d.id,
                "kind": d.kind,
                "label": d.label,
                "status": d.status,
                "place": place,
                "last_seen_at": d.last_seen_at,
                "last_refresh_at": d.last_refresh_at,
                "last_sync_at": d.last_sync_at,
                "reported_queue_length": d.reported_queue_length,
                "max_seq": max_seq.get(d.id, 0),
                "gaps": device_gaps[:GAPS_SHOWN],
                "gap_count": len(device_gaps),
                "rejected_count": int(rejected.get(d.id, 0)),
                "open_exceptions": int(open_counts.get(d.id, 0)),
                "lagging": d.reported_queue_length > 0 and stale,
            }
        )
    return out


# ---------------------------------------------------------------- admin: exceptions and rejections


def _day_filter(column, day: date | None):
    if day is None:
        return []
    start, end = today_bounds(datetime.combine(day, time.min, tzinfo=DAR))
    return [column >= start, column < end]


def list_exceptions(
    session: Session,
    *,
    device_id: uuid.UUID | None = None,
    day: date | None = None,
    status: str | None = None,
    page: int = 1,
    page_size: int = 20,
) -> dict:
    tapped = func.coalesce(Sale.created_at, Ride.created_at)
    query = (
        select(
            OfflineException,
            Device.label,
            Student.full_name,
            func.coalesce(Sale.total, Ride.fare).label("amount"),
            tapped.label("tapped_at"),
            func.coalesce(Sale.synced_at, Ride.synced_at).label("synced_at"),
            func.coalesce(Sale.status, Ride.status).label("record_status"),
        )
        .join(Device, Device.id == OfflineException.device_id)
        .join(Student, Student.id == OfflineException.student_id)
        .outerjoin(Sale, Sale.id == OfflineException.sale_id)
        .outerjoin(Ride, Ride.id == OfflineException.ride_id)
    )
    if device_id is not None:
        query = query.where(OfflineException.device_id == device_id)
    if status:
        query = query.where(OfflineException.status == status)
    query = query.where(*_day_filter(tapped, day))
    total = session.scalar(select(func.count()).select_from(query.subquery()))
    rows = session.execute(
        query.order_by(OfflineException.created_at.desc(), OfflineException.id.desc())
        .limit(page_size)
        .offset((page - 1) * page_size)
    ).all()
    return {
        "items": [_exception_view(*row) for row in rows],
        "page": page,
        "page_size": page_size,
        "total": int(total),
    }


def _exception_view(exc, label, name, amount, tapped_at, synced_at, record_status) -> dict:
    return {
        "id": exc.id,
        "device_id": exc.device_id,
        "device_label": label,
        "kind": "SALE" if exc.sale_id else "RIDE",
        "sale_id": exc.sale_id,
        "ride_id": exc.ride_id,
        "student_id": exc.student_id,
        "student_name": name,
        "amount": int(amount),
        "tapped_at": tapped_at,
        "synced_at": synced_at,
        "codes": list(exc.codes),
        "status": exc.status,
        "note": exc.note,
        "reviewed_at": exc.reviewed_at,
        "record_status": record_status,
    }


def review_exception(session: Session, exception_id: uuid.UUID, note: str) -> dict:
    exc = session.get(OfflineException, exception_id, with_for_update=True)
    if exc is None:
        raise not_found("Exception")
    if exc.status == REVIEWED:
        session.rollback()
        raise DomainError("ALREADY_REVIEWED", "This exception has already been reviewed")
    exc.status = REVIEWED
    exc.note = note
    exc.reviewed_at = clock().astimezone(DAR)
    session.commit()
    return _exception_by_id(session, exc.id)


def _exception_by_id(session: Session, exception_id: uuid.UUID) -> dict:
    row = session.execute(
        select(
            OfflineException,
            Device.label,
            Student.full_name,
            func.coalesce(Sale.total, Ride.fare),
            func.coalesce(Sale.created_at, Ride.created_at),
            func.coalesce(Sale.synced_at, Ride.synced_at),
            func.coalesce(Sale.status, Ride.status),
        )
        .join(Device, Device.id == OfflineException.device_id)
        .join(Student, Student.id == OfflineException.student_id)
        .outerjoin(Sale, Sale.id == OfflineException.sale_id)
        .outerjoin(Ride, Ride.id == OfflineException.ride_id)
        .where(OfflineException.id == exception_id)
    ).one()
    return _exception_view(*row)


def list_rejections(
    session: Session,
    *,
    device_id: uuid.UUID | None = None,
    day: date | None = None,
    page: int = 1,
    page_size: int = 20,
) -> dict:
    query = select(SyncRejection, Device.label).join(Device, Device.id == SyncRejection.device_id)
    if device_id is not None:
        query = query.where(SyncRejection.device_id == device_id)
    query = query.where(*_day_filter(SyncRejection.tapped_at, day))
    total = session.scalar(select(func.count()).select_from(query.subquery()))
    rows = session.execute(
        query.order_by(SyncRejection.created_at.desc(), SyncRejection.id.desc())
        .limit(page_size)
        .offset((page - 1) * page_size)
    ).all()
    items = [
        {
            "id": r.id,
            "device_id": r.device_id,
            "device_label": label,
            "client_id": r.client_id,
            "seq": r.seq,
            "tapped_at": r.tapped_at,
            "code": r.code,
            "detail": r.detail,
            "payload": r.payload,
            "created_at": r.created_at,
        }
        for r, label in rows
    ]
    return {"items": items, "page": page, "page_size": page_size, "total": int(total)}


# ---------------------------------------------------------------- admin: negative balances


def negative_balances(session: Session) -> list[dict]:
    """Students with a pocket below zero, most owed first (FR-024)."""
    meals = func.coalesce(
        func.sum(Posting.amount).filter(Account.kind == "STUDENT_MEALS"), 0
    )
    transit = func.coalesce(
        func.sum(Posting.amount).filter(Account.kind == "STUDENT_TRANSIT"), 0
    )
    rows = session.execute(
        select(Student, meals.label("meals"), transit.label("transit"))
        .join(Account, Account.student_id == Student.id)
        .join(Posting, Posting.account_id == Account.id)
        .group_by(Student.id)
        .having(or_(meals < 0, transit < 0))
        .order_by(func.least(meals, 0) + func.least(transit, 0), Student.full_name, Student.id)
    ).all()
    return [
        {
            "student_id": s.id,
            "full_name": s.full_name,
            "school_id": s.school_id,
            "class_name": s.class_name,
            "meals": int(m),
            "transit": int(t),
        }
        for s, m, t in rows
    ]
