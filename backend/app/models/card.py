import uuid
from datetime import datetime

from sqlalchemy import BigInteger, CheckConstraint, DateTime, ForeignKey, Index, String, func, text
from sqlalchemy.orm import Mapped, mapped_column

from app.db import Base
from app.models.common import uuid_pk

CARD_STATUSES = ("ACTIVE", "BLOCKED", "REPLACED")


class Card(Base):
    __tablename__ = "cards"
    __table_args__ = (
        CheckConstraint("status IN ('ACTIVE','BLOCKED','REPLACED')", name="ck_cards_status"),
        CheckConstraint(
            "offline_limit_meals IS NULL OR offline_limit_meals >= 0",
            name="ck_cards_offline_limit_meals",
        ),
        CheckConstraint(
            "offline_limit_transit IS NULL OR offline_limit_transit >= 0",
            name="ck_cards_offline_limit_transit",
        ),
        Index(
            "uq_cards_one_active_per_student",
            "student_id",
            unique=True,
            postgresql_where=text("status = 'ACTIVE'"),
        ),
    )

    id: Mapped[uuid.UUID] = uuid_pk()
    nfc_uid: Mapped[str] = mapped_column(String(20), unique=True, nullable=False)
    student_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("students.id"), nullable=False)
    status: Mapped[str] = mapped_column(String(10), nullable=False, default="ACTIVE")
    replaces_card_id: Mapped[uuid.UUID | None] = mapped_column(ForeignKey("cards.id"))
    # Per-card offline limit overrides (Phase 5); null means the system default.
    offline_limit_meals: Mapped[int | None] = mapped_column(BigInteger)
    offline_limit_transit: Mapped[int | None] = mapped_column(BigInteger)
    issued_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), server_default=func.now(), nullable=False
    )
    updated_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), server_default=func.now(), onupdate=func.now(), nullable=False
    )
