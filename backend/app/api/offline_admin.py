"""Offline terminals administration (005 US4, US5): limits, sync health, exceptions,
rejections and negative balances. Unauthenticated for local use until roles (Phase 7)."""

import uuid
from datetime import date
from typing import Literal

from fastapi import APIRouter, Query

from app.api.deps import DbSession
from app.schemas.offline import (
    CardOfflineLimitsIn,
    CardOfflineLimitsOut,
    DeviceSyncOut,
    ExceptionOut,
    ExceptionPage,
    NegativeBalanceOut,
    OfflineLimitsIn,
    OfflineLimitsOut,
    RejectionPage,
    ReviewIn,
)
from app.services import offline as service

router = APIRouter(prefix="/admin", tags=["admin"])


def _limits(values: dict[str, int]) -> dict:
    return {"meals": values["MEALS"], "transit": values["TRANSIT"]}


@router.get("/offline-limits", response_model=OfflineLimitsOut)
def get_limits(session: DbSession):
    return _limits(service.get_defaults(session))


@router.put("/offline-limits", response_model=OfflineLimitsOut)
def put_limits(body: OfflineLimitsIn, session: DbSession):
    return _limits(service.set_defaults(session, meals=body.meals, transit=body.transit))


@router.put("/cards/{card_id}/offline-limits", response_model=CardOfflineLimitsOut)
def put_card_limits(card_id: uuid.UUID, body: CardOfflineLimitsIn, session: DbSession):
    return service.set_card_limits(session, card_id, meals=body.meals, transit=body.transit)


@router.get("/devices/sync", response_model=list[DeviceSyncOut])
def devices_sync(session: DbSession, kind: Literal["CANTEEN", "DALADALA"] | None = None):
    return service.device_sync_status(session, kind)


@router.get("/offline/exceptions", response_model=ExceptionPage)
def exceptions(
    session: DbSession,
    device_id: uuid.UUID | None = None,
    day: date | None = None,
    status: Literal["OPEN", "REVIEWED"] | None = None,
    page: int = Query(1, ge=1),
    page_size: int = Query(20, ge=1, le=100),
):
    return service.list_exceptions(
        session, device_id=device_id, day=day, status=status, page=page, page_size=page_size
    )


@router.post("/offline/exceptions/{exception_id}/review", response_model=ExceptionOut)
def review(exception_id: uuid.UUID, body: ReviewIn, session: DbSession):
    return service.review_exception(session, exception_id, body.note)


@router.get("/offline/rejections", response_model=RejectionPage)
def rejections(
    session: DbSession,
    device_id: uuid.UUID | None = None,
    day: date | None = None,
    page: int = Query(1, ge=1),
    page_size: int = Query(20, ge=1, le=100),
):
    return service.list_rejections(
        session, device_id=device_id, day=day, page=page, page_size=page_size
    )


@router.get("/students/negative-balances", response_model=list[NegativeBalanceOut])
def negative(session: DbSession):
    return service.negative_balances(session)
