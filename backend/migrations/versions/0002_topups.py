"""topups and guardian sign-in

Revision ID: 0002
Revises: 0001
Create Date: 2026-12-08

"""
from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op

revision: str = "0002"
down_revision: str | Sequence[str] | None = "0001"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None

OLD_TYPES = "entry_type IN ('DEV_CREDIT','POCKET_TRANSFER','REVERSAL')"
NEW_TYPES = "entry_type IN ('DEV_CREDIT','POCKET_TRANSFER','REVERSAL','TOPUP')"


def upgrade() -> None:
    op.drop_constraint("ck_journal_entries_type", "journal_entries", type_="check")
    op.create_check_constraint("ck_journal_entries_type", "journal_entries", NEW_TYPES)

    op.create_table(
        "topups",
        sa.Column("id", sa.UUID(), nullable=False),
        sa.Column("guardian_id", sa.UUID(), nullable=False),
        sa.Column("student_id", sa.UUID(), nullable=False),
        sa.Column("pocket", sa.String(length=10), nullable=False),
        sa.Column("amount", sa.BigInteger(), nullable=False),
        sa.Column("payer_phone", sa.String(length=13), nullable=False),
        sa.Column("provider", sa.String(length=20), nullable=False),
        sa.Column("order_reference", sa.String(length=20), nullable=False),
        sa.Column("status", sa.String(length=10), nullable=False),
        sa.Column("provider_reference", sa.String(length=100), nullable=True),
        sa.Column("provider_status", sa.String(length=20), nullable=True),
        sa.Column("failure_reason", sa.String(length=300), nullable=True),
        sa.Column("idempotency_key", sa.String(length=100), nullable=False),
        sa.Column("request_hash", sa.String(length=64), nullable=False),
        sa.Column("journal_entry_id", sa.UUID(), nullable=True),
        sa.Column(
            "created_at", sa.DateTime(timezone=True), server_default=sa.text("now()"), nullable=False
        ),
        sa.Column(
            "updated_at", sa.DateTime(timezone=True), server_default=sa.text("now()"), nullable=False
        ),
        sa.CheckConstraint(
            "status IN ('PENDING','SUCCEEDED','FAILED','EXPIRED')", name="ck_topups_status"
        ),
        sa.CheckConstraint("pocket IN ('MEALS','TRANSIT')", name="ck_topups_pocket"),
        sa.CheckConstraint("amount > 0", name="ck_topups_amount"),
        sa.CheckConstraint(
            "order_reference ~ '^[A-Z0-9]{1,20}$'", name="ck_topups_order_reference"
        ),
        sa.CheckConstraint(
            "(status = 'SUCCEEDED') = (journal_entry_id IS NOT NULL)",
            name="ck_topups_entry_iff_succeeded",
        ),
        sa.ForeignKeyConstraint(["guardian_id"], ["guardians.id"]),
        sa.ForeignKeyConstraint(["student_id"], ["students.id"]),
        sa.ForeignKeyConstraint(["journal_entry_id"], ["journal_entries.id"]),
        sa.PrimaryKeyConstraint("id"),
        sa.UniqueConstraint("order_reference"),
        sa.UniqueConstraint("idempotency_key"),
        sa.UniqueConstraint("journal_entry_id"),
    )
    op.create_index("ix_topups_status_created", "topups", ["status", "created_at"])
    op.create_index("ix_topups_student_created", "topups", ["student_id", "created_at"])
    op.create_index("ix_topups_guardian_created", "topups", ["guardian_id", "created_at"])

    op.create_table(
        "guardian_otps",
        sa.Column("id", sa.UUID(), nullable=False),
        sa.Column("guardian_id", sa.UUID(), nullable=True),
        sa.Column("phone", sa.String(length=13), nullable=False),
        sa.Column("code_hash", sa.String(length=64), nullable=False),
        sa.Column("expires_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("attempts", sa.Integer(), nullable=False, server_default="0"),
        sa.Column("consumed_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column(
            "created_at", sa.DateTime(timezone=True), server_default=sa.text("now()"), nullable=False
        ),
        sa.ForeignKeyConstraint(["guardian_id"], ["guardians.id"]),
        sa.PrimaryKeyConstraint("id"),
    )
    op.create_index("ix_guardian_otps_phone_created", "guardian_otps", ["phone", "created_at"])


def downgrade() -> None:
    # Fails if TOPUP entries exist: the ledger is append-only, so they cannot be removed.
    op.drop_index("ix_guardian_otps_phone_created", table_name="guardian_otps")
    op.drop_table("guardian_otps")
    op.drop_index("ix_topups_guardian_created", table_name="topups")
    op.drop_index("ix_topups_student_created", table_name="topups")
    op.drop_index("ix_topups_status_created", table_name="topups")
    op.drop_table("topups")
    op.drop_constraint("ck_journal_entries_type", "journal_entries", type_="check")
    op.create_check_constraint("ck_journal_entries_type", "journal_entries", OLD_TYPES)
