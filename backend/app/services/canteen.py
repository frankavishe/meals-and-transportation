"""Canteen point of sale (spec 003).

Admin set-up (canteens, sessions, menu, devices), the terminal's menu and lookup, the sale
itself (`charge`) with the school's meal rules, guardian settings, and voids.

Time: every "today" and every session match uses Africa/Dar_es_Salaam (research R5). Service
functions take `now`; when it is not given they call the module-level `clock()`, which tests
can monkeypatch.
"""

import hashlib
import json
import uuid
from datetime import date, datetime, time
from typing import TYPE_CHECKING

from sqlalchemy import func, select
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session

from app.ledger import service as ledger
from app.ledger.errors import DomainError, not_found
from app.models import (
    Canteen,
    Card,
    Device,
    JournalEntry,
    MealSession,
    MenuItem,
    Posting,
    Sale,
    SaleItem,
    School,
    Student,
    StudentAllergen,
)
from app.models.canteen import (
    ALLERGENS,
    CANTEEN_DEVICE,
    DEVICE_ACTIVE,
    DEVICE_REVOKED,
    POSTED,
    VOIDED,
)
from app.models.ledger import MEAL_PURCHASE, MERCHANT_PAYABLE
from app.schemas.common import DAR, normalise_uid
from app.services.cards import find_card, resolve_active_card
from app.services.clock import clock, today_bounds
from app.services.device_auth import derive_secret

if TYPE_CHECKING:
    from app.services.offline import OfflineTap

# Constraints whose violation means a concurrent twin of this sale already committed.
_SALE_RACE_CONSTRAINTS = (
    "uq_sales_device_client",
    "sales_journal_entry_id_key",
    "journal_entries_idempotency_key_key",
)


def _now(now: datetime | None) -> datetime:
    return (now or clock()).astimezone(DAR)


def _constraint(exc: IntegrityError) -> str | None:
    return getattr(getattr(exc.orig, "diag", None), "constraint_name", None)


# ---------------------------------------------------------------- admin: canteens


def get_canteen(session: Session, canteen_id: uuid.UUID) -> Canteen:
    canteen = session.get(Canteen, canteen_id)
    if canteen is None:
        raise not_found("Canteen")
    return canteen


def create_canteen(session: Session, *, school_id: uuid.UUID, name: str) -> Canteen:
    if session.get(School, school_id) is None:
        raise not_found("School")
    canteen = Canteen(school_id=school_id, name=name)
    session.add(canteen)
    try:
        session.commit()
    except IntegrityError as exc:
        session.rollback()
        raise DomainError("DUPLICATE", "This school already has a canteen with that name") from exc
    return canteen


def list_canteens(session: Session, school_id: uuid.UUID | None = None) -> list[Canteen]:
    query = select(Canteen)
    if school_id is not None:
        query = query.where(Canteen.school_id == school_id)
    return list(session.scalars(query.order_by(Canteen.name, Canteen.id)))


def canteen_detail(session: Session, canteen_id: uuid.UUID) -> dict:
    """The canteen with its sessions, all items (inactive too) and devices. Never secrets."""
    canteen = get_canteen(session, canteen_id)
    items = session.scalars(
        select(MenuItem).where(MenuItem.canteen_id == canteen.id).order_by(MenuItem.name)
    ).all()
    return {
        "id": canteen.id,
        "school_id": canteen.school_id,
        "name": canteen.name,
        "created_at": canteen.created_at,
        "sessions": sessions_of(session, canteen.id),
        "items": list(items),
        "devices": list_devices(session, canteen.id),
    }


def set_school_limit(session: Session, school_id: uuid.UUID, limit: int | None) -> School:
    school = session.get(School, school_id, with_for_update=True)
    if school is None:
        raise not_found("School")
    school.daily_meal_limit = limit
    session.commit()
    return school


# ---------------------------------------------------------------- admin: sessions


def _check_overlap(
    session: Session,
    canteen_id: uuid.UUID,
    start: time,
    end: time,
    except_id: uuid.UUID | None = None,
) -> None:
    query = select(MealSession).where(
        MealSession.canteen_id == canteen_id,
        MealSession.start_time < end,
        MealSession.end_time > start,
    )
    if except_id is not None:
        query = query.where(MealSession.id != except_id)
    clash = session.scalar(query.limit(1))
    if clash is not None:
        raise DomainError("SESSION_OVERLAP", f"Session overlaps {clash.code}")


def create_session(
    session: Session, *, canteen_id: uuid.UUID, code: str, start_time: time, end_time: time
) -> MealSession:
    get_canteen(session, canteen_id)
    if start_time >= end_time:
        raise DomainError("VALIDATION", "start_time must be before end_time")
    _check_overlap(session, canteen_id, start_time, end_time)
    meal_session = MealSession(
        canteen_id=canteen_id, code=code, start_time=start_time, end_time=end_time
    )
    session.add(meal_session)
    try:
        session.commit()
    except IntegrityError as exc:
        session.rollback()
        raise DomainError("DUPLICATE", f"Session code {code} already exists") from exc
    return meal_session


def _get_session(session: Session, session_id: uuid.UUID) -> MealSession:
    meal_session = session.get(MealSession, session_id, with_for_update=True)
    if meal_session is None:
        raise not_found("Session")
    return meal_session


def update_session(
    session: Session,
    session_id: uuid.UUID,
    *,
    start_time: time | None = None,
    end_time: time | None = None,
) -> MealSession:
    try:
        meal_session = _get_session(session, session_id)
        start = start_time or meal_session.start_time
        end = end_time or meal_session.end_time
        if start >= end:
            raise DomainError("VALIDATION", "start_time must be before end_time")
        _check_overlap(session, meal_session.canteen_id, start, end, except_id=meal_session.id)
        meal_session.start_time, meal_session.end_time = start, end
        session.commit()
    except Exception:
        session.rollback()
        raise
    return meal_session


def delete_session(session: Session, session_id: uuid.UUID) -> None:
    """Past sales keep their `session_code` text, so a session can simply go."""
    session.delete(_get_session(session, session_id))
    session.commit()


# ---------------------------------------------------------------- admin: menu


def create_item(
    session: Session,
    *,
    canteen_id: uuid.UUID,
    name: str,
    price: int,
    is_meal: bool = False,
    allergens: list[str] | tuple = (),
) -> MenuItem:
    get_canteen(session, canteen_id)
    item = MenuItem(
        canteen_id=canteen_id, name=name, price=price, is_meal=is_meal, allergens=list(allergens)
    )
    session.add(item)
    session.commit()
    return item


def update_item(session: Session, item_id: uuid.UUID, **changes) -> MenuItem:
    """Partial update; items are deactivated rather than deleted (sales reference them)."""
    item = session.get(MenuItem, item_id, with_for_update=True)
    if item is None:
        raise not_found("Menu item")
    for field, value in changes.items():
        setattr(item, field, list(value) if field == "allergens" else value)
    session.commit()
    session.refresh(item)
    return item


# ---------------------------------------------------------------- admin: devices


def register_device(session: Session, *, canteen_id: uuid.UUID, label: str) -> tuple[Device, str]:
    """Create a device and return it with its secret, which is shown once and never stored."""
    get_canteen(session, canteen_id)
    device = Device(kind=CANTEEN_DEVICE, canteen_id=canteen_id, label=label, status=DEVICE_ACTIVE)
    session.add(device)
    session.commit()
    return device, derive_secret(device.id)


def list_devices(
    session: Session, canteen_id: uuid.UUID | None = None, kind: str | None = None
) -> list[Device]:
    query = select(Device)
    if canteen_id is not None:
        query = query.where(Device.canteen_id == canteen_id)
    if kind is not None:
        query = query.where(Device.kind == kind)
    return list(session.scalars(query.order_by(Device.created_at, Device.id)))


def revoke_device(session: Session, device_id: uuid.UUID, now: datetime | None = None) -> Device:
    """ACTIVE -> REVOKED, final. Revoking again changes nothing."""
    device = session.get(Device, device_id, with_for_update=True)
    if device is None:
        raise not_found("Device")
    if device.status != DEVICE_REVOKED:
        device.status = DEVICE_REVOKED
        device.revoked_at = _now(now)
    session.commit()
    return device


# ---------------------------------------------------------------- dev seed

SEED_SESSIONS = (("BREAKFAST", time(6), time(9)), ("LUNCH", time(11), time(15)))
SEED_ITEMS = (
    ("Wali maharage", 1500, True, ()),
    ("Chai na chapati", 800, True, ("WHEAT", "MILK")),
    ("Peanut bar", 300, False, ("PEANUT",)),
    ("Juice", 500, False, ()),
)


def dev_seed(session: Session, school_id: uuid.UUID) -> tuple[Canteen, Device, str]:
    """Development only: the school's first canteen (created with sessions and items if it
    has none) and a newly registered device."""
    if session.get(School, school_id) is None:
        raise not_found("School")
    canteen = session.scalar(
        select(Canteen).where(Canteen.school_id == school_id).order_by(Canteen.created_at)
    )
    if canteen is None:
        canteen = create_canteen(session, school_id=school_id, name="Main canteen")
        for code, start, end in SEED_SESSIONS:
            create_session(
                session, canteen_id=canteen.id, code=code, start_time=start, end_time=end
            )
        for name, price, is_meal, allergens in SEED_ITEMS:
            create_item(
                session,
                canteen_id=canteen.id,
                name=name,
                price=price,
                is_meal=is_meal,
                allergens=allergens,
            )
    device, secret = register_device(session, canteen_id=canteen.id, label="Demo terminal")
    return canteen, device, secret


# ---------------------------------------------------------------- time and helpers


def current_session(
    session: Session, canteen_id: uuid.UUID, now: datetime | None = None
) -> MealSession | None:
    local = _now(now).time()
    return session.scalar(
        select(MealSession).where(
            MealSession.canteen_id == canteen_id,
            MealSession.start_time <= local,
            MealSession.end_time > local,
        )
    )


def sessions_of(session: Session, canteen_id: uuid.UUID) -> list[MealSession]:
    return list(
        session.scalars(
            select(MealSession)
            .where(MealSession.canteen_id == canteen_id)
            .order_by(MealSession.start_time)
        )
    )


def first_name(full_name: str) -> str:
    parts = full_name.split()
    return parts[0] if parts else ""


def resolve_card(session: Session, uid: str, canteen: Canteen) -> tuple[Card, Student]:
    """The card's student, or the refusal the terminal shows (same codes for lookup and sale)."""
    card, student = resolve_active_card(session, uid)
    if student.school_id != canteen.school_id:
        raise DomainError("WRONG_SCHOOL", "This card belongs to another school")
    return card, student


def effective_limit(student: Student) -> int | None:
    """The lower of the school default and the guardian's limit, or None for no limit."""
    limits = [
        v for v in (student.school.daily_meal_limit, student.guardian_daily_meal_limit)
        if v is not None
    ]
    return min(limits) if limits else None


def spent_today(session: Session, student_id: uuid.UUID, now: datetime) -> int:
    start, end = today_bounds(now)
    return int(
        session.scalar(
            select(func.coalesce(func.sum(Sale.total), 0)).where(
                Sale.student_id == student_id,
                Sale.status == POSTED,
                Sale.created_at >= start,
                Sale.created_at < end,
            )
        )
    )


def meals_taken(
    session: Session, student_id: uuid.UUID, session_code: str | None, now: datetime
) -> int:
    """Meal items bought today in this session (POSTED sales only)."""
    if session_code is None:
        return 0
    start, end = today_bounds(now)
    return int(
        session.scalar(
            select(func.coalesce(func.sum(SaleItem.qty), 0))
            .join(Sale, Sale.id == SaleItem.sale_id)
            .where(
                Sale.student_id == student_id,
                Sale.status == POSTED,
                Sale.session_code == session_code,
                Sale.created_at >= start,
                Sale.created_at < end,
                SaleItem.is_meal.is_(True),
            )
        )
    )


# ---------------------------------------------------------------- guardian settings


def canteen_settings(session: Session, student: Student) -> dict:
    allergens = session.scalars(
        select(StudentAllergen.allergen).where(StudentAllergen.student_id == student.id)
    ).all()
    order = {a: i for i, a in enumerate(ALLERGENS)}
    return {
        "allergens": sorted(allergens, key=order.__getitem__),
        "guardian_daily_meal_limit": student.guardian_daily_meal_limit,
        "school_daily_meal_limit": student.school.daily_meal_limit,
        "effective_daily_meal_limit": effective_limit(student),
        "allergen_options": list(ALLERGENS),
    }


def _lock_student(session: Session, student_id: uuid.UUID) -> Student:
    # The same lock a sale takes, so a sale never sees half of an update.
    return session.scalar(
        select(Student)
        .where(Student.id == student_id)
        .with_for_update()
        .execution_options(populate_existing=True)
    )


def set_allergens(session: Session, student: Student, allergens: list[str]) -> dict:
    """Replace the student's allergen set in one transaction."""
    try:
        _lock_student(session, student.id)
        session.query(StudentAllergen).filter(StudentAllergen.student_id == student.id).delete()
        session.add_all(StudentAllergen(student_id=student.id, allergen=a) for a in allergens)
        session.commit()
    except Exception:
        session.rollback()
        raise
    return canteen_settings(session, student)


def set_guardian_limit(session: Session, student: Student, limit: int | None) -> dict:
    """Any linked guardian may set it; the last write wins."""
    locked = _lock_student(session, student.id)
    locked.guardian_daily_meal_limit = limit
    session.commit()
    return canteen_settings(session, locked)


# ---------------------------------------------------------------- terminal: menu and lookup


def _brief(meal_session: MealSession | None) -> dict | None:
    if meal_session is None:
        return None
    return {
        "code": meal_session.code,
        "start_time": meal_session.start_time,
        "end_time": meal_session.end_time,
    }


def menu(session: Session, device: Device, now: datetime | None = None) -> dict:
    now = _now(now)
    canteen = get_canteen(session, device.canteen_id)
    items = session.scalars(
        select(MenuItem)
        .where(MenuItem.canteen_id == canteen.id, MenuItem.active.is_(True))
        .order_by(MenuItem.is_meal.desc(), MenuItem.name)
    ).all()
    return {
        "canteen": {"id": canteen.id, "name": canteen.name},
        "device": {"id": device.id, "label": device.label},
        "current_session": _brief(current_session(session, canteen.id, now)),
        "sessions": [_brief(s) for s in sessions_of(session, canteen.id)],
        "items": [
            {"id": i.id, "name": i.name, "price": i.price, "is_meal": i.is_meal} for i in items
        ],
        "server_time": now,
    }


def lookup(session: Session, device: Device, uid: str, now: datetime | None = None) -> dict:
    """What the cashier sees before charging, and nothing more (research R9)."""
    now = _now(now)
    canteen = get_canteen(session, device.canteen_id)
    _, student = resolve_card(session, uid, canteen)
    current = current_session(session, canteen.id, now)
    limit = effective_limit(student)
    spent = spent_today(session, student.id, now)
    code = current.code if current else None
    return {
        "first_name": first_name(student.full_name),
        "class_name": student.class_name,
        "meals_balance": ledger.balances(session, student.id)["meals"],
        "daily_limit": limit,
        "spent_today": spent,
        "remaining_today": None if limit is None else max(limit - spent, 0),
        "current_session": code,
        "meal_taken_this_session": meals_taken(session, student.id, code, now) > 0,
    }


# ---------------------------------------------------------------- terminal: the sale

Lines = list[tuple[uuid.UUID, int]]


def _sale_hash(card_uid: str, items: Lines) -> str:
    canonical = json.dumps(
        {
            "card_uid": normalise_uid(card_uid),
            "items": sorted([str(item_id), qty] for item_id, qty in items),
        },
        sort_keys=True,
    )
    return hashlib.sha256(canonical.encode()).hexdigest()


def _replay(
    session: Session, device_id: uuid.UUID, client_sale_id: uuid.UUID, request_hash: str
) -> Sale | None:
    sale = session.scalar(
        select(Sale)
        .where(Sale.device_id == device_id, Sale.client_sale_id == client_sale_id)
        .execution_options(populate_existing=True)
    )
    if sale is not None and sale.request_hash != request_hash:
        raise DomainError(
            "IDEMPOTENCY_CONFLICT", "Idempotency key was already used for a different sale"
        )
    return sale


def _load_items(
    session: Session, canteen_id: uuid.UUID, items: Lines, allow_inactive: bool = False
) -> list[tuple[MenuItem, int]]:
    """The cart's menu items. Offline sync passes `allow_inactive`: an item deactivated after
    the terminal's last refresh was still sold (005)."""
    ids = [item_id for item_id, _ in items]
    found = {i.id: i for i in session.scalars(select(MenuItem).where(MenuItem.id.in_(ids)))}
    lines = []
    for item_id, qty in items:
        item = found.get(item_id)
        if item is None or (not item.active and not allow_inactive) or item.canteen_id != canteen_id:
            raise DomainError(
                "ITEM_UNAVAILABLE",
                "An item is not available",
                extra={"menu_item_id": str(item_id)},
            )
        lines.append((item, qty))
    return lines


def check_rules(
    session: Session,
    *,
    student: Student,
    lines: list[tuple[MenuItem, int]],
    total: int,
    current: MealSession | None,
    now: datetime,
) -> None:
    """The school's meal rules; the first one broken is raised (online sales)."""
    broken = sale_violations(
        session, student=student, lines=lines, total=total, current=current, now=now
    )
    if broken:
        raise broken[0]


def sale_violations(
    session: Session,
    *,
    student: Student,
    lines: list[tuple[MenuItem, int]],
    total: int,
    current: MealSession | None,
    now: datetime,
) -> list[DomainError]:
    """Every meal rule the sale breaks, in this order: allergens, session, one meal, daily
    limit. Online sales raise the first; offline sync records them all (005 research R6).

    Runs under the student row lock, so concurrent sales for one student see each other.
    """
    broken: list[DomainError] = []
    marked = set(
        session.scalars(
            select(StudentAllergen.allergen).where(StudentAllergen.student_id == student.id)
        )
    )
    for item, _ in lines:
        if marked.intersection(item.allergens):
            # Never name the allergen: the cashier only learns which item to take back.
            broken.append(
                DomainError(
                    "ITEM_NOT_ALLOWED",
                    "An item is not allowed for this student",
                    extra={"menu_item_id": str(item.id)},
                )
            )
            break

    meal_qty = sum(qty for item, qty in lines if item.is_meal)
    if meal_qty:
        if current is None:
            broken.append(
                DomainError("NO_MEAL_SESSION", "Meals are sold only during a meal session")
            )
        elif meals_taken(session, student.id, current.code, now) + meal_qty > 1:
            broken.append(DomainError("MEAL_ALREADY_TAKEN", "Meal already taken this session"))

    limit = effective_limit(student)
    if limit is not None:
        spent = spent_today(session, student.id, now)
        if spent + total > limit:
            broken.append(
                DomainError(
                    "DAILY_LIMIT_EXCEEDED",
                    "This sale would exceed the daily limit",
                    extra={"remaining_today": max(limit - spent, 0)},
                )
            )
    return broken


def charge(
    session: Session,
    *,
    device: Device,
    card_uid: str,
    items: Lines,
    client_sale_id: uuid.UUID,
    now: datetime | None = None,
) -> tuple[Sale, bool]:
    """Charge the Meals pocket for a cart, exactly once per (device, client_sale_id).

    Returns (sale, replayed). Lock order (research R1): the student row first, then the
    ledger accounts inside post_entry.
    """
    now = _now(now)
    request_hash = _sale_hash(card_uid, items)
    existing = _replay(session, device.id, client_sale_id, request_hash)
    if existing is not None:
        return existing, True

    try:
        canteen = get_canteen(session, device.canteen_id)
        card, student = resolve_card(session, card_uid, canteen)
        # Lock the student (research R1) and re-read it, so the guardian limit is current.
        student = session.scalar(
            select(Student)
            .where(Student.id == student.id)
            .with_for_update()
            .execution_options(populate_existing=True)
        )
        # A concurrent twin may have committed while we waited for the lock.
        existing = _replay(session, device.id, client_sale_id, request_hash)
        if existing is not None:
            session.rollback()
            return existing, True

        lines = _load_items(session, canteen.id, items)
        total = sum(item.price * qty for item, qty in lines)
        current = current_session(session, canteen.id, now)
        check_rules(session, student=student, lines=lines, total=total, current=current, now=now)

        meals = ledger.pocket_account(session, student.id, "MEALS")
        merchant = ledger.system_account(session, MERCHANT_PAYABLE)
        entry, _ = ledger.post_entry(
            session,
            key=f"meal:{device.id}:{client_sale_id}",
            entry_type=MEAL_PURCHASE,
            description=f"Canteen: {canteen.name}",
            postings=[(meals.id, -total), (merchant.id, total)],
            payload={
                "device_id": device.id,
                "client_sale_id": client_sale_id,
                "student_id": student.id,
                "items": sorted([str(item.id), qty] for item, qty in lines),
                "total": total,
            },
            commit=False,
        )
        sale = Sale(
            device_id=device.id,
            canteen_id=canteen.id,
            student_id=student.id,
            card_id=card.id,
            client_sale_id=client_sale_id,
            request_hash=request_hash,
            total=total,
            session_code=current.code if current else None,
            status=POSTED,
            journal_entry_id=entry.id,
            created_at=now,
        )
        session.add(sale)
        session.flush()
        session.add_all(
            SaleItem(
                sale_id=sale.id,
                menu_item_id=item.id,
                name=item.name,
                unit_price=item.price,
                is_meal=item.is_meal,
                qty=qty,
            )
            for item, qty in lines
        )
        session.commit()
    except IntegrityError as exc:
        session.rollback()
        if _constraint(exc) in _SALE_RACE_CONSTRAINTS:
            existing = _replay(session, device.id, client_sale_id, request_hash)
            if existing is not None:
                return existing, True
        raise
    except Exception:
        session.rollback()
        raise

    session.refresh(sale)
    return sale, False


def charge_offline(
    session: Session,
    *,
    device: Device,
    card_uid: str,
    items: list[tuple[uuid.UUID, int, int]],
    client_sale_id: uuid.UUID,
    tap: "OfflineTap",
) -> tuple[Sale, bool]:
    """Post a sale the terminal accepted offline (005 research R6). Returns (sale, replayed).

    The food was served, so only a sale that cannot be recorded is refused (unknown card or
    item, reference conflict). Every rule it breaks here is recorded as an exception, and the
    Meals pocket may go below zero. Same idempotency as `charge`: an online twin is a replay.
    """
    from app.services import offline

    request_hash = _sale_hash(card_uid, [(item_id, qty) for item_id, qty, _ in items])
    existing = _replay(session, device.id, client_sale_id, request_hash)
    if existing is not None:
        return existing, True

    when, suspicious = offline.effective_time(tap)
    when = when.astimezone(DAR)
    prices = {item_id: price for item_id, _, price in items}
    try:
        canteen = get_canteen(session, device.canteen_id)
        card, student = find_card(session, card_uid)
        student = session.scalar(
            select(Student)
            .where(Student.id == student.id)
            .with_for_update()
            .execution_options(populate_existing=True)
        )
        existing = _replay(session, device.id, client_sale_id, request_hash)
        if existing is not None:
            session.rollback()
            return existing, True

        lines = _load_items(
            session, canteen.id, [(item_id, qty) for item_id, qty, _ in items], allow_inactive=True
        )
        total = sum(prices[item.id] * qty for item, qty in lines)
        current = current_session(session, canteen.id, when)

        codes: list[str] = []
        if card.status != "ACTIVE":
            codes.append("CARD_BLOCKED")
        if student.school_id != canteen.school_id:
            codes.append("WRONG_SCHOOL")
        codes += [
            e.code
            for e in sale_violations(
                session, student=student, lines=lines, total=total, current=current, now=when
            )
        ]

        meals = ledger.pocket_account(session, student.id, "MEALS")
        merchant = ledger.system_account(session, MERCHANT_PAYABLE)
        entry, _ = ledger.post_entry(
            session,
            key=f"meal:{device.id}:{client_sale_id}",
            entry_type=MEAL_PURCHASE,
            description=f"Canteen: {canteen.name} (offline)",
            postings=[(meals.id, -total), (merchant.id, total)],
            payload={
                "device_id": device.id,
                "client_sale_id": client_sale_id,
                "student_id": student.id,
                "items": sorted([str(item.id), qty] for item, qty in lines),
                "total": total,
            },
            commit=False,
            allow_negative=True,
        )
        if offline.offline_limit_breached(session, card, "MEALS", meals.id):
            codes.append("OFFLINE_LIMIT_EXCEEDED")
        if suspicious:
            codes.append("CLOCK_SUSPICIOUS")

        sale = Sale(
            device_id=device.id,
            canteen_id=canteen.id,
            student_id=student.id,
            card_id=card.id,
            client_sale_id=client_sale_id,
            request_hash=request_hash,
            total=total,
            session_code=current.code if current else None,
            status=POSTED,
            journal_entry_id=entry.id,
            created_at=when,
            offline=True,
            device_seq=tap.seq,
            synced_at=tap.synced_at,
            device_tapped_at=tap.tapped_at if suspicious else None,
        )
        session.add(sale)
        session.flush()
        session.add_all(
            SaleItem(
                sale_id=sale.id,
                menu_item_id=item.id,
                name=item.name,
                unit_price=prices[item.id],
                is_meal=item.is_meal,
                qty=qty,
            )
            for item, qty in lines
        )
        offline.record_exception(
            session, device_id=device.id, student_id=student.id, codes=codes, sale_id=sale.id
        )
        session.commit()
    except IntegrityError as exc:
        session.rollback()
        if _constraint(exc) in _SALE_RACE_CONSTRAINTS:
            existing = _replay(session, device.id, client_sale_id, request_hash)
            if existing is not None:
                return existing, True
        raise
    except Exception:
        session.rollback()
        raise

    session.refresh(sale)
    return sale, False


# ---------------------------------------------------------------- admin: sales and voids


def list_sales(
    session: Session,
    *,
    canteen_id: uuid.UUID | None = None,
    day: date | None = None,
    status: str | None = None,
    page: int = 1,
    page_size: int = 20,
) -> tuple[list[Sale], int]:
    """Newest first. `day` is a calendar day in Dar es Salaam."""
    query = select(Sale)
    if canteen_id is not None:
        query = query.where(Sale.canteen_id == canteen_id)
    if day is not None:
        start, end = today_bounds(datetime.combine(day, time.min, tzinfo=DAR))
        query = query.where(Sale.created_at >= start, Sale.created_at < end)
    if status:
        query = query.where(Sale.status == status)
    total = session.scalar(select(func.count()).select_from(query.subquery()))
    items = session.scalars(
        query.order_by(Sale.created_at.desc(), Sale.id.desc())
        .limit(page_size)
        .offset((page - 1) * page_size)
    ).all()
    return list(items), int(total)


def void_sale(
    session: Session, *, sale_id: uuid.UUID, reason: str, key: str, now: datetime | None = None
) -> tuple[Sale, bool]:
    """Void a sale with a REVERSAL of its entry, keyed by the admin's Idempotency-Key.

    Returns (sale, replayed). The sale row is locked first, then the ledger accounts.
    """
    now = _now(now)
    try:
        sale = session.scalar(
            select(Sale)
            .where(Sale.id == sale_id)
            .with_for_update()
            .execution_options(populate_existing=True)
        )
        if sale is None:
            raise not_found("Sale")
        if sale.status == VOIDED:
            void_key = session.scalar(
                select(JournalEntry.idempotency_key).where(JournalEntry.id == sale.void_entry_id)
            )
            if void_key == key:
                session.rollback()
                return sale, True
            raise DomainError("ALREADY_VOIDED", "This sale has already been voided")

        entry, _ = ledger.reverse_entry(
            session, key=key, entry_id=sale.journal_entry_id, reason=reason, commit=False
        )
        sale.status = VOIDED
        sale.void_entry_id = entry.id
        sale.void_reason = reason
        sale.voided_at = now
        session.commit()
    except Exception:
        session.rollback()
        raise
    session.refresh(sale)
    return sale, False


# ---------------------------------------------------------------- sale views


def meals_balance_after(session: Session, sale: Sale) -> int:
    """The Meals balance right after the sale's entry (stable on replay)."""
    meals = ledger.pocket_account(session, sale.student_id, "MEALS")
    last = select(func.max(Posting.id)).where(
        Posting.entry_id == sale.journal_entry_id, Posting.account_id == meals.id
    ).scalar_subquery()
    return int(
        session.scalar(
            select(func.coalesce(func.sum(Posting.amount), 0)).where(
                Posting.account_id == meals.id, Posting.id <= last
            )
        )
    )


def sale_view(session: Session, sale: Sale, replayed: bool = False) -> dict:
    student = session.get(Student, sale.student_id)
    device = session.get(Device, sale.device_id)
    return {
        "id": sale.id,
        "client_sale_id": sale.client_sale_id,
        "status": sale.status,
        "student_id": sale.student_id,
        "first_name": first_name(student.full_name),
        "student_name": student.full_name,
        "canteen_id": sale.canteen_id,
        "device_id": sale.device_id,
        "device_label": device.label,
        "session_code": sale.session_code,
        "items": sale.items,
        "total": sale.total,
        "meals_balance_after": meals_balance_after(session, sale),
        "journal_entry_id": sale.journal_entry_id,
        "void_entry_id": sale.void_entry_id,
        "void_reason": sale.void_reason,
        "created_at": sale.created_at,
        "voided_at": sale.voided_at,
        "replayed": replayed,
        "offline": sale.offline,
        "device_seq": sale.device_seq,
        "synced_at": sale.synced_at,
        "device_tapped_at": sale.device_tapped_at,
    }
