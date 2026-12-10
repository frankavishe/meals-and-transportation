"""Development-only helpers. Disabled (404) unless APP_ENV=dev."""

import uuid

from fastapi import APIRouter, Response

from app.api.deps import DbSession, IdempotencyKey
from app.api.ledger import respond
from app.api.webhooks import process_webhook
from app.config import settings
from app.ledger import service as ledger
from app.ledger.errors import DomainError, not_found
from app.payments import get_provider
from app.payments.mock import MockProvider
from app.schemas.canteen import CanteenOut, DeviceOut, DevSeedIn, DevSeedOut
from app.schemas.ledger import DevCreditIn, EntryOut
from app.schemas.topups import SimulateIn, WebhookAck
from app.schemas.transit import DevSeedOut as DaladalaSeedOut
from app.schemas.transit import OperatorOut, RouteOut, VehicleOut
from app.services import canteen as canteen_service
from app.services import topups as topup_service
from app.services import transit as transit_service

router = APIRouter(prefix="/dev", tags=["dev"])


def _require_dev() -> None:
    if settings.app_env != "dev":
        raise not_found("Endpoint")


@router.post("/credit", status_code=201, response_model=EntryOut)
def dev_credit(body: DevCreditIn, key: IdempotencyKey, session: DbSession, response: Response):
    """Direct pocket credit for demos; real money arrives through top-ups."""
    _require_dev()
    entry, replayed = ledger.dev_credit(
        session,
        key=key,
        student_id=body.student_id,
        pocket=body.pocket,
        amount=body.amount,
        description=body.description,
    )
    return respond(response, entry, replayed)


@router.post("/topups/{topup_id}/simulate", response_model=WebhookAck)
def simulate_topup(topup_id: uuid.UUID, body: SimulateIn, session: DbSession):
    """Play the mock provider: send a signed webhook through the real webhook path."""
    _require_dev()
    topup = topup_service.get(session, topup_id)
    if get_provider().name != MockProvider.name or topup.provider != MockProvider.name:
        raise DomainError("PROVIDER_MISMATCH", "Simulation only works with the mock provider")
    data = {
        "id": f"MOCK-{topup.order_reference}",
        "orderReference": topup.order_reference,
        "updatedAt": topup.updated_at.isoformat(),
    }
    if body.outcome == "SUCCESS":
        amount = topup.amount if body.amount is None else body.amount
        data.update(status="SUCCESS", collectedAmount=str(amount), collectedCurrency="TZS",
                    message=body.message or "Payment received")
        event = "PAYMENT RECEIVED"
    else:
        data.update(status="FAILED", message=body.message or "Insufficient balance")
        event = "PAYMENT FAILED"
    return process_webhook(session, MockProvider.signed_webhook(event, data))


@router.post("/canteen/seed", status_code=201, response_model=DevSeedOut)
def seed_canteen(body: DevSeedIn, session: DbSession):
    """A ready-to-use canteen for demos: sessions, four items and a fresh device."""
    _require_dev()
    canteen, device, secret = canteen_service.dev_seed(session, body.school_id)
    return DevSeedOut(
        canteen=CanteenOut.model_validate(canteen),
        device=DeviceOut.model_validate(device),
        secret=secret,
    )


@router.post("/daladala/seed", status_code=201, response_model=DaladalaSeedOut)
def seed_daladala(session: DbSession):
    """A ready-to-use daladala for demos: operator, conductor, vehicle T123ABC on route R-101
    (four stages, student fares 200/300/400, weekly pass 5,000) and a fresh device."""
    _require_dev()
    operator, vehicle, route, device, secret = transit_service.dev_seed(session)
    return DaladalaSeedOut(
        operator=OperatorOut.model_validate(operator),
        vehicle=VehicleOut.model_validate(vehicle),
        route=RouteOut.model_validate(route),
        device=DeviceOut.model_validate(device),
        secret=secret,
    )
