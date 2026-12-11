"""Card lifecycle (US3): ACTIVE <-> BLOCKED, ACTIVE|BLOCKED -> REPLACED (final).

Pockets belong to the student, so replacing a card never touches balances.
"""

import uuid

from sqlalchemy import select
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session

from app.ledger.errors import DomainError, not_found
from app.models import Card, Student
from app.schemas.common import normalise_uid


def _get(session: Session, card_id: uuid.UUID) -> Card:
    card = session.get(Card, card_id, with_for_update=True)
    if card is None:
        raise not_found("Card")
    return card


def _ensure_uid_free(session: Session, uid: str) -> None:
    if session.scalar(select(Card.id).where(Card.nfc_uid == uid)):
        raise DomainError("CARD_UID_TAKEN", "This card UID is already registered")


def _ensure_no_active(session: Session, student_id: uuid.UUID, except_id=None) -> None:
    query = select(Card.id).where(Card.student_id == student_id, Card.status == "ACTIVE")
    if except_id is not None:
        query = query.where(Card.id != except_id)
    if session.scalar(query):
        raise DomainError("ACTIVE_CARD_EXISTS", "Student already has an active card")


def _commit(session: Session) -> None:
    try:
        session.commit()
    except IntegrityError as exc:
        session.rollback()
        constraint = getattr(getattr(exc.orig, "diag", None), "constraint_name", "")
        if constraint == "uq_cards_one_active_per_student":
            raise DomainError("ACTIVE_CARD_EXISTS", "Student already has an active card") from exc
        raise DomainError("CARD_UID_TAKEN", "This card UID is already registered") from exc


def issue(session: Session, *, student_id: uuid.UUID, nfc_uid: str) -> Card:
    if session.get(Student, student_id) is None:
        raise not_found("Student")
    _ensure_uid_free(session, nfc_uid)
    _ensure_no_active(session, student_id)
    card = Card(nfc_uid=nfc_uid, student_id=student_id, status="ACTIVE")
    session.add(card)
    _commit(session)
    return card


def block(session: Session, card_id: uuid.UUID) -> Card:
    card = _get(session, card_id)
    if card.status != "ACTIVE":
        session.rollback()
        raise DomainError("INVALID_CARD_TRANSITION", f"Cannot block a {card.status} card")
    card.status = "BLOCKED"
    _commit(session)
    session.refresh(card)
    return card


def unblock(session: Session, card_id: uuid.UUID) -> Card:
    card = _get(session, card_id)
    if card.status != "BLOCKED":
        session.rollback()
        raise DomainError("INVALID_CARD_TRANSITION", f"Cannot unblock a {card.status} card")
    _ensure_no_active(session, card.student_id, except_id=card.id)
    card.status = "ACTIVE"
    _commit(session)
    session.refresh(card)
    return card


def replace(session: Session, card_id: uuid.UUID, *, new_nfc_uid: str) -> tuple[Card, Card]:
    old = _get(session, card_id)
    if old.status == "REPLACED":
        session.rollback()
        raise DomainError("INVALID_CARD_TRANSITION", "Card has already been replaced")
    _ensure_uid_free(session, new_nfc_uid)
    old.status = "REPLACED"
    session.flush()  # free the one-active-card slot before inserting the new card
    new = Card(
        nfc_uid=new_nfc_uid, student_id=old.student_id, status="ACTIVE", replaces_card_id=old.id
    )
    session.add(new)
    _commit(session)
    session.refresh(old)
    return old, new


def lookup(session: Session, nfc_uid: str) -> tuple[Card, Student]:
    row = session.execute(
        select(Card, Student).join(Student, Student.id == Card.student_id).where(
            Card.nfc_uid == nfc_uid
        )
    ).first()
    if row is None:
        raise not_found("Card")
    return row[0], row[1]


def find_card(session: Session, uid: str) -> tuple[Card, Student]:
    """The card with this UID in any status, and its student; CARD_UNKNOWN when there is none.
    Offline sync uses it: a blocked card's tap is posted and flagged, not refused (005)."""
    card = session.scalar(select(Card).where(Card.nfc_uid == normalise_uid(uid)))
    if card is None:
        raise DomainError("CARD_UNKNOWN", "Card not recognised")
    return card, session.get(Student, card.student_id)


def resolve_active_card(session: Session, uid: str) -> tuple[Card, Student]:
    """The tapped card and its student, or the refusal every terminal shows."""
    card = session.scalar(select(Card).where(Card.nfc_uid == normalise_uid(uid)))
    if card is None:
        raise DomainError("CARD_UNKNOWN", "Card not recognised")
    if card.status != "ACTIVE":
        raise DomainError("CARD_BLOCKED", "This card is blocked")
    return card, session.get(Student, card.student_id)
