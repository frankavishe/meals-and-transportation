"""Development-only helpers. Disabled (404) unless APP_ENV=dev."""

from fastapi import APIRouter, Response

from app.api.deps import DbSession, IdempotencyKey
from app.api.ledger import respond
from app.config import settings
from app.ledger import service as ledger
from app.ledger.errors import not_found
from app.schemas.ledger import DevCreditIn, EntryOut

router = APIRouter(prefix="/dev", tags=["dev"])


@router.post("/credit", status_code=201, response_model=EntryOut)
def dev_credit(body: DevCreditIn, key: IdempotencyKey, session: DbSession, response: Response):
    """Stand-in for a mobile-money top-up until Phase 2 (ClickPesa)."""
    if settings.app_env != "dev":
        raise not_found("Endpoint")
    entry, replayed = ledger.dev_credit(
        session,
        key=key,
        student_id=body.student_id,
        pocket=body.pocket,
        amount=body.amount,
        description=body.description,
    )
    return respond(response, entry, replayed)
