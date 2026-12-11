"""Offline terminals and sync (Phase 5): offline limit defaults, exceptions on posted offline
taps, and synced taps that could not be recorded (005 data-model.md)."""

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
    UniqueConstraint,
    func,
)
from sqlalchemy.dialects.postgresql import ARRAY, JSONB, UUID
from sqlalchemy.orm import Mapped, mapped_column

from app.db import Base
from app.models.common import created_at, uuid_pk

OPEN = "OPEN"
REVIEWED = "REVIEWED"

# A posted offline tap that broke a rule the terminal could not see (FR-017).
EXCEPTION_CODES = (
    "CARD_BLOCKED",
    "WRONG_SCHOOL",
    "ITEM_NOT_ALLOWED",
    "NO_MEAL_SESSION",
    "MEAL_ALREADY_TAKEN",
    "DAILY_LIMIT_EXCEEDED",
    "RECENT_TAP",
    "PASS_INVALID",
    "OFFLINE_LIMIT_EXCEEDED",
    "CLOCK_SUSPICIOUS",
)

# A synced tap that cannot be recorded at all (FR-016).
REJECTION_CODES = (
    "CARD_UNKNOWN",
    "ITEM_UNAVAILABLE",
    "STAGE_INVALID",
    "PASS_UNKNOWN",
    "VALIDATION",
    "IDEMPOTENCY_CONFLICT",
)


class OfflineLimitDefault(Base):
    __tablename__ = "offline_limit_defaults"
    __table_args__ = (
        CheckConstraint("pocket IN ('MEALS','TRANSIT')", name="ck_offline_limit_defaults_pocket"),
        CheckConstraint("amount >= 0", name="ck_offline_limit_defaults_amount"),
    )

    pocket: Mapped[str] = mapped_column(String(10), primary_key=True)
    amount: Mapped[int] = mapped_column(BigInteger, nullable=False)
    updated_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), server_default=func.now(), onupdate=func.now(), nullable=False
    )


class OfflineException(Base):
    __tablename__ = "offline_exceptions"
    __table_args__ = (
        CheckConstraint("(sale_id IS NULL) <> (ride_id IS NULL)", name="ck_offline_exceptions_one"),
        CheckConstraint("cardinality(codes) >= 1", name="ck_offline_exceptions_codes"),
        CheckConstraint("status IN ('OPEN','REVIEWED')", name="ck_offline_exceptions_status"),
        CheckConstraint(
            "(status = 'REVIEWED') = (reviewed_at IS NOT NULL AND note IS NOT NULL)",
            name="ck_offline_exceptions_review",
        ),
        Index("ix_offline_exceptions_status_created", "status", "created_at"),
    )

    id: Mapped[uuid.UUID] = uuid_pk()
    device_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("devices.id"), nullable=False)
    sale_id: Mapped[uuid.UUID | None] = mapped_column(ForeignKey("sales.id"), unique=True)
    ride_id: Mapped[uuid.UUID | None] = mapped_column(ForeignKey("rides.id"), unique=True)
    student_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("students.id"), nullable=False)
    codes: Mapped[list[str]] = mapped_column(ARRAY(String(30)), nullable=False)
    status: Mapped[str] = mapped_column(
        String(10), nullable=False, default=OPEN, server_default=OPEN
    )
    note: Mapped[str | None] = mapped_column(String(300))
    reviewed_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    created_at: Mapped[datetime] = created_at()


class SyncRejection(Base):
    __tablename__ = "sync_rejections"
    __table_args__ = (
        UniqueConstraint("device_id", "client_id", name="uq_sync_rejections_device_client"),
        CheckConstraint("seq >= 1", name="ck_sync_rejections_seq"),
        Index("ix_sync_rejections_device_seq", "device_id", "seq"),
    )

    id: Mapped[uuid.UUID] = uuid_pk()
    device_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("devices.id"), nullable=False)
    client_id: Mapped[uuid.UUID] = mapped_column(UUID(as_uuid=True), nullable=False)
    seq: Mapped[int] = mapped_column(Integer, nullable=False)
    tapped_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False)
    code: Mapped[str] = mapped_column(String(30), nullable=False)
    detail: Mapped[str] = mapped_column(String(300), nullable=False)
    payload: Mapped[dict] = mapped_column(JSONB, nullable=False)
    created_at: Mapped[datetime] = created_at()
