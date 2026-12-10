"""Mobile-money top-ups (spec US2; research R4-R6).

Lifecycle: PENDING -> SUCCEEDED | FAILED | EXPIRED (see data-model.md). A success is
credited exactly once: the top-up row is locked FOR UPDATE, the TOPUP ledger entry (key
`topup:<order_reference>`) is posted in the same transaction as the status change, and
unique constraints on both the ledger key and `topups.journal_entry_id` back this up.
"""

import hashlib
import json
import logging
import secrets
import uuid
from datetime import UTC, datetime, timedelta

from sqlalchemy import func, select
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session

from app.config import settings
from app.ledger import service as ledger
from app.ledger.errors import DomainError, not_found
from app.models import TopUp
from app.models.ledger import TOPUP, TOPUP_CLEARING
from app.models.topup import AMOUNT_MISMATCH, EXPIRED, FAILED, PENDING, SUCCEEDED
from app.payments import base as provider_status
from app.payments import get_provider
from app.payments.base import PaymentProvider, ProviderError, ProviderResult

log = logging.getLogger("kadi.topups")

IGNORED = "IGNORED"


def _request_hash(**fields) -> str:
    canonical = json.dumps(fields, sort_keys=True, default=str)
    return hashlib.sha256(canonical.encode()).hexdigest()


def _order_reference() -> str:
    # ClickPesa: alphanumeric, at most 20 characters.
    return "KM" + secrets.token_hex(9).upper()


def _check_limits(amount: int) -> None:
    if amount < settings.topup_min or amount > settings.topup_max:
        raise DomainError(
            "TOPUP_LIMIT",
            f"Top-up amount must be between {settings.topup_min:,} and "
            f"{settings.topup_max:,} TZS",
        )


def _by_key(session: Session, key: str, request_hash: str) -> TopUp | None:
    topup = session.scalar(select(TopUp).where(TopUp.idempotency_key == key))
    if topup is not None and topup.request_hash != request_hash:
        raise DomainError(
            "IDEMPOTENCY_CONFLICT", "Idempotency key was already used for a different request"
        )
    return topup


# ---------------------------------------------------------------- start


def start_topup(
    session: Session,
    *,
    key: str,
    guardian_id: uuid.UUID,
    student_id: uuid.UUID,
    pocket: str,
    amount: int,
    payer_phone: str,
    provider: PaymentProvider | None = None,
) -> tuple[TopUp, bool]:
    """Record a PENDING top-up, then ask the provider for a USSD push. Returns (topup, replayed).

    The caller has already checked that the guardian is linked to the student.
    """
    _check_limits(amount)
    request_hash = _request_hash(
        guardian_id=guardian_id,
        student_id=student_id,
        pocket=pocket,
        amount=amount,
        payer_phone=payer_phone,
    )
    existing = _by_key(session, key, request_hash)
    if existing is not None:
        return existing, True

    provider = provider or get_provider()
    topup = TopUp(
        guardian_id=guardian_id,
        student_id=student_id,
        pocket=pocket,
        amount=amount,
        payer_phone=payer_phone,
        provider=provider.name,
        order_reference=_order_reference(),
        status=PENDING,
        idempotency_key=key,
        request_hash=request_hash,
    )
    session.add(topup)
    try:
        # Committed before calling the provider, so a webhook never names an unknown order.
        session.commit()
    except IntegrityError:
        session.rollback()
        existing = _by_key(session, key, request_hash)  # a concurrent double-tap won
        if existing is not None:
            return existing, True
        raise

    try:
        result = provider.initiate(topup.order_reference, amount, payer_phone)
    except ProviderError as exc:
        log.warning("Top-up %s: provider error at initiate: %s", topup.order_reference, exc)
        result = ProviderResult(status=provider_status.FAILED, message=str(exc)[:300])
    settled = apply_provider_result(session, topup.order_reference, result)
    return settled, False


# ---------------------------------------------------------------- settle


def _lock(session: Session, order_reference: str) -> TopUp | None:
    return session.scalar(
        select(TopUp)
        .where(TopUp.order_reference == order_reference)
        .with_for_update(of=TopUp)
        .execution_options(populate_existing=True)
    )


def _is_mismatch(topup: TopUp) -> bool:
    return topup.status == FAILED and (topup.failure_reason or "").startswith(AMOUNT_MISMATCH)


def _credit(session: Session, topup: TopUp) -> uuid.UUID:
    clearing = ledger.system_account(session, TOPUP_CLEARING)
    target = ledger.pocket_account(session, topup.student_id, topup.pocket)
    entry, _ = ledger.post_entry(
        session,
        key=f"topup:{topup.order_reference}",
        entry_type=TOPUP,
        description=f"Mobile money top-up {topup.order_reference}",
        postings=[(clearing.id, -topup.amount), (target.id, topup.amount)],
        payload={
            "topup_id": topup.id,
            "student_id": topup.student_id,
            "pocket": topup.pocket,
            "amount": topup.amount,
        },
        commit=False,
    )
    return entry.id


def _settle(session: Session, topup: TopUp, result: ProviderResult) -> None:
    """Apply one provider result to a locked top-up (state machine in data-model.md)."""
    if result.raw_status:
        topup.provider_status = result.raw_status
    if result.provider_reference:
        topup.provider_reference = result.provider_reference

    if topup.status == SUCCEEDED or _is_mismatch(topup):
        if result.status != provider_status.SUCCEEDED:
            log.info("Top-up %s: ignoring %s after settlement", topup.order_reference,
                     result.raw_status or result.status)
        return

    if result.status == provider_status.SUCCEEDED:
        if result.amount is not None and result.amount != topup.amount:
            topup.status = FAILED
            topup.failure_reason = (
                f"{AMOUNT_MISMATCH}: provider confirmed {result.amount} TZS, "
                f"expected {topup.amount} TZS"
            )
            log.error("Top-up %s: %s", topup.order_reference, topup.failure_reason)
            return
        # Also covers a late success after FAILED/EXPIRED: the money was taken.
        topup.journal_entry_id = _credit(session, topup)
        topup.status = SUCCEEDED
        topup.failure_reason = None
    elif result.status == provider_status.FAILED:
        topup.status = FAILED
        topup.failure_reason = (result.message or "Payment failed")[:300]
    elif result.status == provider_status.IGNORED:
        log.warning("Top-up %s: provider status %s needs review (Phase 7)",
                    topup.order_reference, result.raw_status)


def apply_provider_result(
    session: Session, order_reference: str, result: ProviderResult
) -> TopUp | None:
    """Lock the top-up, apply the result, commit. None for an unknown order reference."""
    try:
        topup = _lock(session, order_reference)
        if topup is None:
            session.rollback()
            log.warning("Provider result for unknown order %s ignored", order_reference)
            return None
        _settle(session, topup, result)
        session.commit()
    except Exception:
        session.rollback()
        raise
    session.refresh(topup)
    return topup


def handle_webhook(
    session: Session, body: dict, provider: PaymentProvider | None = None
) -> str:
    """Verify (raises BadSignature) and apply a provider webhook. Returns the top-up status."""
    event = (provider or get_provider()).parse_webhook(body)
    if event is None:
        return IGNORED
    topup = apply_provider_result(session, event.order_reference, event.result)
    return topup.status if topup is not None else IGNORED


# ---------------------------------------------------------------- refresh / expiry


def refresh_topup(
    session: Session, topup_id: uuid.UUID, provider: PaymentProvider | None = None
) -> TopUp:
    """Ask the provider for the latest state; expire if still unconfirmed after the timeout."""
    topup = get(session, topup_id)
    if topup.status not in (PENDING, EXPIRED):
        return topup

    provider = provider or get_provider()
    if provider.name == topup.provider:
        try:
            result = provider.query(topup.order_reference)
        except ProviderError as exc:
            log.warning("Top-up %s: status query failed: %s", topup.order_reference, exc)
        else:
            topup = apply_provider_result(session, topup.order_reference, result) or topup

    deadline = datetime.now(UTC) - timedelta(minutes=settings.topup_pending_timeout_min)
    if topup.status == PENDING and topup.created_at <= deadline:
        locked = _lock(session, topup.order_reference)
        if locked is not None and locked.status == PENDING:
            locked.status = EXPIRED
            locked.failure_reason = (
                f"No confirmation within {settings.topup_pending_timeout_min} minutes"
            )
        session.commit()
        session.refresh(topup)
    return topup


# ---------------------------------------------------------------- queries


def get(session: Session, topup_id: uuid.UUID) -> TopUp:
    topup = session.get(TopUp, topup_id)
    if topup is None:
        raise not_found("Top-up")
    return topup


def get_for_guardian(session: Session, guardian_id: uuid.UUID, topup_id: uuid.UUID) -> TopUp:
    topup = session.get(TopUp, topup_id)
    if topup is None or topup.guardian_id != guardian_id:
        raise not_found("Top-up")
    return topup


def list_for_guardian(
    session: Session, guardian_id: uuid.UUID, *, student_id: uuid.UUID | None = None
) -> list[TopUp]:
    query = select(TopUp).where(TopUp.guardian_id == guardian_id)
    if student_id is not None:
        query = query.where(TopUp.student_id == student_id)
    return list(session.scalars(query.order_by(TopUp.created_at.desc(), TopUp.id).limit(100)))


def admin_page(
    session: Session, *, status: str | None, page: int, page_size: int
) -> tuple[list[TopUp], int]:
    query = select(TopUp)
    if status:
        query = query.where(TopUp.status == status)
    total = session.scalar(select(func.count()).select_from(query.subquery()))
    items = session.scalars(
        query.order_by(TopUp.created_at.desc(), TopUp.id)
        .limit(page_size)
        .offset((page - 1) * page_size)
    ).all()
    return list(items), int(total)
