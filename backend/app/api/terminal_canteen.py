"""Canteen terminal API: every request is signed by a registered device (research R3)."""

import uuid

from fastapi import APIRouter, Response

from app.api.deps import CanteenDevice, DbSession, IdempotencyKey
from app.ledger.errors import DomainError
from app.schemas.canteen import LookupIn, LookupOut, MenuOut, SaleIn, SaleOut
from app.schemas.offline import CanteenOfflineDataOut, SyncIn, SyncOut
from app.services import canteen as service
from app.services import snapshot as snapshot_service
from app.services import sync as sync_service

router = APIRouter(prefix="/terminal/canteen", tags=["terminal"])


@router.get("/menu", response_model=MenuOut)
def menu(device: CanteenDevice, session: DbSession):
    return service.menu(session, device)


@router.post("/lookup", response_model=LookupOut)
def lookup(body: LookupIn, device: CanteenDevice, session: DbSession):
    return service.lookup(session, device, body.card_uid)


@router.post("/sales", status_code=201, response_model=SaleOut)
def sell(
    body: SaleIn, key: IdempotencyKey, device: CanteenDevice, session: DbSession, response: Response
):
    """201 for a new sale; 200 with `replayed: true` when the terminal retries the same sale."""
    try:
        client_sale_id = uuid.UUID(key)
    except ValueError:
        raise DomainError("VALIDATION", "Idempotency-Key must be the sale's UUID") from None
    sale, replayed = service.charge(
        session,
        device=device,
        card_uid=body.card_uid,
        items=[(line.menu_item_id, line.qty) for line in body.items],
        client_sale_id=client_sale_id,
    )
    response.status_code = 200 if replayed else 201
    return service.sale_view(session, sale, replayed)


@router.post("/sync", response_model=SyncOut)
def sync(body: SyncIn, device: CanteenDevice, session: DbSession):
    """Post queued offline taps in sequence order; one result per tap (005 research R4)."""
    return sync_service.sync_canteen(session, device, body)


@router.get("/offline-data", response_model=CanteenOfflineDataOut)
def offline_data(device: CanteenDevice, session: DbSession):
    """What the terminal needs to take taps without the server (005 research R1)."""
    return snapshot_service.canteen_snapshot(session, device)
