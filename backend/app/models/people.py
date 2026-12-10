import uuid
from datetime import datetime

from sqlalchemy import BigInteger, CheckConstraint, Column, ForeignKey, Integer, String, Table
from sqlalchemy.orm import Mapped, mapped_column, relationship

from app.db import Base
from app.models.common import created_at, uuid_pk
from app.models.school import School

student_guardians = Table(
    "student_guardians",
    Base.metadata,
    Column("student_id", ForeignKey("students.id"), primary_key=True),
    Column("guardian_id", ForeignKey("guardians.id"), primary_key=True),
)


class Guardian(Base):
    __tablename__ = "guardians"

    id: Mapped[uuid.UUID] = uuid_pk()
    name: Mapped[str] = mapped_column(String(200), nullable=False)
    phone: Mapped[str] = mapped_column(String(13), unique=True, nullable=False)
    created_at: Mapped[datetime] = created_at()


class Student(Base):
    __tablename__ = "students"
    __table_args__ = (
        CheckConstraint(
            "guardian_daily_meal_limit IS NULL OR guardian_daily_meal_limit > 0",
            name="ck_students_guardian_daily_meal_limit",
        ),
        CheckConstraint(
            "transit_daily_ride_cap IS NULL OR transit_daily_ride_cap > 0",
            name="ck_students_transit_daily_ride_cap",
        ),
        CheckConstraint(
            "transit_daily_spend_cap IS NULL OR transit_daily_spend_cap > 0",
            name="ck_students_transit_daily_spend_cap",
        ),
    )

    id: Mapped[uuid.UUID] = uuid_pk()
    school_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("schools.id"), nullable=False)
    full_name: Mapped[str] = mapped_column(String(200), nullable=False)
    class_name: Mapped[str] = mapped_column(String(50), nullable=False)
    # Set by any linked guardian; the last write wins (Phase 3).
    guardian_daily_meal_limit: Mapped[int | None] = mapped_column(BigInteger)
    # Daily daladala caps, set by any linked guardian; the last write wins (Phase 4).
    transit_daily_ride_cap: Mapped[int | None] = mapped_column(Integer)
    transit_daily_spend_cap: Mapped[int | None] = mapped_column(BigInteger)
    created_at: Mapped[datetime] = created_at()

    school: Mapped[School] = relationship()
    guardians: Mapped[list[Guardian]] = relationship(secondary=student_guardians)
