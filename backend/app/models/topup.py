import uuid
from datetime import datetime

from sqlalchemy import (
    BigInteger,
    CheckConstraint,
    DateTime,
    ForeignKey,
    Index,
    Integer,
    String,
    func,
)
from sqlalchemy.orm import Mapped, mapped_column, relationship

from app.db import Base
from app.models.common import created_at, uuid_pk
from app.models.people import Guardian, Student

PENDING = "PENDING"
SUCCEEDED = "SUCCEEDED"
FAILED = "FAILED"
EXPIRED = "EXPIRED"
TOPUP_STATUSES = (PENDING, SUCCEEDED, FAILED, EXPIRED)

AMOUNT_MISMATCH = "AMOUNT_MISMATCH"


class TopUp(Base):
    """A guardian's mobile-money payment into one student pocket.

    An operational record (it is updated as the payment progresses); the money itself
    moves only through the append-only ledger, via `journal_entry_id`.
    """

    __tablename__ = "topups"
    __table_args__ = (
        CheckConstraint(
            "status IN ('PENDING','SUCCEEDED','FAILED','EXPIRED')", name="ck_topups_status"
        ),
        CheckConstraint("pocket IN ('MEALS','TRANSIT')", name="ck_topups_pocket"),
        CheckConstraint("amount > 0", name="ck_topups_amount"),
        CheckConstraint("order_reference ~ '^[A-Z0-9]{1,20}$'", name="ck_topups_order_reference"),
        CheckConstraint(
            "(status = 'SUCCEEDED') = (journal_entry_id IS NOT NULL)",
            name="ck_topups_entry_iff_succeeded",
        ),
        Index("ix_topups_status_created", "status", "created_at"),
        Index("ix_topups_student_created", "student_id", "created_at"),
        Index("ix_topups_guardian_created", "guardian_id", "created_at"),
    )

    id: Mapped[uuid.UUID] = uuid_pk()
    guardian_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("guardians.id"), nullable=False)
    student_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("students.id"), nullable=False)
    pocket: Mapped[str] = mapped_column(String(10), nullable=False)
    amount: Mapped[int] = mapped_column(BigInteger, nullable=False)
    payer_phone: Mapped[str] = mapped_column(String(13), nullable=False)
    provider: Mapped[str] = mapped_column(String(20), nullable=False)
    order_reference: Mapped[str] = mapped_column(String(20), unique=True, nullable=False)
    status: Mapped[str] = mapped_column(String(10), nullable=False, default=PENDING)
    provider_reference: Mapped[str | None] = mapped_column(String(100))
    provider_status: Mapped[str | None] = mapped_column(String(20))
    failure_reason: Mapped[str | None] = mapped_column(String(300))
    idempotency_key: Mapped[str] = mapped_column(String(100), unique=True, nullable=False)
    request_hash: Mapped[str] = mapped_column(String(64), nullable=False)
    journal_entry_id: Mapped[uuid.UUID | None] = mapped_column(
        ForeignKey("journal_entries.id"), unique=True
    )
    created_at: Mapped[datetime] = created_at()
    updated_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), server_default=func.now(), onupdate=func.now(), nullable=False
    )

    student: Mapped[Student] = relationship(lazy="joined")
    guardian: Mapped[Guardian] = relationship(lazy="joined")


class GuardianOtp(Base):
    """A one-time sign-in code. Only an HMAC of the code is stored."""

    __tablename__ = "guardian_otps"
    __table_args__ = (Index("ix_guardian_otps_phone_created", "phone", "created_at"),)

    id: Mapped[uuid.UUID] = uuid_pk()
    # NULL for an unknown phone: the row only counts towards the rate limit, so the
    # response (including 429) is the same whether or not the number is registered.
    guardian_id: Mapped[uuid.UUID | None] = mapped_column(ForeignKey("guardians.id"))
    phone: Mapped[str] = mapped_column(String(13), nullable=False)
    code_hash: Mapped[str] = mapped_column(String(64), nullable=False)
    expires_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False)
    attempts: Mapped[int] = mapped_column(Integer, nullable=False, default=0)
    consumed_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    created_at: Mapped[datetime] = created_at()
