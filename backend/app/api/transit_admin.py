"""Daladala administration (unauthenticated until Phase 7, like the rest of the admin API)."""

import uuid
from datetime import date
from typing import Annotated, Literal

from fastapi import APIRouter, Query

from app.api.deps import DbSession, IdempotencyKey
from app.schemas.transit import (
    ConductorIn,
    ConductorOut,
    DeviceIn,
    DeviceOut,
    DeviceRegistered,
    FareIn,
    OperatorDetail,
    OperatorIn,
    OperatorOut,
    PassPriceIn,
    RideAdminOut,
    RidePage,
    RouteIn,
    RouteOut,
    RoutePatch,
    StagesIn,
    VehicleIn,
    VehicleOut,
    VehiclePatch,
    VoidIn,
)
from app.services import transit as service

router = APIRouter(prefix="/admin", tags=["daladala admin"])


# ---------------------------------------------------------------- operators


@router.post("/operators", status_code=201, response_model=OperatorOut)
def create_operator(body: OperatorIn, session: DbSession):
    return service.create_operator(session, name=body.name, kind=body.kind)


@router.get("/operators", response_model=list[OperatorOut])
def list_operators(session: DbSession):
    return service.list_operators(session)


@router.get("/operators/{operator_id}", response_model=OperatorDetail)
def operator_detail(operator_id: uuid.UUID, session: DbSession):
    return service.operator_detail(session, operator_id)


@router.post("/operators/{operator_id}/conductors", status_code=201, response_model=ConductorOut)
def create_conductor(operator_id: uuid.UUID, body: ConductorIn, session: DbSession):
    return service.create_conductor(
        session, operator_id=operator_id, name=body.name, phone=body.phone
    )


# ---------------------------------------------------------------- vehicles


@router.post("/operators/{operator_id}/vehicles", status_code=201, response_model=VehicleOut)
def create_vehicle(operator_id: uuid.UUID, body: VehicleIn, session: DbSession):
    return service.create_vehicle(session, operator_id=operator_id, plate=body.plate)


@router.patch("/vehicles/{vehicle_id}", response_model=VehicleOut)
def update_vehicle(vehicle_id: uuid.UUID, body: VehiclePatch, session: DbSession):
    return service.update_vehicle(session, vehicle_id, **body.model_dump(exclude_unset=True))


@router.post("/vehicles/{vehicle_id}/devices", status_code=201, response_model=DeviceRegistered)
def register_device(vehicle_id: uuid.UUID, body: DeviceIn, session: DbSession):
    """The secret is returned here only, once. It is not stored (003 research R2)."""
    device, secret = service.register_vehicle_device(
        session, vehicle_id=vehicle_id, label=body.label
    )
    return DeviceRegistered(device=DeviceOut.model_validate(device), secret=secret)


# ---------------------------------------------------------------- routes


@router.post("/operators/{operator_id}/routes", status_code=201, response_model=RouteOut)
def create_route(operator_id: uuid.UUID, body: RouteIn, session: DbSession):
    return service.create_route(
        session,
        operator_id=operator_id,
        latra_code=body.latra_code,
        origin=body.origin,
        destination=body.destination,
        stages=body.stages,
        fare=(body.fare.kind, body.fare.as_tuples()) if body.fare else None,
        pass_price=body.pass_price,
    )


@router.get("/routes/{route_id}", response_model=RouteOut)
def get_route(route_id: uuid.UUID, session: DbSession):
    return service.get_route(session, route_id)


@router.patch("/routes/{route_id}", response_model=RouteOut)
def update_route(route_id: uuid.UUID, body: RoutePatch, session: DbSession):
    return service.set_route_active(session, route_id, body.active)


@router.put("/routes/{route_id}/stages", response_model=RouteOut)
def set_stages(route_id: uuid.UUID, body: StagesIn, session: DbSession):
    return service.set_stages(session, route_id, body.stages)


@router.put("/routes/{route_id}/fare", response_model=RouteOut)
def set_fare(route_id: uuid.UUID, body: FareIn, session: DbSession):
    return service.set_fare(session, route_id, body.kind, body.as_tuples())


@router.put("/routes/{route_id}/pass-price", response_model=RouteOut)
def set_pass_price(route_id: uuid.UUID, body: PassPriceIn, session: DbSession):
    return service.set_pass_price(session, route_id, body.pass_price)


# ---------------------------------------------------------------- rides


@router.get("/rides", response_model=RidePage)
def list_rides(
    session: DbSession,
    operator_id: uuid.UUID | None = None,
    day: Annotated[date | None, Query(alias="date")] = None,
    status: Literal["POSTED", "VOIDED"] | None = None,
    limit: Annotated[int, Query(ge=1, le=100)] = 50,
    offset: Annotated[int, Query(ge=0)] = 0,
):
    items, total = service.list_rides(
        session, operator_id=operator_id, day=day, status=status, limit=limit, offset=offset
    )
    return {"items": [service.ride_admin_view(session, r) for r in items], "total": total}


@router.post("/rides/{ride_id}/void", response_model=RideAdminOut)
def void_ride(ride_id: uuid.UUID, body: VoidIn, key: IdempotencyKey, session: DbSession):
    """The key becomes the reversal's ledger key; the same key returns the same result."""
    ride, _ = service.void_ride(session, ride_id=ride_id, reason=body.reason, key=key)
    return service.ride_admin_view(session, ride)
