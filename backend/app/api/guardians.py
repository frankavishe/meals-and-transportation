from fastapi import APIRouter

from app.api.deps import DbSession
from app.ledger.errors import DomainError
from app.schemas.common import normalise_phone
from app.schemas.people import GuardianIn, GuardianOut
from app.services import enrolment

router = APIRouter(prefix="/guardians", tags=["guardians"])


@router.post("", status_code=201, response_model=GuardianOut)
def create_guardian(body: GuardianIn, session: DbSession):
    return enrolment.create_guardian(session, name=body.name, phone=body.phone)


@router.get("", response_model=list[GuardianOut])
def find_guardians(session: DbSession, phone: str | None = None):
    if phone:
        try:
            phone = normalise_phone(phone)
        except ValueError as exc:
            raise DomainError("VALIDATION", str(exc)) from exc
    return enrolment.find_guardians(session, phone)
