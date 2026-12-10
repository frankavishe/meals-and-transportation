"""Payment-provider webhooks. The checksum is verified before anything changes (Principle V)."""

import json

from fastapi import APIRouter, Request

from app.api.deps import DbSession
from app.ledger.errors import DomainError
from app.payments.base import BadSignature
from app.schemas.topups import WebhookAck
from app.services import topups as topup_service

router = APIRouter(prefix="/webhooks", tags=["webhooks"])


def process_webhook(session, body: object) -> WebhookAck:
    """Shared by the HTTP route and the dev simulator, so both take the same path."""
    if not isinstance(body, dict):
        raise DomainError("BAD_SIGNATURE", "Invalid webhook payload")
    try:
        status = topup_service.handle_webhook(session, body)
    except BadSignature as exc:
        raise DomainError("BAD_SIGNATURE", "Invalid webhook checksum") from exc
    return WebhookAck(status=status)


@router.post("/clickpesa", response_model=WebhookAck)
async def clickpesa_webhook(request: Request, session: DbSession):
    try:
        body = json.loads(await request.body())
    except (ValueError, UnicodeDecodeError):
        body = None
    return process_webhook(session, body)
