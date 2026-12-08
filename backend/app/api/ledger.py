import uuid

from fastapi import APIRouter, Response

from app.api.deps import DbSession, IdempotencyKey
from app.ledger import service as ledger
from app.schemas.ledger import EntryOut, ReverseIn, TransferIn, TrialBalance

router = APIRouter(prefix="/ledger", tags=["ledger"])


def respond(response: Response, entry, replayed: bool) -> EntryOut:
    """201 for a new entry, 200 when an idempotent replay returns the stored one."""
    response.status_code = 200 if replayed else 201
    return EntryOut.build(entry, replayed)


@router.post("/transfers", status_code=201, response_model=EntryOut)
def transfer(body: TransferIn, key: IdempotencyKey, session: DbSession, response: Response):
    entry, replayed = ledger.transfer_between_pockets(
        session,
        key=key,
        student_id=body.student_id,
        from_pocket=body.from_pocket,
        to_pocket=body.to_pocket,
        amount=body.amount,
        guardian_id=body.guardian_id,
        guardian_authorised=body.guardian_authorised,
    )
    return respond(response, entry, replayed)


@router.post("/entries/{entry_id}/reverse", status_code=201, response_model=EntryOut)
def reverse(
    entry_id: uuid.UUID, body: ReverseIn, key: IdempotencyKey, session: DbSession, response: Response
):
    entry, replayed = ledger.reverse_entry(session, key=key, entry_id=entry_id, reason=body.reason)
    return respond(response, entry, replayed)


@router.get("/entries/{entry_id}", response_model=EntryOut)
def get_entry(entry_id: uuid.UUID, session: DbSession):
    return EntryOut.build(ledger.get_entry(session, entry_id))


@router.get("/trial-balance", response_model=TrialBalance)
def trial_balance(session: DbSession):
    return ledger.trial_balance(session)
