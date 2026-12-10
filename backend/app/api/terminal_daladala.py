"""Conductor terminal API: every request is signed by a registered DALADALA device."""

import uuid

from fastapi import APIRouter, Response

from app.api.deps import DaladalaDevice, DbSession, IdempotencyKey
from app.ledger.errors import DomainError
from app.schemas.transit import LookupIn, LookupOut, RideIn, RideOut, TerminalRouteOut
from app.services import transit as service

router = APIRouter(prefix="/terminal/daladala", tags=["terminal"])


@router.get("/route", response_model=TerminalRouteOut)
def route(device: DaladalaDevice, session: DbSession):
    return service.route_view(session, device)


@router.post("/lookup", response_model=LookupOut)
def lookup(body: LookupIn, device: DaladalaDevice, session: DbSession):
    return service.lookup(session, device, body.card_uid, body.boarding_seq, body.alighting_seq)


@router.post("/rides", status_code=201, response_model=RideOut)
def take_ride(
    body: RideIn, key: IdempotencyKey, device: DaladalaDevice, session: DbSession,
    response: Response,
):
    """201 for a new ride; 200 with `replayed: true` when the terminal retries the same ride."""
    try:
        client_ride_id = uuid.UUID(key)
    except ValueError:
        raise DomainError("VALIDATION", "Idempotency-Key must be the ride's UUID") from None
    new, replayed = service.ride(
        session,
        device=device,
        card_uid=body.card_uid,
        boarding_seq=body.boarding_seq,
        alighting_seq=body.alighting_seq,
        client_ride_id=client_ride_id,
    )
    response.status_code = 200 if replayed else 201
    return service.ride_view(session, new, replayed)
