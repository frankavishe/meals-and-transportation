import uuid
from datetime import date
from typing import Annotated

from fastapi import APIRouter, Query

from app.api.deps import DbSession
from app.ledger import service as ledger
from app.models import Card, Student
from app.schemas.cards import CardIn, CardOut
from app.schemas.common import Pocket
from app.schemas.ledger import StatementPage
from app.schemas.people import Balances, StudentDetail, StudentIn, StudentSummary
from app.services import cards as card_service
from app.services import enrolment

router = APIRouter(prefix="/students", tags=["students"])


def student_summary(student: Student, balances: dict, cards: list[Card]) -> dict:
    active = next((c.nfc_uid for c in cards if c.status == "ACTIVE"), None)
    return {
        "id": student.id,
        "full_name": student.full_name,
        "class_name": student.class_name,
        "school_id": student.school_id,
        "school_name": student.school.name,
        "active_card_uid": active,
        "balances": balances,
        "created_at": student.created_at,
    }


def _detail(session, student_id: uuid.UUID) -> StudentDetail:
    student = enrolment.get_student(session, student_id)
    cards = enrolment.cards_for(session, [student.id])[student.id]
    return StudentDetail(
        **student_summary(student, ledger.balances(session, student.id), cards),
        guardians=student.guardians,
        cards=cards,
    )


@router.post("", status_code=201, response_model=StudentDetail)
def enrol_student(body: StudentIn, session: DbSession):
    student = enrolment.enrol_student(
        session,
        school_id=body.school_id,
        full_name=body.full_name,
        class_name=body.class_name,
        guardian_ids=body.guardian_ids,
    )
    return _detail(session, student.id)


@router.get("", response_model=list[StudentSummary])
def list_students(
    session: DbSession, school_id: uuid.UUID | None = None, q: str | None = None
):
    students = enrolment.list_students(session, school_id=school_id, q=q)
    ids = [s.id for s in students]
    balances = ledger.balances_for(session, ids)
    cards = enrolment.cards_for(session, ids)
    return [student_summary(s, balances[s.id], cards[s.id]) for s in students]


@router.get("/{student_id}", response_model=StudentDetail)
def get_student(student_id: uuid.UUID, session: DbSession):
    return _detail(session, student_id)


@router.get("/{student_id}/balances", response_model=Balances)
def get_balances(student_id: uuid.UUID, session: DbSession):
    return ledger.balances(session, student_id)


@router.get("/{student_id}/statement", response_model=StatementPage)
def get_statement(
    student_id: uuid.UUID,
    session: DbSession,
    pocket: Pocket,
    date_from: Annotated[date | None, Query(alias="from")] = None,
    date_to: Annotated[date | None, Query(alias="to")] = None,
    page: Annotated[int, Query(ge=1)] = 1,
    page_size: Annotated[int, Query(ge=1, le=100)] = 20,
):
    return ledger.statement(
        session,
        student_id=student_id,
        pocket=pocket,
        date_from=date_from,
        date_to=date_to,
        page=page,
        page_size=page_size,
    )


@router.post("/{student_id}/cards", status_code=201, response_model=CardOut)
def issue_card(student_id: uuid.UUID, body: CardIn, session: DbSession):
    return card_service.issue(session, student_id=student_id, nfc_uid=body.nfc_uid)
