import uuid

from fastapi import APIRouter

from app.api.deps import DbSession
from app.ledger.errors import DomainError
from app.schemas.cards import CardLookup, CardOut, ReplaceCardIn, ReplaceCardOut
from app.schemas.common import normalise_uid
from app.services import cards as card_service

router = APIRouter(prefix="/cards", tags=["cards"])


@router.get("/{nfc_uid}", response_model=CardLookup)
def lookup_card(nfc_uid: str, session: DbSession):
    try:
        uid = normalise_uid(nfc_uid)
    except ValueError as exc:
        raise DomainError("VALIDATION", str(exc)) from exc
    card, student = card_service.lookup(session, uid)
    return CardLookup(
        id=card.id,
        nfc_uid=card.nfc_uid,
        status=card.status,
        student_id=student.id,
        student_name=student.full_name,
    )


@router.post("/{card_id}/block", response_model=CardOut)
def block_card(card_id: uuid.UUID, session: DbSession):
    return card_service.block(session, card_id)


@router.post("/{card_id}/unblock", response_model=CardOut)
def unblock_card(card_id: uuid.UUID, session: DbSession):
    return card_service.unblock(session, card_id)


@router.post("/{card_id}/replace", status_code=201, response_model=ReplaceCardOut)
def replace_card(card_id: uuid.UUID, body: ReplaceCardIn, session: DbSession):
    old, new = card_service.replace(session, card_id, new_nfc_uid=body.new_nfc_uid)
    return ReplaceCardOut(old=CardOut.model_validate(old), new=CardOut.model_validate(new))
