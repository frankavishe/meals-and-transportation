from fastapi import APIRouter

from app.api.deps import DbSession
from app.schemas.people import SchoolIn, SchoolOut
from app.services import enrolment

router = APIRouter(prefix="/schools", tags=["schools"])


@router.post("", status_code=201, response_model=SchoolOut)
def create_school(body: SchoolIn, session: DbSession):
    return enrolment.create_school(session, name=body.name, location=body.location)


@router.get("", response_model=list[SchoolOut])
def list_schools(session: DbSession):
    return enrolment.list_schools(session)
