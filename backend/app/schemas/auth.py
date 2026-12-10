import uuid
from typing import Annotated

from pydantic import BaseModel, ConfigDict, StringConstraints

from app.schemas.common import DarTime, PhoneNumber

OtpCode = Annotated[str, StringConstraints(pattern=r"^\d{6}$")]


class OtpRequestIn(BaseModel):
    phone: PhoneNumber


class OtpRequestOut(BaseModel):
    sent: bool = True
    dev_code: str | None = None  # only in APP_ENV=dev, and only for registered phones


class OtpVerifyIn(BaseModel):
    phone: PhoneNumber
    code: OtpCode


class MeOut(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: uuid.UUID
    name: str
    phone: str


class SessionOut(BaseModel):
    token: str
    expires_at: DarTime
    guardian: MeOut
