"""Schools, guardians and students (US1). Students get MEALS and TRANSIT pockets on enrolment."""

import uuid

from sqlalchemy import select
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session, selectinload

from app.ledger.errors import DomainError, not_found
from app.models import Account, Card, Guardian, School, Student
from app.models.ledger import STUDENT_MEALS, STUDENT_TRANSIT


def create_school(session: Session, *, name: str, location: str | None) -> School:
    if session.scalar(select(School.id).where(School.name == name)):
        raise DomainError("DUPLICATE", f"A school named {name!r} already exists")
    school = School(name=name, location=location)
    session.add(school)
    _commit_unique(session, "A school with this name already exists")
    return school


def list_schools(session: Session) -> list[School]:
    return list(session.scalars(select(School).order_by(School.name)))


def create_guardian(session: Session, *, name: str, phone: str) -> Guardian:
    if session.scalar(select(Guardian.id).where(Guardian.phone == phone)):
        raise DomainError("DUPLICATE", "A guardian with this phone number already exists")
    guardian = Guardian(name=name, phone=phone)
    session.add(guardian)
    _commit_unique(session, "A guardian with this phone number already exists")
    return guardian


def find_guardians(session: Session, phone: str | None) -> list[Guardian]:
    query = select(Guardian).order_by(Guardian.name)
    if phone:
        query = query.where(Guardian.phone == phone)
    return list(session.scalars(query))


def enrol_student(
    session: Session,
    *,
    school_id: uuid.UUID,
    full_name: str,
    class_name: str,
    guardian_ids: list[uuid.UUID],
) -> Student:
    if session.get(School, school_id) is None:
        raise not_found("School")
    guardians = list(session.scalars(select(Guardian).where(Guardian.id.in_(guardian_ids))))
    if len(guardians) != len(set(guardian_ids)):
        raise not_found("Guardian")

    student = Student(
        school_id=school_id, full_name=full_name, class_name=class_name, guardians=guardians
    )
    session.add(student)
    session.flush()
    session.add_all(
        [
            Account(kind=STUDENT_MEALS, student_id=student.id),
            Account(kind=STUDENT_TRANSIT, student_id=student.id),
        ]
    )
    session.commit()
    return student


def get_student(session: Session, student_id: uuid.UUID) -> Student:
    student = session.scalar(
        select(Student)
        .where(Student.id == student_id)
        .options(selectinload(Student.guardians), selectinload(Student.school))
    )
    if student is None:
        raise not_found("Student")
    return student


def list_students(
    session: Session, *, school_id: uuid.UUID | None = None, q: str | None = None
) -> list[Student]:
    query = select(Student).options(selectinload(Student.school)).order_by(Student.full_name)
    if school_id:
        query = query.where(Student.school_id == school_id)
    if q:
        query = query.where(Student.full_name.ilike(f"%{q}%"))
    return list(session.scalars(query.limit(500)))


def cards_for(session: Session, student_ids: list[uuid.UUID]) -> dict[uuid.UUID, list[Card]]:
    out: dict[uuid.UUID, list[Card]] = {sid: [] for sid in student_ids}
    if student_ids:
        for card in session.scalars(
            select(Card).where(Card.student_id.in_(student_ids)).order_by(Card.issued_at.desc())
        ):
            out[card.student_id].append(card)
    return out


def _commit_unique(session: Session, message: str) -> None:
    try:
        session.commit()
    except IntegrityError as exc:
        session.rollback()
        raise DomainError("DUPLICATE", message) from exc
