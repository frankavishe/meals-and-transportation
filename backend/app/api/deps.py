from typing import Annotated

from fastapi import Depends, Header, Request
from fastapi.concurrency import run_in_threadpool
from sqlalchemy.orm import Session

from app.db import get_session
from app.ledger.errors import DomainError
from app.models import Device, Guardian
from app.services.auth import decode_token
from app.services.device_auth import verify_request

DbSession = Annotated[Session, Depends(get_session)]

# Every money-moving request must carry one (constitution Principle II).
IdempotencyKey = Annotated[str, Header(alias="Idempotency-Key", min_length=1, max_length=100)]


def current_guardian(
    session: DbSession, authorization: Annotated[str | None, Header()] = None
) -> Guardian:
    scheme, _, token = (authorization or "").partition(" ")
    if scheme.lower() != "bearer" or not token:
        raise DomainError("UNAUTHENTICATED", "Sign in to continue")
    guardian = session.get(Guardian, decode_token(token.strip()))
    if guardian is None:
        raise DomainError("UNAUTHENTICATED", "Sign in again")
    return guardian


CurrentGuardian = Annotated[Guardian, Depends(current_guardian)]


async def current_device(
    request: Request,
    session: DbSession,
    x_device_id: Annotated[str | None, Header()] = None,
    x_timestamp: Annotated[str | None, Header()] = None,
    x_nonce: Annotated[str | None, Header()] = None,
    x_signature: Annotated[str | None, Header()] = None,
) -> Device:
    """A signed terminal request (research R3). The body is verified exactly as received."""
    body = await request.body()
    return await run_in_threadpool(
        verify_request,
        session,
        device_id=x_device_id,
        ts=x_timestamp,
        nonce=x_nonce,
        signature=x_signature,
        method=request.method,
        path=request.url.path,
        body=body,
    )


CurrentDevice = Annotated[Device, Depends(current_device)]


def device_of_kind(kind: str):
    """A signed device of one kind only: a canteen device cannot call daladala routes, and the
    reverse (004 research R3). A wrong kind is refused like any other unauthorised device."""

    async def dependency(device: CurrentDevice) -> Device:
        if device.kind != kind:
            raise DomainError("DEVICE_UNAUTHORISED", "Device not authorised")
        return device

    return dependency


CanteenDevice = Annotated[Device, Depends(device_of_kind("CANTEEN"))]
DaladalaDevice = Annotated[Device, Depends(device_of_kind("DALADALA"))]
