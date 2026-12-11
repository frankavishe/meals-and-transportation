"""Double-entry ledger service (constitution Principles II and III).

Every money movement goes through `post_entry`, which:
1. validates lines (whole TZS, non-zero, within limit, >= 2 lines, sum zero);
2. honours the idempotency key (same key + same payload -> stored entry; else conflict);
3. locks the touched accounts in id order (deadlock-safe) and refuses any line that
   would take a student pocket below zero (unless `allow_negative`, offline sync only);
4. inserts the entry and postings and commits. The database re-checks balance at commit.
"""

import hashlib
import json
import uuid
from datetime import date, datetime, time, timedelta
from zoneinfo import ZoneInfo

from sqlalchemy import func, select
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session

from app.config import settings
from app.ledger.errors import DomainError, not_found
from app.models import Account, Guardian, JournalEntry, Posting, Student
from app.models.ledger import (
    DEV_CREDIT,
    POCKET_TO_KIND,
    POCKET_TRANSFER,
    REVERSAL,
    STUDENT_KINDS,
    TOPUP_CLEARING,
)
from app.models.people import student_guardians

DAR = ZoneInfo(settings.timezone)

Lines = list[tuple[uuid.UUID, int]]


# ---------------------------------------------------------------- lookups


def system_account(session: Session, kind: str) -> Account:
    account = session.scalar(
        select(Account).where(Account.kind == kind, Account.student_id.is_(None))
    )
    if account is None:
        raise not_found(f"System account {kind}")
    return account


def pocket_account(session: Session, student_id: uuid.UUID, pocket: str) -> Account:
    kind = POCKET_TO_KIND.get(pocket)
    if kind is None:
        raise DomainError("VALIDATION", f"Unknown pocket {pocket!r}")
    account = session.scalar(
        select(Account).where(Account.student_id == student_id, Account.kind == kind)
    )
    if account is None:
        raise not_found("Student")
    return account


def get_entry(session: Session, entry_id: uuid.UUID) -> JournalEntry:
    entry = session.get(JournalEntry, entry_id)
    if entry is None:
        raise not_found("Journal entry")
    return entry


def _balance(session: Session, account_id: uuid.UUID) -> int:
    return int(
        session.scalar(
            select(func.coalesce(func.sum(Posting.amount), 0)).where(
                Posting.account_id == account_id
            )
        )
    )


def account_balance(session: Session, account_id: uuid.UUID) -> int:
    """The account's balance as this session sees it (including unflushed-then-flushed lines)."""
    return _balance(session, account_id)


def balances(session: Session, student_id: uuid.UUID) -> dict[str, int]:
    result = balances_for(session, [student_id]).get(student_id)
    if result is None:
        raise not_found("Student")
    return result


def balances_for(session: Session, student_ids: list[uuid.UUID]) -> dict[uuid.UUID, dict]:
    """Meals/transit balances for many students in one query."""
    if not student_ids:
        return {}
    rows = session.execute(
        select(Account.student_id, Account.kind, func.coalesce(func.sum(Posting.amount), 0))
        .outerjoin(Posting, Posting.account_id == Account.id)
        .where(Account.student_id.in_(student_ids))
        .group_by(Account.student_id, Account.kind)
    ).all()
    out: dict[uuid.UUID, dict] = {}
    for student_id, kind, total in rows:
        key = "meals" if kind == "STUDENT_MEALS" else "transit"
        out.setdefault(student_id, {"meals": 0, "transit": 0})[key] = int(total)
    return out


def trial_balance(session: Session) -> dict:
    rows = session.execute(
        select(Account.kind, func.coalesce(func.sum(Posting.amount), 0))
        .outerjoin(Posting, Posting.account_id == Account.id)
        .group_by(Account.kind)
    ).all()
    by_kind = {kind: int(total) for kind, total in rows}
    return {"accounts_total": sum(by_kind.values()), "by_kind": by_kind}


# ---------------------------------------------------------------- posting core


def _request_hash(entry_type: str, payload: dict) -> str:
    canonical = json.dumps({"type": entry_type, **payload}, sort_keys=True, default=str)
    return hashlib.sha256(canonical.encode()).hexdigest()


def _validate_lines(postings: Lines) -> None:
    if len(postings) < 2:
        raise DomainError("VALIDATION", "An entry needs at least two lines")
    for _, amount in postings:
        if isinstance(amount, bool) or not isinstance(amount, int):
            raise DomainError("VALIDATION", "Amounts must be whole Tanzanian shillings")
        if amount == 0:
            raise DomainError("VALIDATION", "Zero-amount lines are not allowed")
        if abs(amount) > settings.max_amount:
            raise DomainError("VALIDATION", f"Amount exceeds {settings.max_amount} TZS")
    if sum(amount for _, amount in postings) != 0:
        raise DomainError("VALIDATION", "Entry lines must sum to zero")


def _existing(session: Session, key: str, request_hash: str) -> JournalEntry | None:
    entry = session.scalar(select(JournalEntry).where(JournalEntry.idempotency_key == key))
    if entry is None:
        return None
    if entry.request_hash != request_hash:
        raise DomainError(
            "IDEMPOTENCY_CONFLICT", "Idempotency key was already used for a different request"
        )
    return entry


def post_entry(
    session: Session,
    *,
    key: str,
    entry_type: str,
    description: str,
    postings: Lines,
    payload: dict,
    reverses_entry_id: uuid.UUID | None = None,
    commit: bool = True,
    allow_negative: bool = False,
) -> tuple[JournalEntry, bool]:
    """Post a balanced entry. Returns (entry, replayed).

    `allow_negative=True` skips the student-pocket floor. It is for offline sync only
    (005 research R3): a synced offline tap records food eaten or a ride taken, so it posts
    even past zero. Every online path keeps the default.

    Commits the session unless `commit=False`, in which case it only flushes so the caller
    can commit the entry atomically with its own changes (the database re-checks balance at
    the caller's COMMIT). On error the session is rolled back either way.
    """
    if not key or len(key) > 100:
        raise DomainError("VALIDATION", "Idempotency key must be 1-100 characters")
    request_hash = _request_hash(entry_type, payload)

    existing = _existing(session, key, request_hash)
    if existing is not None:
        return existing, True
    _validate_lines(postings)

    try:
        account_ids = sorted({account_id for account_id, _ in postings})
        accounts = session.scalars(
            select(Account).where(Account.id.in_(account_ids)).order_by(Account.id).with_for_update()
        ).all()
        if len(accounts) != len(account_ids):
            raise not_found("Account")

        # Checked under the account locks, so two concurrent reversals can't both pass.
        if reverses_entry_id is not None and session.scalar(
            select(JournalEntry.id).where(JournalEntry.reverses_entry_id == reverses_entry_id)
        ):
            raise DomainError("ALREADY_REVERSED", "Entry has already been reversed")

        deltas: dict[uuid.UUID, int] = {}
        for account_id, amount in postings:
            deltas[account_id] = deltas.get(account_id, 0) + amount
        for account in accounts:
            # Only student pockets must stay >= 0; system accounts may go negative.
            delta = deltas[account.id]
            if (
                not allow_negative
                and account.kind in STUDENT_KINDS
                and delta < 0
                and _balance(session, account.id) + delta < 0
            ):
                raise DomainError("INSUFFICIENT_FUNDS", "Insufficient funds in pocket")

        entry = JournalEntry(
            entry_type=entry_type,
            description=description[:300],
            idempotency_key=key,
            request_hash=request_hash,
            reverses_entry_id=reverses_entry_id,
        )
        session.add(entry)
        session.flush()
        session.add_all(
            Posting(entry_id=entry.id, account_id=account_id, amount=amount)
            for account_id, amount in postings
        )
        if commit:
            session.commit()
        else:
            session.flush()
    except IntegrityError as exc:
        session.rollback()
        constraint = getattr(getattr(exc.orig, "diag", None), "constraint_name", None)
        if constraint == "journal_entries_idempotency_key_key":
            # A concurrent request with the same key won the race.
            existing = _existing(session, key, request_hash)
            if existing is not None:
                return existing, True
        if constraint == "journal_entries_reverses_entry_id_key":
            raise DomainError("ALREADY_REVERSED", "Entry has already been reversed") from exc
        raise
    except Exception:
        session.rollback()
        raise

    session.refresh(entry)
    return entry, False


# ---------------------------------------------------------------- operations


def dev_credit(
    session: Session,
    *,
    key: str,
    student_id: uuid.UUID,
    pocket: str,
    amount: int,
    description: str = "",
) -> tuple[JournalEntry, bool]:
    """Development-only stand-in for a mobile-money top-up (Phase 2)."""
    _require_positive(amount)
    target = pocket_account(session, student_id, pocket)
    clearing = system_account(session, TOPUP_CLEARING)
    return post_entry(
        session,
        key=key,
        entry_type=DEV_CREDIT,
        description=description or f"Dev credit to {pocket}",
        postings=[(clearing.id, -amount), (target.id, amount)],
        payload={"student_id": student_id, "pocket": pocket, "amount": amount},
    )


def transfer_between_pockets(
    session: Session,
    *,
    key: str,
    student_id: uuid.UUID,
    from_pocket: str,
    to_pocket: str,
    amount: int,
    guardian_id: uuid.UUID,
    guardian_authorised: bool,
) -> tuple[JournalEntry, bool]:
    """The only way money crosses pockets: explicit and guardian-authorised (Principle III)."""
    _require_positive(amount)
    if from_pocket == to_pocket:
        raise DomainError("VALIDATION", "Source and destination pockets must differ")
    if not guardian_authorised:
        raise DomainError("GUARDIAN_NOT_AUTHORISED", "Guardian authorisation is required")
    linked = session.scalar(
        select(func.count())
        .select_from(student_guardians)
        .where(
            student_guardians.c.student_id == student_id,
            student_guardians.c.guardian_id == guardian_id,
        )
    )
    if not linked:
        if session.get(Student, student_id) is None:
            raise not_found("Student")
        if session.get(Guardian, guardian_id) is None:
            raise not_found("Guardian")
        raise DomainError("GUARDIAN_NOT_AUTHORISED", "Guardian is not linked to this student")

    source = pocket_account(session, student_id, from_pocket)
    target = pocket_account(session, student_id, to_pocket)
    return post_entry(
        session,
        key=key,
        entry_type=POCKET_TRANSFER,
        description=f"Transfer {from_pocket} to {to_pocket}",
        postings=[(source.id, -amount), (target.id, amount)],
        payload={
            "student_id": student_id,
            "from": from_pocket,
            "to": to_pocket,
            "amount": amount,
            "guardian_id": guardian_id,
        },
    )


def reverse_entry(
    session: Session, *, key: str, entry_id: uuid.UUID, reason: str, commit: bool = True
) -> tuple[JournalEntry, bool]:
    """Correct a mistake with a mirror entry. An entry is reversed at most once.

    `commit=False` lets a caller (e.g. a canteen void) commit the reversal with its own rows.
    """
    payload = {"entry_id": entry_id, "reason": reason}
    existing = _existing(session, key, _request_hash(REVERSAL, payload))
    if existing is not None:
        return existing, True

    original = get_entry(session, entry_id)
    if original.entry_type == REVERSAL:
        raise DomainError("NOT_REVERSIBLE", "A reversal cannot itself be reversed")
    return post_entry(
        session,
        key=key,
        entry_type=REVERSAL,
        description=f"Reversal: {reason}"[:300],
        postings=[(p.account_id, -p.amount) for p in original.postings],
        payload=payload,
        reverses_entry_id=original.id,
        commit=commit,
    )


def _require_positive(amount: int) -> None:
    if isinstance(amount, bool) or not isinstance(amount, int) or amount <= 0:
        raise DomainError("VALIDATION", "Amount must be a positive whole number of TZS")
    if amount > settings.max_amount:
        raise DomainError("VALIDATION", f"Amount exceeds {settings.max_amount} TZS")


# ---------------------------------------------------------------- statement


def statement(
    session: Session,
    *,
    student_id: uuid.UUID,
    pocket: str,
    date_from: date | None = None,
    date_to: date | None = None,
    page: int = 1,
    page_size: int = 20,
) -> dict:
    account = pocket_account(session, student_id, pocket)
    running = (
        select(
            Posting.id.label("posting_id"),
            Posting.amount,
            JournalEntry.id.label("entry_id"),
            JournalEntry.created_at,
            JournalEntry.entry_type,
            JournalEntry.description,
            func.sum(Posting.amount).over(order_by=Posting.id).label("balance_after"),
        )
        .join(JournalEntry, JournalEntry.id == Posting.entry_id)
        .where(Posting.account_id == account.id)
        .subquery()
    )
    query = select(running)
    if date_from is not None:
        query = query.where(running.c.created_at >= _day_start(date_from))
    if date_to is not None:
        query = query.where(running.c.created_at < _day_start(date_to + timedelta(days=1)))

    total = session.scalar(select(func.count()).select_from(query.subquery()))
    rows = session.execute(
        query.order_by(running.c.posting_id.desc()).limit(page_size).offset((page - 1) * page_size)
    ).all()
    items = [
        {
            "entry_id": r.entry_id,
            "created_at": r.created_at,
            "entry_type": r.entry_type,
            "description": r.description,
            "amount": int(r.amount),
            "balance_after": int(r.balance_after),
        }
        for r in rows
    ]
    return {"items": items, "page": page, "page_size": page_size, "total": int(total)}


def _day_start(d: date) -> datetime:
    return datetime.combine(d, time.min, tzinfo=DAR)
