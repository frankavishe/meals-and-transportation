import uuid
from datetime import datetime

from sqlalchemy import (
    BigInteger,
    CheckConstraint,
    ForeignKey,
    Index,
    String,
    UniqueConstraint,
    text,
)
from sqlalchemy.orm import Mapped, mapped_column, relationship

from app.db import Base
from app.models.common import created_at, uuid_pk

STUDENT_MEALS = "STUDENT_MEALS"
STUDENT_TRANSIT = "STUDENT_TRANSIT"
TOPUP_CLEARING = "TOPUP_CLEARING"
MERCHANT_PAYABLE = "MERCHANT_PAYABLE"
OPERATOR_PAYABLE = "OPERATOR_PAYABLE"
STUDENT_KINDS = (STUDENT_MEALS, STUDENT_TRANSIT)
SYSTEM_KINDS = (TOPUP_CLEARING, MERCHANT_PAYABLE, OPERATOR_PAYABLE)
ACCOUNT_KINDS = STUDENT_KINDS + SYSTEM_KINDS

POCKET_TO_KIND = {"MEALS": STUDENT_MEALS, "TRANSIT": STUDENT_TRANSIT}

DEV_CREDIT = "DEV_CREDIT"
POCKET_TRANSFER = "POCKET_TRANSFER"
REVERSAL = "REVERSAL"
TOPUP = "TOPUP"
MEAL_PURCHASE = "MEAL_PURCHASE"
FARE_PAYMENT = "FARE_PAYMENT"
PASS_PURCHASE = "PASS_PURCHASE"
ENTRY_TYPES = (
    DEV_CREDIT, POCKET_TRANSFER, REVERSAL, TOPUP, MEAL_PURCHASE, FARE_PAYMENT, PASS_PURCHASE
)


class Account(Base):
    __tablename__ = "accounts"
    __table_args__ = (
        CheckConstraint(
            "kind IN ('STUDENT_MEALS','STUDENT_TRANSIT','TOPUP_CLEARING',"
            "'MERCHANT_PAYABLE','OPERATOR_PAYABLE')",
            name="ck_accounts_kind",
        ),
        CheckConstraint(
            "starts_with(kind, 'STUDENT_') = (student_id IS NOT NULL)", name="ck_accounts_owner"
        ),
        UniqueConstraint("student_id", "kind", name="uq_accounts_student_kind"),
        Index(
            "uq_accounts_system_kind",
            "kind",
            unique=True,
            postgresql_where=text("student_id IS NULL"),
        ),
    )

    id: Mapped[uuid.UUID] = uuid_pk()
    kind: Mapped[str] = mapped_column(String(20), nullable=False)
    student_id: Mapped[uuid.UUID | None] = mapped_column(ForeignKey("students.id"))
    created_at: Mapped[datetime] = created_at()


class JournalEntry(Base):
    __tablename__ = "journal_entries"
    __table_args__ = (
        CheckConstraint(
            "entry_type IN ('DEV_CREDIT','POCKET_TRANSFER','REVERSAL','TOPUP','MEAL_PURCHASE',"
            "'FARE_PAYMENT','PASS_PURCHASE')",
            name="ck_journal_entries_type",
        ),
        CheckConstraint(
            "char_length(idempotency_key) BETWEEN 1 AND 100", name="ck_journal_entries_key_len"
        ),
    )

    id: Mapped[uuid.UUID] = uuid_pk()
    entry_type: Mapped[str] = mapped_column(String(30), nullable=False)
    description: Mapped[str] = mapped_column(String(300), nullable=False, default="")
    idempotency_key: Mapped[str] = mapped_column(String(100), unique=True, nullable=False)
    request_hash: Mapped[str] = mapped_column(String(64), nullable=False)
    reverses_entry_id: Mapped[uuid.UUID | None] = mapped_column(
        ForeignKey("journal_entries.id"), unique=True
    )
    created_at: Mapped[datetime] = created_at()

    postings: Mapped[list["Posting"]] = relationship(
        back_populates="entry", order_by="Posting.id", lazy="selectin"
    )


class Posting(Base):
    __tablename__ = "postings"
    __table_args__ = (
        CheckConstraint("amount <> 0", name="ck_postings_nonzero"),
        Index("ix_postings_account_entry", "account_id", "entry_id"),
    )

    id: Mapped[int] = mapped_column(BigInteger, primary_key=True, autoincrement=True)
    entry_id: Mapped[uuid.UUID] = mapped_column(
        ForeignKey("journal_entries.id"), nullable=False, index=True
    )
    account_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("accounts.id"), nullable=False)
    amount: Mapped[int] = mapped_column(BigInteger, nullable=False)

    entry: Mapped[JournalEntry] = relationship(back_populates="postings")
    account: Mapped[Account] = relationship(lazy="joined")
