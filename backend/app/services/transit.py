"""Daladala fares (spec 004). Daladala only: no other transit mode exists here (Principle I).

Admin set-up (operators, conductors, vehicles, routes, fares, terminals), the conductor
terminal's route view, lookup and ride, guardian caps and weekly passes, and voids.

Time: "today" is the calendar day in Africa/Dar_es_Salaam. Service functions take `now`; when
it is not given they call the module-level `clock`, which tests monkeypatch.
"""

import hashlib
import json
import uuid
from dataclasses import dataclass
from datetime import datetime, timedelta
from typing import TYPE_CHECKING

from sqlalchemy import func, select
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session

from app.ledger import service as ledger
from app.ledger.errors import DomainError, not_found
from app.models import (
    Conductor,
    Device,
    FareBand,
    JournalEntry,
    Operator,
    Posting,
    Ride,
    Route,
    RouteStage,
    Student,
    TransitPass,
    Vehicle,
)
from app.models.canteen import DALADALA_DEVICE, DEVICE_ACTIVE, POSTED, VOIDED
from app.models.ledger import FARE_PAYMENT, OPERATOR_PAYABLE, PASS_PURCHASE
from app.models.transit import PASS_DAYS
from app.schemas.common import DAR, normalise_uid
from app.services import fares
from app.services.canteen import first_name
from app.services.cards import find_card, resolve_active_card
from app.services.clock import clock, today_bounds
from app.services.device_auth import derive_secret

if TYPE_CHECKING:
    from app.services.offline import OfflineTap

RECENT_TAP_S = 120

# Constraints whose violation means a concurrent twin of this ride already committed.
_RIDE_RACE_CONSTRAINTS = (
    "uq_rides_device_client",
    "rides_journal_entry_id_key",
    "journal_entries_idempotency_key_key",
)


def _now(now: datetime | None) -> datetime:
    return (now or clock()).astimezone(DAR)


def _constraint(exc: IntegrityError) -> str | None:
    return getattr(getattr(exc.orig, "diag", None), "constraint_name", None)


def _commit_or_duplicate(session: Session, what: str, duplicates: dict[str, str]) -> None:
    """Commit; a unique violation named in `duplicates` becomes DUPLICATE with that message."""
    try:
        session.commit()
    except IntegrityError as exc:
        session.rollback()
        message = duplicates.get(_constraint(exc) or "")
        if message:
            raise DomainError("DUPLICATE", message) from None
        raise


# ---------------------------------------------------------------- admin: operators


def get_operator(session: Session, operator_id: uuid.UUID) -> Operator:
    operator = session.get(Operator, operator_id)
    if operator is None:
        raise not_found("Operator")
    return operator


def create_operator(session: Session, *, name: str, kind: str) -> Operator:
    operator = Operator(name=name, kind=kind)
    session.add(operator)
    _commit_or_duplicate(
        session, "operator", {"operators_name_key": "An operator with this name exists"}
    )
    return operator


def list_operators(session: Session) -> list[Operator]:
    return list(session.scalars(select(Operator).order_by(Operator.name)))


def operator_detail(session: Session, operator_id: uuid.UUID) -> dict:
    operator = get_operator(session, operator_id)
    vehicles = list(
        session.scalars(
            select(Vehicle).where(Vehicle.operator_id == operator.id).order_by(Vehicle.plate)
        )
    )
    return {
        "id": operator.id,
        "name": operator.name,
        "kind": operator.kind,
        "created_at": operator.created_at,
        "vehicles": vehicles,
        "conductors": list(
            session.scalars(
                select(Conductor)
                .where(Conductor.operator_id == operator.id)
                .order_by(Conductor.name, Conductor.id)
            )
        ),
        "routes": list(
            session.scalars(
                select(Route).where(Route.operator_id == operator.id).order_by(Route.latra_code)
            )
        ),
        "devices": list(
            session.scalars(
                select(Device)
                .where(Device.vehicle_id.in_([v.id for v in vehicles]))
                .order_by(Device.created_at, Device.id)
            )
        )
        if vehicles
        else [],
    }


def create_conductor(
    session: Session, *, operator_id: uuid.UUID, name: str, phone: str
) -> Conductor:
    get_operator(session, operator_id)
    conductor = Conductor(operator_id=operator_id, name=name, phone=phone)
    session.add(conductor)
    _commit_or_duplicate(
        session,
        "conductor",
        {"uq_conductors_operator_phone": "This operator already has a conductor with this phone"},
    )
    return conductor


# ---------------------------------------------------------------- admin: vehicles


def get_vehicle(session: Session, vehicle_id: uuid.UUID) -> Vehicle:
    vehicle = session.get(Vehicle, vehicle_id)
    if vehicle is None:
        raise not_found("Vehicle")
    return vehicle


def create_vehicle(session: Session, *, operator_id: uuid.UUID, plate: str) -> Vehicle:
    get_operator(session, operator_id)
    vehicle = Vehicle(operator_id=operator_id, plate=plate)
    session.add(vehicle)
    _commit_or_duplicate(
        session, "vehicle", {"vehicles_plate_key": "A vehicle with this plate exists"}
    )
    return vehicle


_UNSET = object()


def update_vehicle(
    session: Session,
    vehicle_id: uuid.UUID,
    *,
    route_id=_UNSET,
    conductor_id=_UNSET,
    active=_UNSET,
) -> Vehicle:
    """Assign a route and a conductor of the same operator, or (de)activate."""
    vehicle = get_vehicle(session, vehicle_id)
    if route_id is not _UNSET:
        if route_id is not None:
            route = session.get(Route, route_id)
            if route is None or route.operator_id != vehicle.operator_id:
                raise DomainError("VALIDATION", "The route must belong to the vehicle's operator")
        vehicle.route_id = route_id
    if conductor_id is not _UNSET:
        if conductor_id is not None:
            conductor = session.get(Conductor, conductor_id)
            if conductor is None or conductor.operator_id != vehicle.operator_id:
                raise DomainError(
                    "VALIDATION", "The conductor must belong to the vehicle's operator"
                )
        vehicle.conductor_id = conductor_id
    if active is not _UNSET and active is not None:
        vehicle.active = active
    _commit_or_duplicate(
        session, "vehicle", {"uq_vehicles_conductor": "This conductor is on another vehicle"}
    )
    return vehicle


def register_vehicle_device(
    session: Session, *, vehicle_id: uuid.UUID, label: str
) -> tuple[Device, str]:
    """A conductor terminal bound to the vehicle; its secret is shown once, never stored."""
    get_vehicle(session, vehicle_id)
    device = Device(
        kind=DALADALA_DEVICE, vehicle_id=vehicle_id, label=label, status=DEVICE_ACTIVE
    )
    session.add(device)
    session.commit()
    return device, derive_secret(device.id)


# ---------------------------------------------------------------- admin: routes


def get_route(session: Session, route_id: uuid.UUID) -> Route:
    route = session.get(Route, route_id)
    if route is None:
        raise not_found("Route")
    return route


def _replace_stages(session: Session, route: Route, names: list[str]) -> None:
    route.stages.clear()
    session.flush()  # delete the old rows before inserting seq 1..N again
    route.stages.extend(RouteStage(seq=i, name=name) for i, name in enumerate(names, start=1))


def _replace_bands(session: Session, route: Route, kind: str, bands: list[fares.Band]) -> None:
    fares.validate_bands(kind, bands)
    route.bands.clear()
    session.flush()
    route.fare_kind = kind
    route.bands.extend(
        FareBand(stages=s, adult_fare=adult, student_fare=student)
        for s, adult, student in sorted(bands)
    )


def create_route(
    session: Session,
    *,
    operator_id: uuid.UUID,
    latra_code: str,
    origin: str,
    destination: str,
    stages: list[str],
    fare: tuple[str, list[fares.Band]] | None = None,
    pass_price: int | None = None,
) -> Route:
    get_operator(session, operator_id)
    route = Route(
        operator_id=operator_id,
        latra_code=latra_code,
        origin=origin,
        destination=destination,
        pass_price=pass_price,
    )
    session.add(route)
    try:
        _replace_stages(session, route, stages)
        if fare is not None:
            _replace_bands(session, route, *fare)
        session.flush()
    except IntegrityError as exc:
        session.rollback()
        if _constraint(exc) == "uq_routes_operator_code":
            raise DomainError("DUPLICATE", "This operator already has a route with this code")
        raise
    except Exception:
        session.rollback()
        raise
    session.commit()
    return route


def set_stages(session: Session, route_id: uuid.UUID, names: list[str]) -> Route:
    route = get_route(session, route_id)
    try:
        _replace_stages(session, route, names)
        session.commit()
    except Exception:
        session.rollback()
        raise
    return route


def set_fare(session: Session, route_id: uuid.UUID, kind: str, bands: list[fares.Band]) -> Route:
    """Replace the fare. Past rides keep the fare they were charged (snapshots)."""
    route = get_route(session, route_id)
    try:
        _replace_bands(session, route, kind, bands)
        session.commit()
    except Exception:
        session.rollback()
        raise
    return route


def set_pass_price(session: Session, route_id: uuid.UUID, price: int | None) -> Route:
    route = get_route(session, route_id)
    route.pass_price = price
    session.commit()
    return route


def set_route_active(session: Session, route_id: uuid.UUID, active: bool) -> Route:
    route = get_route(session, route_id)
    route.active = active
    session.commit()
    return route


# ---------------------------------------------------------------- dev seed

SEED_STAGES = ["Kimara", "Ubungo", "Magomeni", "Posta"]
SEED_BANDS = [(1, 400, 200), (2, 600, 300), (3, 800, 400)]


def dev_seed(session: Session) -> tuple[Operator, Vehicle, Route, Device, str]:
    """Development only: the demo operator, conductor, vehicle and route (created once),
    and a newly registered device on the vehicle."""
    operator = session.scalar(select(Operator).where(Operator.name == "Demo SACCO"))
    if operator is None:
        operator = create_operator(session, name="Demo SACCO", kind="SACCO")
        conductor = create_conductor(
            session, operator_id=operator.id, name="Juma", phone="+255712000111"
        )
        route = create_route(
            session,
            operator_id=operator.id,
            latra_code="R-101",
            origin="Kimara",
            destination="Posta",
            stages=SEED_STAGES,
            fare=("STAGE", SEED_BANDS),
            pass_price=5000,
        )
        vehicle = create_vehicle(session, operator_id=operator.id, plate="T123ABC")
        update_vehicle(session, vehicle.id, route_id=route.id, conductor_id=conductor.id)
    vehicle = session.scalar(
        select(Vehicle).where(Vehicle.operator_id == operator.id).order_by(Vehicle.created_at)
    )
    route = get_route(session, vehicle.route_id)
    device, secret = register_vehicle_device(
        session, vehicle_id=vehicle.id, label=f"{vehicle.plate} conductor"
    )
    return operator, vehicle, route, device, secret


# ---------------------------------------------------------------- admin: rides


def list_rides(
    session: Session,
    *,
    operator_id: uuid.UUID | None = None,
    day=None,
    status: str | None = None,
    limit: int = 50,
    offset: int = 0,
) -> tuple[list[Ride], int]:
    """Newest first. `day` is a calendar day in Dar es Salaam."""
    query = select(Ride)
    if operator_id is not None:
        query = query.where(Ride.operator_id == operator_id)
    if day is not None:
        start, end = today_bounds(datetime.combine(day, datetime.min.time(), tzinfo=DAR))
        query = query.where(Ride.created_at >= start, Ride.created_at < end)
    if status:
        query = query.where(Ride.status == status)
    total = session.scalar(select(func.count()).select_from(query.subquery()))
    items = session.scalars(
        query.order_by(Ride.created_at.desc(), Ride.id.desc()).limit(limit).offset(offset)
    ).all()
    return list(items), int(total)


def void_ride(
    session: Session, *, ride_id: uuid.UUID, reason: str, key: str, now: datetime | None = None
) -> tuple[Ride, bool]:
    """Void a ride (research R5), keyed by the admin's Idempotency-Key.

    A paid ride is undone with a REVERSAL of its fare entry; a pass ride moved no money, so it
    is only marked VOIDED. Returns (ride, replayed). The ride row is locked first, then the
    ledger accounts.
    """
    now = _now(now)
    try:
        ride = session.scalar(
            select(Ride)
            .where(Ride.id == ride_id)
            .with_for_update()
            .execution_options(populate_existing=True)
        )
        if ride is None:
            raise not_found("Ride")
        if ride.status == VOIDED:
            if ride.void_key == key:
                session.rollback()
                return ride, True
            raise DomainError("ALREADY_VOIDED", "This ride has already been voided")

        if ride.journal_entry_id is not None:
            entry, _ = ledger.reverse_entry(
                session, key=key, entry_id=ride.journal_entry_id, reason=reason, commit=False
            )
            ride.void_entry_id = entry.id
        ride.status = VOIDED
        ride.void_key = key
        ride.void_reason = reason
        ride.voided_at = now
        session.commit()
    except Exception:
        session.rollback()
        raise
    session.refresh(ride)
    return ride, False


def ride_admin_view(session: Session, ride: Ride) -> dict:
    student = session.get(Student, ride.student_id)
    vehicle = session.get(Vehicle, ride.vehicle_id)
    operator = session.get(Operator, ride.operator_id)
    return {
        "id": ride.id,
        "client_ride_id": ride.client_ride_id,
        "status": ride.status,
        "route_code": ride.route_code,
        "boarding_stage": ride.boarding_stage,
        "alighting_stage": ride.alighting_stage,
        "stages": ride.stages,
        "fare": ride.fare,
        "paid_with": "PASS" if ride.pass_id else "FARE",
        "student_id": ride.student_id,
        "student_name": student.full_name,
        "vehicle_id": ride.vehicle_id,
        "vehicle_plate": vehicle.plate,
        "operator_id": ride.operator_id,
        "operator_name": operator.name,
        "device_id": ride.device_id,
        "journal_entry_id": ride.journal_entry_id,
        "void_entry_id": ride.void_entry_id,
        "void_reason": ride.void_reason,
        "created_at": ride.created_at,
        "voided_at": ride.voided_at,
        "offline": ride.offline,
        "device_seq": ride.device_seq,
        "synced_at": ride.synced_at,
        "device_tapped_at": ride.device_tapped_at,
    }


# ---------------------------------------------------------------- terminal: route and lookup


@dataclass
class VehicleRoute:
    vehicle: Vehicle
    operator: Operator
    conductor: Conductor | None
    route: Route | None  # None when the vehicle cannot take fares

    def require(self) -> Route:
        if self.route is None:
            raise DomainError("NO_ROUTE", "This vehicle has no route with a fare")
        return self.route


def load_vehicle_route(session: Session, device: Device) -> VehicleRoute:
    vehicle = session.get(Vehicle, device.vehicle_id)
    route = session.get(Route, vehicle.route_id) if vehicle.route_id else None
    usable = (
        route is not None
        and vehicle.active
        and route.active
        and route.fare_kind is not None
        and bool(route.bands)
    )
    return VehicleRoute(
        vehicle=vehicle,
        operator=session.get(Operator, vehicle.operator_id),
        conductor=session.get(Conductor, vehicle.conductor_id) if vehicle.conductor_id else None,
        route=route if usable else None,
    )


def _quote(route: Route, boarding_seq: int, alighting_seq: int | None) -> fares.Quote:
    return fares.quote(
        route.fare_kind,
        [(b.stages, b.adult_fare, b.student_fare) for b in route.bands],
        len(route.stages),
        boarding_seq,
        alighting_seq,
    )


def route_view(session: Session, device: Device, now: datetime | None = None) -> dict:
    vr = load_vehicle_route(session, device)
    route = vr.route
    return {
        "device": {"id": device.id, "label": device.label},
        "vehicle": {"id": vr.vehicle.id, "plate": vr.vehicle.plate},
        "operator": {"id": vr.operator.id, "name": vr.operator.name},
        "conductor": {"name": vr.conductor.name} if vr.conductor else None,
        "route": None
        if route is None
        else {
            "id": route.id,
            "latra_code": route.latra_code,
            "origin": route.origin,
            "destination": route.destination,
            "fare_kind": route.fare_kind,
            "stages": [{"seq": s.seq, "name": s.name} for s in route.stages],
            "bands": [{"stages": b.stages, "student_fare": b.student_fare} for b in route.bands],
        },
        "server_time": _now(now),
    }


def rides_today(session: Session, student_id: uuid.UUID, now: datetime) -> int:
    start, end = today_bounds(now)
    return int(
        session.scalar(
            select(func.count()).where(
                Ride.student_id == student_id,
                Ride.status == POSTED,
                Ride.created_at >= start,
                Ride.created_at < end,
            )
        )
    )


def spent_today(session: Session, student_id: uuid.UUID, now: datetime) -> int:
    start, end = today_bounds(now)
    return int(
        session.scalar(
            select(func.coalesce(func.sum(Ride.fare), 0)).where(
                Ride.student_id == student_id,
                Ride.status == POSTED,
                Ride.created_at >= start,
                Ride.created_at < end,
            )
        )
    )


def valid_pass(
    session: Session, student_id: uuid.UUID, route_id: uuid.UUID, now: datetime
) -> TransitPass | None:
    today = now.astimezone(DAR).date()
    return session.scalar(
        select(TransitPass)
        .where(
            TransitPass.student_id == student_id,
            TransitPass.route_id == route_id,
            TransitPass.valid_from <= today,
            TransitPass.valid_to >= today,
        )
        .order_by(TransitPass.valid_from)
    )


def recent_ride(
    session: Session, card_id: uuid.UUID, vehicle_id: uuid.UUID, now: datetime
) -> Ride | None:
    """A POSTED ride by this card on this vehicle within the last 120 s (a double tap)."""
    return session.scalar(
        select(Ride)
        .where(
            Ride.card_id == card_id,
            Ride.vehicle_id == vehicle_id,
            Ride.status == POSTED,
            Ride.created_at > now - timedelta(seconds=RECENT_TAP_S),
            Ride.created_at <= now,
        )
        .order_by(Ride.created_at.desc())
    )


def lookup(
    session: Session,
    device: Device,
    uid: str,
    boarding_seq: int,
    alighting_seq: int | None,
    now: datetime | None = None,
) -> dict:
    """What the conductor sees before charging, and nothing more (research R9)."""
    now = _now(now)
    route = load_vehicle_route(session, device).require()
    q = _quote(route, boarding_seq, alighting_seq)
    card, student = resolve_active_card(session, uid)
    pass_ = valid_pass(session, student.id, route.id, now)
    count = rides_today(session, student.id, now)
    spent = spent_today(session, student.id, now)
    ride_cap, spend_cap = student.transit_daily_ride_cap, student.transit_daily_spend_cap
    return {
        "first_name": first_name(student.full_name),
        "transit_balance": ledger.balances(session, student.id)["transit"],
        "stages": q.stages,
        "fare": 0 if pass_ else q.student_fare,
        "pass_valid_to": pass_.valid_to if pass_ else None,
        "rides_today": count,
        "rides_remaining_today": None if ride_cap is None else max(ride_cap - count, 0),
        "spend_remaining_today": None if spend_cap is None else max(spend_cap - spent, 0),
        "recent_tap": recent_ride(session, card.id, device.vehicle_id, now) is not None,
    }


# ---------------------------------------------------------------- terminal: the ride


def _ride_hash(card_uid: str, boarding_seq: int, alighting_seq: int | None) -> str:
    canonical = json.dumps(
        {
            "card_uid": normalise_uid(card_uid),
            "boarding_seq": boarding_seq,
            "alighting_seq": alighting_seq,
        },
        sort_keys=True,
    )
    return hashlib.sha256(canonical.encode()).hexdigest()


def _replay(
    session: Session, device_id: uuid.UUID, client_ride_id: uuid.UUID, request_hash: str
) -> Ride | None:
    ride = session.scalar(
        select(Ride)
        .where(Ride.device_id == device_id, Ride.client_ride_id == client_ride_id)
        .execution_options(populate_existing=True)
    )
    if ride is not None and ride.request_hash != request_hash:
        raise DomainError(
            "IDEMPOTENCY_CONFLICT", "Idempotency key was already used for a different ride"
        )
    return ride


def check_ride_rules(
    session: Session, *, student: Student, route: Route, fare: int, now: datetime
) -> tuple[int, TransitPass | None]:
    """A valid pass makes the ride free; then the guardian's caps (research R4 steps 7-9).

    Runs under the student row lock. Returns (fare to charge, pass used).
    """
    pass_ = valid_pass(session, student.id, route.id, now)
    if pass_ is not None:
        fare = 0
    broken = cap_violations(session, student=student, fare=fare, now=now)
    if broken:
        raise broken[0]
    return fare, pass_


def cap_violations(
    session: Session, *, student: Student, fare: int, now: datetime
) -> list[DomainError]:
    """The guardian's daily caps this ride breaks: rides, then spend (paid rides only).
    Online rides raise the first; offline sync records them (005 research R6)."""
    broken: list[DomainError] = []
    ride_cap = student.transit_daily_ride_cap
    if ride_cap is not None and rides_today(session, student.id, now) + 1 > ride_cap:
        broken.append(
            DomainError(
                "DAILY_LIMIT_EXCEEDED",
                "Daily ride limit reached",
                extra={"cap": "RIDES", "remaining_today": 0},
            )
        )

    spend_cap = student.transit_daily_spend_cap
    if fare > 0 and spend_cap is not None:
        spent = spent_today(session, student.id, now)
        if spent + fare > spend_cap:
            broken.append(
                DomainError(
                    "DAILY_LIMIT_EXCEEDED",
                    "Daily transport spending limit reached",
                    extra={"cap": "SPEND", "remaining_today": max(spend_cap - spent, 0)},
                )
            )
    return broken


def ride(
    session: Session,
    *,
    device: Device,
    card_uid: str,
    boarding_seq: int,
    alighting_seq: int | None,
    client_ride_id: uuid.UUID,
    now: datetime | None = None,
) -> tuple[Ride, bool]:
    """Charge the Transit pocket for one ride, exactly once per (device, client_ride_id).

    Returns (ride, replayed). Lock order (research R8): the student row first, then the
    ledger accounts inside post_entry.
    """
    now = _now(now)
    request_hash = _ride_hash(card_uid, boarding_seq, alighting_seq)
    existing = _replay(session, device.id, client_ride_id, request_hash)
    if existing is not None:
        return existing, True

    try:
        vr = load_vehicle_route(session, device)
        route = vr.require()
        q = _quote(route, boarding_seq, alighting_seq)
        card, student = resolve_active_card(session, card_uid)

        student = session.scalar(
            select(Student)
            .where(Student.id == student.id)
            .with_for_update()
            .execution_options(populate_existing=True)
        )
        existing = _replay(session, device.id, client_ride_id, request_hash)
        if existing is not None:
            session.rollback()
            return existing, True

        earlier = recent_ride(session, card.id, vr.vehicle.id, now)
        if earlier is not None:
            raise DomainError(
                "RECENT_TAP",
                "This card has just paid on this vehicle",
                extra={"ride_id": str(earlier.id)},
            )

        fare, pass_ = check_ride_rules(
            session, student=student, route=route, fare=q.student_fare, now=now
        )
        stages = {s.seq: s.name for s in route.stages}
        boarding = stages[boarding_seq]
        alighting = stages[alighting_seq] if alighting_seq is not None else None

        entry_id = None
        if fare > 0:
            transit = ledger.pocket_account(session, student.id, "TRANSIT")
            payable = ledger.system_account(session, OPERATOR_PAYABLE)
            arrow = f" → {alighting}" if alighting else ""
            entry, _ = ledger.post_entry(
                session,
                key=f"fare:{device.id}:{client_ride_id}",
                entry_type=FARE_PAYMENT,
                description=f"Daladala {route.latra_code}: {boarding}{arrow}",
                postings=[(transit.id, -fare), (payable.id, fare)],
                payload={
                    "device_id": device.id,
                    "client_ride_id": client_ride_id,
                    "student_id": student.id,
                    "route_id": route.id,
                    "boarding_seq": boarding_seq,
                    "alighting_seq": alighting_seq,
                    "fare": fare,
                },
                commit=False,
            )
            entry_id = entry.id

        new = Ride(
            device_id=device.id,
            vehicle_id=vr.vehicle.id,
            route_id=route.id,
            operator_id=route.operator_id,
            conductor_id=vr.vehicle.conductor_id,
            student_id=student.id,
            card_id=card.id,
            client_ride_id=client_ride_id,
            request_hash=request_hash,
            route_code=route.latra_code,
            boarding_stage=boarding,
            alighting_stage=alighting,
            stages=q.stages,
            fare=fare,
            pass_id=pass_.id if pass_ else None,
            status=POSTED,
            journal_entry_id=entry_id,
            created_at=now,
        )
        session.add(new)
        session.commit()
    except IntegrityError as exc:
        session.rollback()
        if _constraint(exc) in _RIDE_RACE_CONSTRAINTS:
            existing = _replay(session, device.id, client_ride_id, request_hash)
            if existing is not None:
                return existing, True
        raise
    except Exception:
        session.rollback()
        raise

    session.refresh(new)
    return new, False


def _stage_names(route: Route, boarding_seq: int, alighting_seq: int | None) -> tuple[str, str | None, int]:
    """Validate the stages against the route and return (boarding, alighting, stages)."""
    names = {s.seq: s.name for s in route.stages}
    if boarding_seq not in names or (alighting_seq is not None and alighting_seq not in names):
        raise DomainError("STAGE_INVALID", "This stage is not on the route")
    if alighting_seq == boarding_seq:
        raise DomainError("STAGE_INVALID", "Boarding and destination stages must differ")
    stages = 1 if alighting_seq is None else abs(alighting_seq - boarding_seq)
    alighting = names[alighting_seq] if alighting_seq is not None else None
    return names[boarding_seq], alighting, stages


def ride_offline(
    session: Session,
    *,
    device: Device,
    card_uid: str,
    route_id: uuid.UUID,
    boarding_seq: int,
    alighting_seq: int | None,
    fare: int,
    pass_id: uuid.UUID | None,
    client_ride_id: uuid.UUID,
    tap: "OfflineTap",
) -> tuple[Ride, bool]:
    """Post a ride the terminal accepted offline (005 research R6). Returns (ride, replayed).

    The ride was taken, so only a ride that cannot be recorded is refused (unknown card,
    route, stage or pass; reference conflict). It is charged the fare the conductor showed,
    on the route the terminal had; every rule it breaks here is recorded as an exception, and
    the Transit pocket may go below zero.
    """
    from app.services import offline

    request_hash = _ride_hash(card_uid, boarding_seq, alighting_seq)
    existing = _replay(session, device.id, client_ride_id, request_hash)
    if existing is not None:
        return existing, True

    when, suspicious = offline.effective_time(tap)
    when = when.astimezone(DAR)
    try:
        route = session.get(Route, route_id)
        if route is None:
            raise DomainError("STAGE_INVALID", "Route not found")
        boarding, alighting, stages = _stage_names(route, boarding_seq, alighting_seq)
        vehicle = session.get(Vehicle, device.vehicle_id)
        card, student = find_card(session, card_uid)
        student = session.scalar(
            select(Student)
            .where(Student.id == student.id)
            .with_for_update()
            .execution_options(populate_existing=True)
        )
        existing = _replay(session, device.id, client_ride_id, request_hash)
        if existing is not None:
            session.rollback()
            return existing, True

        codes: list[str] = []
        pass_ = None
        if pass_id is not None:
            pass_ = session.get(TransitPass, pass_id)
            if pass_ is None or pass_.student_id != student.id or pass_.route_id != route.id:
                raise DomainError("PASS_UNKNOWN", "This pass is not the student's pass on this route")
            day = when.date()
            if not (pass_.valid_from <= day <= pass_.valid_to):
                codes.append("PASS_INVALID")
        if card.status != "ACTIVE":
            codes.append("CARD_BLOCKED")
        if recent_ride(session, card.id, vehicle.id, when) is not None:
            codes.append("RECENT_TAP")
        codes += [e.code for e in cap_violations(session, student=student, fare=fare, now=when)]

        entry_id = None
        if fare > 0:
            transit = ledger.pocket_account(session, student.id, "TRANSIT")
            payable = ledger.system_account(session, OPERATOR_PAYABLE)
            arrow = f" → {alighting}" if alighting else ""
            entry, _ = ledger.post_entry(
                session,
                key=f"fare:{device.id}:{client_ride_id}",
                entry_type=FARE_PAYMENT,
                description=f"Daladala {route.latra_code}: {boarding}{arrow} (offline)",
                postings=[(transit.id, -fare), (payable.id, fare)],
                payload={
                    "device_id": device.id,
                    "client_ride_id": client_ride_id,
                    "student_id": student.id,
                    "route_id": route.id,
                    "boarding_seq": boarding_seq,
                    "alighting_seq": alighting_seq,
                    "fare": fare,
                },
                commit=False,
                allow_negative=True,
            )
            entry_id = entry.id
            if offline.offline_limit_breached(session, card, "TRANSIT", transit.id):
                codes.append("OFFLINE_LIMIT_EXCEEDED")
        if suspicious:
            codes.append("CLOCK_SUSPICIOUS")

        new = Ride(
            device_id=device.id,
            vehicle_id=vehicle.id,
            route_id=route.id,
            operator_id=route.operator_id,
            conductor_id=vehicle.conductor_id,
            student_id=student.id,
            card_id=card.id,
            client_ride_id=client_ride_id,
            request_hash=request_hash,
            route_code=route.latra_code,
            boarding_stage=boarding,
            alighting_stage=alighting,
            stages=stages,
            fare=fare,
            pass_id=pass_.id if pass_ else None,
            status=POSTED,
            journal_entry_id=entry_id,
            created_at=when,
            offline=True,
            device_seq=tap.seq,
            synced_at=tap.synced_at,
            device_tapped_at=tap.tapped_at if suspicious else None,
        )
        session.add(new)
        session.flush()
        offline.record_exception(
            session, device_id=device.id, student_id=student.id, codes=codes, ride_id=new.id
        )
        session.commit()
    except IntegrityError as exc:
        session.rollback()
        if _constraint(exc) in _RIDE_RACE_CONSTRAINTS:
            existing = _replay(session, device.id, client_ride_id, request_hash)
            if existing is not None:
                return existing, True
        raise
    except Exception:
        session.rollback()
        raise

    session.refresh(new)
    return new, False


# ---------------------------------------------------------------- ride views


def _balance_through(session: Session, account_id: uuid.UUID, entry_id: uuid.UUID) -> int:
    last = (
        select(func.max(Posting.id))
        .where(Posting.entry_id == entry_id, Posting.account_id == account_id)
        .scalar_subquery()
    )
    return int(
        session.scalar(
            select(func.coalesce(func.sum(Posting.amount), 0)).where(
                Posting.account_id == account_id, Posting.id <= last
            )
        )
    )


def transit_balance_after(session: Session, ride: Ride) -> int:
    """The Transit balance right after the ride's entry, stable on replay. A pass ride has no
    entry, so it reports the current balance."""
    if ride.journal_entry_id is None:
        return ledger.balances(session, ride.student_id)["transit"]
    transit = ledger.pocket_account(session, ride.student_id, "TRANSIT")
    return _balance_through(session, transit.id, ride.journal_entry_id)


def _pass_valid_to(session: Session, ride: Ride):
    if ride.pass_id is None:
        return None
    return session.scalar(select(TransitPass.valid_to).where(TransitPass.id == ride.pass_id))


def ride_view(session: Session, ride: Ride, replayed: bool = False) -> dict:
    student = session.get(Student, ride.student_id)
    return {
        "id": ride.id,
        "client_ride_id": ride.client_ride_id,
        "replayed": replayed,
        "status": ride.status,
        "route_code": ride.route_code,
        "boarding_stage": ride.boarding_stage,
        "alighting_stage": ride.alighting_stage,
        "stages": ride.stages,
        "fare": ride.fare,
        "paid_with": "PASS" if ride.pass_id else "FARE",
        "pass_valid_to": _pass_valid_to(session, ride),
        "first_name": first_name(student.full_name),
        "transit_balance_after": transit_balance_after(session, ride),
        "journal_entry_id": ride.journal_entry_id,
        "created_at": ride.created_at,
    }



# ---------------------------------------------------------------- guardian: caps, passes, overview

RECENT_RIDES = 20


def caps_view(student: Student) -> dict:
    return {
        "daily_ride_cap": student.transit_daily_ride_cap,
        "daily_spend_cap": student.transit_daily_spend_cap,
    }


def set_caps(
    session: Session, student: Student, ride_cap: int | None, spend_cap: int | None
) -> dict:
    """Any linked guardian may set the caps; the last save wins (research R7)."""
    locked = session.scalar(
        select(Student)
        .where(Student.id == student.id)
        .with_for_update()
        .execution_options(populate_existing=True)
    )
    locked.transit_daily_ride_cap = ride_cap
    locked.transit_daily_spend_cap = spend_cap
    session.commit()
    return caps_view(locked)


def pass_view(session: Session, pass_: TransitPass, now: datetime | None = None) -> dict:
    today = _now(now).date()
    route = session.get(Route, pass_.route_id)
    operator = session.get(Operator, pass_.operator_id)
    return {
        "id": pass_.id,
        "route_id": pass_.route_id,
        "route_code": route.latra_code,
        "operator_name": operator.name,
        "valid_from": pass_.valid_from,
        "valid_to": pass_.valid_to,
        "price": pass_.price,
        "active": pass_.valid_from <= today <= pass_.valid_to,
        "journal_entry_id": pass_.journal_entry_id,
    }


def _pass_by_key(session: Session, entry_key: str) -> TransitPass | None:
    return session.scalar(
        select(TransitPass)
        .join(JournalEntry, JournalEntry.id == TransitPass.journal_entry_id)
        .where(JournalEntry.idempotency_key == entry_key)
    )


def _pass_replay(
    session: Session, entry_key: str, student_id: uuid.UUID, route_id: uuid.UUID
) -> TransitPass | None:
    existing = _pass_by_key(session, entry_key)
    if existing is None:
        return None
    if existing.student_id != student_id or existing.route_id != route_id:
        raise DomainError(
            "IDEMPOTENCY_CONFLICT", "Idempotency key was already used for a different request"
        )
    return existing


def buy_pass(
    session: Session,
    *,
    student: Student,
    route_id: uuid.UUID,
    key: str,
    now: datetime | None = None,
) -> tuple[TransitPass, bool]:
    """Buy a 7-day pass for one route from the Transit pocket (research R6).

    Returns (pass, replayed). Locks the student row first, then the accounts in post_entry.
    """
    now = _now(now)
    entry_key = f"pass:{key}"
    existing = _pass_replay(session, entry_key, student.id, route_id)
    if existing is not None:
        return existing, True

    route = session.get(Route, route_id)
    if route is None or not route.active:
        raise not_found("Route")
    if route.pass_price is None:
        raise DomainError("NO_PASS_PRICE", "This route has no weekly pass")

    try:
        session.scalar(
            select(Student)
            .where(Student.id == student.id)
            .with_for_update()
            .execution_options(populate_existing=True)
        )
        existing = _pass_replay(session, entry_key, student.id, route_id)
        if existing is not None:
            session.rollback()
            return existing, True

        valid_from = now.date()
        valid_to = valid_from + timedelta(days=PASS_DAYS - 1)
        overlap = session.scalar(
            select(TransitPass.id).where(
                TransitPass.student_id == student.id,
                TransitPass.route_id == route.id,
                TransitPass.valid_from <= valid_to,
                TransitPass.valid_to >= valid_from,
            )
        )
        if overlap is not None:
            raise DomainError("PASS_ACTIVE", "A pass for this route is already active")

        transit = ledger.pocket_account(session, student.id, "TRANSIT")
        payable = ledger.system_account(session, OPERATOR_PAYABLE)
        entry, _ = ledger.post_entry(
            session,
            key=entry_key,
            entry_type=PASS_PURCHASE,
            description=f"Weekly pass {route.latra_code}",
            postings=[(transit.id, -route.pass_price), (payable.id, route.pass_price)],
            payload={
                "student_id": student.id,
                "route_id": route.id,
                "price": route.pass_price,
                "valid_from": valid_from.isoformat(),
            },
            commit=False,
        )
        new = TransitPass(
            student_id=student.id,
            route_id=route.id,
            operator_id=route.operator_id,
            valid_from=valid_from,
            valid_to=valid_to,
            price=route.pass_price,
            journal_entry_id=entry.id,
        )
        session.add(new)
        session.commit()
    except IntegrityError as exc:
        session.rollback()
        if _constraint(exc) in (
            "transit_passes_journal_entry_id_key",
            "journal_entries_idempotency_key_key",
        ):
            existing = _pass_replay(session, entry_key, student.id, route_id)
            if existing is not None:
                return existing, True
        raise
    except Exception:
        session.rollback()
        raise

    session.refresh(new)
    return new, False


def pass_bought_view(session: Session, pass_: TransitPass, replayed: bool) -> dict:
    transit = ledger.pocket_account(session, pass_.student_id, "TRANSIT")
    return {
        **pass_view(session, pass_),
        "transit_balance_after": _balance_through(session, transit.id, pass_.journal_entry_id),
        "replayed": replayed,
    }


def transit_overview(session: Session, student: Student, now: datetime | None = None) -> dict:
    now = _now(now)
    passes = session.scalars(
        select(TransitPass)
        .where(TransitPass.student_id == student.id)
        .order_by(TransitPass.valid_from.desc(), TransitPass.created_at.desc())
    ).all()
    rides = session.scalars(
        select(Ride)
        .where(Ride.student_id == student.id)
        .order_by(Ride.created_at.desc(), Ride.id.desc())
        .limit(RECENT_RIDES)
    ).all()
    routes = session.execute(
        select(Route, Operator.name)
        .join(Operator, Operator.id == Route.operator_id)
        .where(Route.active.is_(True), Route.pass_price.is_not(None))
        .order_by(Route.latra_code, Operator.name)
    ).all()
    return {
        "transit_balance": ledger.balances(session, student.id)["transit"],
        "caps": caps_view(student),
        "today": {
            "rides": rides_today(session, student.id, now),
            "spent": spent_today(session, student.id, now),
        },
        "passes": [pass_view(session, p, now) for p in passes],
        "recent_rides": [
            {
                "created_at": r.created_at,
                "route_code": r.route_code,
                "boarding_stage": r.boarding_stage,
                "alighting_stage": r.alighting_stage,
                "fare": r.fare,
                "paid_with": "PASS" if r.pass_id else "FARE",
                "status": r.status,
            }
            for r in rides
        ],
        "pass_routes": [
            {
                "id": route.id,
                "latra_code": route.latra_code,
                "origin": route.origin,
                "destination": route.destination,
                "operator_name": operator_name,
                "pass_price": route.pass_price,
            }
            for route, operator_name in routes
        ],
    }
