"""Guardian portal: everything is scoped to the signed-in guardian's linked students.

A student who is not linked to the guardian is answered as not found (FR-006).
"""

import uuid
from datetime import date
from typing import Annotated

from fastapi import APIRouter, Query, Response
from sqlalchemy import select

from app.api.deps import CurrentGuardian, DbSession, IdempotencyKey
from app.api.ledger import respond
from app.api.students import student_summary
from app.ledger import service as ledger
from app.ledger.errors import not_found
from app.models import Guardian, Student, student_guardians
from app.schemas.auth import MeOut
from app.schemas.canteen import AllergensIn, CanteenSettingsOut, MealLimitIn
from app.schemas.common import Pocket
from app.schemas.ledger import EntryOut, StatementPage
from app.schemas.people import StudentSummary
from app.schemas.topups import GuardianTransferIn, TopUpIn, TopUpOut
from app.schemas.transit import CapsIn, CapsOut, PassBought, PassIn, TransitOverview
from app.services import canteen as canteen_service
from app.services import enrolment
from app.services import topups as topup_service
from app.services import transit as transit_service

router = APIRouter(prefix="/me", tags=["guardian"])


def linked_students(session, guardian: Guardian) -> list[Student]:
    return list(
        session.scalars(
            select(Student)
            .join(student_guardians, student_guardians.c.student_id == Student.id)
            .where(student_guardians.c.guardian_id == guardian.id)
            .order_by(Student.full_name, Student.id)
        )
    )


def linked_student_or_404(session, guardian: Guardian, student_id: uuid.UUID) -> Student:
    student = session.scalar(
        select(Student)
        .join(student_guardians, student_guardians.c.student_id == Student.id)
        .where(Student.id == student_id, student_guardians.c.guardian_id == guardian.id)
    )
    if student is None:
        raise not_found("Student")
    return student


def _summaries(session, students: list[Student]) -> list[dict]:
    ids = [s.id for s in students]
    balances = ledger.balances_for(session, ids)
    cards = enrolment.cards_for(session, ids)
    return [student_summary(s, balances[s.id], cards[s.id]) for s in students]


@router.get("", response_model=MeOut)
def me(guardian: CurrentGuardian):
    return guardian


@router.get("/students", response_model=list[StudentSummary])
def my_students(guardian: CurrentGuardian, session: DbSession):
    return _summaries(session, linked_students(session, guardian))


@router.get("/students/{student_id}", response_model=StudentSummary)
def my_student(student_id: uuid.UUID, guardian: CurrentGuardian, session: DbSession):
    return _summaries(session, [linked_student_or_404(session, guardian, student_id)])[0]


@router.get("/students/{student_id}/statement", response_model=StatementPage)
def my_student_statement(
    student_id: uuid.UUID,
    guardian: CurrentGuardian,
    session: DbSession,
    pocket: Pocket,
    date_from: Annotated[date | None, Query(alias="from")] = None,
    date_to: Annotated[date | None, Query(alias="to")] = None,
    page: Annotated[int, Query(ge=1)] = 1,
    page_size: Annotated[int, Query(ge=1, le=100)] = 20,
):
    linked_student_or_404(session, guardian, student_id)
    return ledger.statement(
        session,
        student_id=student_id,
        pocket=pocket,
        date_from=date_from,
        date_to=date_to,
        page=page,
        page_size=page_size,
    )


@router.post("/transfers", status_code=201, response_model=EntryOut)
def my_transfer(
    body: GuardianTransferIn,
    key: IdempotencyKey,
    guardian: CurrentGuardian,
    session: DbSession,
    response: Response,
):
    """Guardian-authorised pocket transfer (Principle III): the guardian is the signed-in one."""
    linked_student_or_404(session, guardian, body.student_id)
    entry, replayed = ledger.transfer_between_pockets(
        session,
        key=key,
        student_id=body.student_id,
        from_pocket=body.from_pocket,
        to_pocket=body.to_pocket,
        amount=body.amount,
        guardian_id=guardian.id,
        guardian_authorised=True,
    )
    return respond(response, entry, replayed)


# ---------------------------------------------------------------- canteen settings


@router.get("/students/{student_id}/canteen-settings", response_model=CanteenSettingsOut)
def my_canteen_settings(student_id: uuid.UUID, guardian: CurrentGuardian, session: DbSession):
    student = linked_student_or_404(session, guardian, student_id)
    return canteen_service.canteen_settings(session, student)


@router.put("/students/{student_id}/allergens", response_model=CanteenSettingsOut)
def set_my_allergens(
    student_id: uuid.UUID, body: AllergensIn, guardian: CurrentGuardian, session: DbSession
):
    student = linked_student_or_404(session, guardian, student_id)
    return canteen_service.set_allergens(session, student, body.allergens)


@router.put("/students/{student_id}/meal-limit", response_model=CanteenSettingsOut)
def set_my_meal_limit(
    student_id: uuid.UUID, body: MealLimitIn, guardian: CurrentGuardian, session: DbSession
):
    student = linked_student_or_404(session, guardian, student_id)
    return canteen_service.set_guardian_limit(session, student, body.daily_meal_limit)


# ---------------------------------------------------------------- transport (Phase 4)


@router.get("/students/{student_id}/transit", response_model=TransitOverview)
def my_transit(student_id: uuid.UUID, guardian: CurrentGuardian, session: DbSession):
    student = linked_student_or_404(session, guardian, student_id)
    return transit_service.transit_overview(session, student)


@router.put("/students/{student_id}/transit-caps", response_model=CapsOut)
def set_my_transit_caps(
    student_id: uuid.UUID, body: CapsIn, guardian: CurrentGuardian, session: DbSession
):
    student = linked_student_or_404(session, guardian, student_id)
    return transit_service.set_caps(session, student, body.daily_ride_cap, body.daily_spend_cap)


@router.post("/students/{student_id}/passes", status_code=201, response_model=PassBought)
def buy_my_pass(
    student_id: uuid.UUID,
    body: PassIn,
    key: IdempotencyKey,
    guardian: CurrentGuardian,
    session: DbSession,
    response: Response,
):
    """Buy a 7-day pass for one route from the Transit pocket. Replays answer 200."""
    student = linked_student_or_404(session, guardian, student_id)
    pass_, replayed = transit_service.buy_pass(
        session, student=student, route_id=body.route_id, key=key
    )
    if replayed:
        response.status_code = 200
    return transit_service.pass_bought_view(session, pass_, replayed)


# ---------------------------------------------------------------- top-ups


@router.post("/topups", status_code=201, response_model=TopUpOut)
def start_topup(
    body: TopUpIn,
    key: IdempotencyKey,
    guardian: CurrentGuardian,
    session: DbSession,
    response: Response,
):
    linked_student_or_404(session, guardian, body.student_id)
    topup, replayed = topup_service.start_topup(
        session,
        key=key,
        guardian_id=guardian.id,
        student_id=body.student_id,
        pocket=body.pocket,
        amount=body.amount,
        payer_phone=body.payer_phone,
    )
    response.status_code = 200 if replayed else 201
    return TopUpOut.build(topup, replayed)


@router.get("/topups", response_model=list[TopUpOut])
def my_topups(guardian: CurrentGuardian, session: DbSession, student_id: uuid.UUID | None = None):
    return [
        TopUpOut.build(t)
        for t in topup_service.list_for_guardian(session, guardian.id, student_id=student_id)
    ]


@router.get("/topups/{topup_id}", response_model=TopUpOut)
def my_topup(topup_id: uuid.UUID, guardian: CurrentGuardian, session: DbSession):
    return TopUpOut.build(topup_service.get_for_guardian(session, guardian.id, topup_id))


@router.post("/topups/{topup_id}/refresh", response_model=TopUpOut)
def refresh_topup(topup_id: uuid.UUID, guardian: CurrentGuardian, session: DbSession):
    topup = topup_service.get_for_guardian(session, guardian.id, topup_id)
    return TopUpOut.build(topup_service.refresh_topup(session, topup.id))
