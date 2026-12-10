from fastapi import APIRouter

from app.api.deps import DbSession
from app.config import settings
from app.schemas.auth import OtpRequestIn, OtpRequestOut, OtpVerifyIn, SessionOut
from app.services import auth

router = APIRouter(prefix="/auth", tags=["auth"])


@router.post("/otp/request", status_code=202, response_model=OtpRequestOut)
def request_code(body: OtpRequestIn, session: DbSession):
    code = auth.request_otp(session, body.phone)
    # SMS delivery arrives in Phase 6; until then the code is only shown in dev.
    return OtpRequestOut(dev_code=code if settings.app_env == "dev" else None)


@router.post("/otp/verify", response_model=SessionOut)
def verify_code(body: OtpVerifyIn, session: DbSession):
    guardian = auth.verify_otp(session, body.phone, body.code)
    token, expires = auth.issue_token(guardian.id)
    return SessionOut(token=token, expires_at=expires, guardian=guardian)
