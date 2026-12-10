import uuid

from fastapi import APIRouter

from app.api.deps import DbSession
from app.schemas.canteen import SchoolLimitIn
from app.schemas.people import SchoolIn, SchoolOut
from app.services import canteen as canteen_service
from app.services import enrolment

router = APIRouter(prefix="/schools", tags=["schools"])


@router.post("", status_code=201, response_model=SchoolOut)
def create_school(body: SchoolIn, session: DbSession):
    return enrolment.create_school(session, name=body.name, location=body.location)


@router.get("", response_model=list[SchoolOut])
def list_schools(session: DbSession):
    return enrolment.list_schools(session)


@router.put("/{school_id}/meal-limit", response_model=SchoolOut)
def set_meal_limit(school_id: uuid.UUID, body: SchoolLimitIn, session: DbSession):
    """The school default daily canteen limit; null clears it."""
    return canteen_service.set_school_limit(session, school_id, body.daily_meal_limit)
