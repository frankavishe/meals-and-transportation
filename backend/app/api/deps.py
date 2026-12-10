from typing import Annotated

from fastapi import Depends, Header
from sqlalchemy.orm import Session

from app.db import get_session
from app.ledger.errors import DomainError
from app.models import Guardian
from app.services.auth import decode_token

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
