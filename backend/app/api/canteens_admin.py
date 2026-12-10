"""Canteen administration (unauthenticated until Phase 7, like the rest of the admin API)."""

import uuid
from datetime import date
from typing import Annotated, Literal

from fastapi import APIRouter, Query, Response

from app.api.deps import DbSession, IdempotencyKey
from app.schemas.canteen import (
    AdminSaleOut,
    CanteenDetail,
    CanteenIn,
    CanteenOut,
    DeviceIn,
    DeviceOut,
    DeviceRegistered,
    ItemIn,
    ItemOut,
    ItemPatch,
    SalePage,
    SessionIn,
    SessionOut,
    SessionPatch,
    VoidIn,
)
from app.services import canteen as service

router = APIRouter(prefix="/admin", tags=["canteen admin"])


# ---------------------------------------------------------------- canteens


@router.post("/canteens", status_code=201, response_model=CanteenOut)
def create_canteen(body: CanteenIn, session: DbSession):
    return service.create_canteen(session, school_id=body.school_id, name=body.name)


@router.get("/canteens", response_model=list[CanteenOut])
def list_canteens(session: DbSession, school_id: uuid.UUID | None = None):
    return service.list_canteens(session, school_id)


@router.get("/canteens/{canteen_id}", response_model=CanteenDetail)
def canteen_detail(canteen_id: uuid.UUID, session: DbSession):
    return service.canteen_detail(session, canteen_id)


# ---------------------------------------------------------------- sessions


@router.post("/canteens/{canteen_id}/sessions", status_code=201, response_model=SessionOut)
def create_session(canteen_id: uuid.UUID, body: SessionIn, session: DbSession):
    return service.create_session(
        session,
        canteen_id=canteen_id,
        code=body.code,
        start_time=body.start_time,
        end_time=body.end_time,
    )


@router.patch("/sessions/{session_id}", response_model=SessionOut)
def update_session(session_id: uuid.UUID, body: SessionPatch, session: DbSession):
    return service.update_session(
        session, session_id, start_time=body.start_time, end_time=body.end_time
    )


@router.delete("/sessions/{session_id}", status_code=204)
def delete_session(session_id: uuid.UUID, session: DbSession):
    service.delete_session(session, session_id)
    return Response(status_code=204)


# ---------------------------------------------------------------- menu


@router.post("/canteens/{canteen_id}/items", status_code=201, response_model=ItemOut)
def create_item(canteen_id: uuid.UUID, body: ItemIn, session: DbSession):
    return service.create_item(
        session,
        canteen_id=canteen_id,
        name=body.name,
        price=body.price,
        is_meal=body.is_meal,
        allergens=body.allergens,
    )


@router.patch("/items/{item_id}", response_model=ItemOut)
def update_item(item_id: uuid.UUID, body: ItemPatch, session: DbSession):
    changes = body.model_dump(exclude_unset=True)
    for field in ("name", "price", "is_meal", "allergens", "active"):
        if field in changes and changes[field] is None:
            del changes[field]  # null means "leave as is"
    return service.update_item(session, item_id, **changes)


# ---------------------------------------------------------------- devices


@router.post("/canteens/{canteen_id}/devices", status_code=201, response_model=DeviceRegistered)
def register_device(canteen_id: uuid.UUID, body: DeviceIn, session: DbSession):
    """The secret is returned here only, once. It is not stored (research R2)."""
    device, secret = service.register_device(session, canteen_id=canteen_id, label=body.label)
    return DeviceRegistered(device=DeviceOut.model_validate(device), secret=secret)


@router.get("/devices", response_model=list[DeviceOut])
def list_devices(
    session: DbSession,
    canteen_id: uuid.UUID | None = None,
    kind: Literal["CANTEEN", "DALADALA"] | None = None,
):
    """Terminals of both kinds (canteen and daladala); never with a secret."""
    return service.list_devices(session, canteen_id, kind)


@router.post("/devices/{device_id}/revoke", response_model=DeviceOut)
def revoke_device(device_id: uuid.UUID, session: DbSession):
    return service.revoke_device(session, device_id)


# ---------------------------------------------------------------- sales


@router.get("/sales", response_model=SalePage)
def list_sales(
    session: DbSession,
    canteen_id: uuid.UUID | None = None,
    day: Annotated[date | None, Query(alias="date")] = None,
    status: Literal["POSTED", "VOIDED"] | None = None,
    page: Annotated[int, Query(ge=1)] = 1,
    page_size: Annotated[int, Query(ge=1, le=100)] = 20,
):
    items, total = service.list_sales(
        session, canteen_id=canteen_id, day=day, status=status, page=page, page_size=page_size
    )
    return {
        "items": [service.sale_view(session, sale) for sale in items],
        "page": page,
        "page_size": page_size,
        "total": total,
    }


@router.post("/sales/{sale_id}/void", response_model=AdminSaleOut)
def void_sale(sale_id: uuid.UUID, body: VoidIn, key: IdempotencyKey, session: DbSession):
    """The key becomes the reversal's ledger key; the same key returns the same result."""
    sale, replayed = service.void_sale(session, sale_id=sale_id, reason=body.reason, key=key)
    return service.sale_view(session, sale, replayed)
