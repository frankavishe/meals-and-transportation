import uuid
from typing import Annotated

from pydantic import BaseModel, ConfigDict, Field, StringConstraints

from app.schemas.cards import CardOut
from app.schemas.common import DarTime, PhoneNumber

Name = Annotated[str, StringConstraints(strip_whitespace=True, min_length=1, max_length=200)]
ClassName = Annotated[str, StringConstraints(strip_whitespace=True, min_length=1, max_length=50)]


class Balances(BaseModel):
    meals: int
    transit: int


class SchoolIn(BaseModel):
    name: Name
    location: Annotated[str, StringConstraints(strip_whitespace=True, max_length=200)] | None = None


class SchoolOut(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: uuid.UUID
    name: str
    location: str | None
    daily_meal_limit: int | None = None
    created_at: DarTime


class GuardianIn(BaseModel):
    name: Name
    phone: PhoneNumber


class GuardianOut(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: uuid.UUID
    name: str
    phone: str
    created_at: DarTime


class StudentIn(BaseModel):
    school_id: uuid.UUID
    full_name: Name
    class_name: ClassName
    guardian_ids: list[uuid.UUID] = Field(min_length=1)


class StudentSummary(BaseModel):
    id: uuid.UUID
    full_name: str
    class_name: str
    school_id: uuid.UUID
    school_name: str
    active_card_uid: str | None
    balances: Balances
    created_at: DarTime


class StudentDetail(StudentSummary):
    guardians: list[GuardianOut]
    cards: list[CardOut]
