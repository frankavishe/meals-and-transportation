from typing import Annotated

from fastapi import Depends, Header
from sqlalchemy.orm import Session

from app.db import get_session

DbSession = Annotated[Session, Depends(get_session)]

# Every money-moving request must carry one (constitution Principle II).
IdempotencyKey = Annotated[str, Header(alias="Idempotency-Key", min_length=1, max_length=100)]
