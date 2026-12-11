"""offline sync

Revision ID: 0005
Revises: 0004
Create Date: 2026-12-11

"""
from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op
from sqlalchemy.dialects import postgresql

revision: str = "0005"
down_revision: str | Sequence[str] | None = "0004"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def _created_at() -> sa.Column:
    return sa.Column(
        "created_at", sa.DateTime(timezone=True), server_default=sa.text("now()"), nullable=False
    )


def _offline_columns(table: str) -> None:
    op.add_column(
        table, sa.Column("offline", sa.Boolean(), server_default=sa.text("false"), nullable=False)
    )
    op.add_column(table, sa.Column("device_seq", sa.Integer(), nullable=True))
    op.add_column(table, sa.Column("synced_at", sa.DateTime(timezone=True), nullable=True))
    op.add_column(table, sa.Column("device_tapped_at", sa.DateTime(timezone=True), nullable=True))
    op.create_check_constraint(
        f"ck_{table}_offline",
        table,
        "offline = (device_seq IS NOT NULL) AND offline = (synced_at IS NOT NULL)",
    )
    op.create_check_constraint(
        f"ck_{table}_device_seq", table, "device_seq IS NULL OR device_seq >= 1"
    )
    op.create_index(
        f"ix_{table}_device_seq",
        table,
        ["device_id", "device_seq"],
        postgresql_where=sa.text("device_seq IS NOT NULL"),
    )


def _drop_offline_columns(table: str) -> None:
    op.drop_index(f"ix_{table}_device_seq", table_name=table)
    op.drop_constraint(f"ck_{table}_device_seq", table, type_="check")
    op.drop_constraint(f"ck_{table}_offline", table, type_="check")
    for column in ("device_tapped_at", "synced_at", "device_seq", "offline"):
        op.drop_column(table, column)


def upgrade() -> None:
    op.create_table(
        "offline_limit_defaults",
        sa.Column("pocket", sa.String(length=10), primary_key=True),
        sa.Column("amount", sa.BigInteger(), nullable=False),
        sa.Column(
            "updated_at", sa.DateTime(timezone=True), server_default=sa.text("now()"),
            nullable=False,
        ),
        sa.CheckConstraint("pocket IN ('MEALS','TRANSIT')", name="ck_offline_limit_defaults_pocket"),
        sa.CheckConstraint("amount >= 0", name="ck_offline_limit_defaults_amount"),
    )
    op.execute(
        "INSERT INTO offline_limit_defaults (pocket, amount) VALUES ('MEALS', 2000), ('TRANSIT', 1000)"
    )

    # cards: per-card overrides
    op.add_column("cards", sa.Column("offline_limit_meals", sa.BigInteger(), nullable=True))
    op.add_column("cards", sa.Column("offline_limit_transit", sa.BigInteger(), nullable=True))
    op.create_check_constraint(
        "ck_cards_offline_limit_meals", "cards",
        "offline_limit_meals IS NULL OR offline_limit_meals >= 0",
    )
    op.create_check_constraint(
        "ck_cards_offline_limit_transit", "cards",
        "offline_limit_transit IS NULL OR offline_limit_transit >= 0",
    )

    # devices: sync state
    op.add_column("devices", sa.Column("last_refresh_at", sa.DateTime(timezone=True), nullable=True))
    op.add_column("devices", sa.Column("last_sync_at", sa.DateTime(timezone=True), nullable=True))
    op.add_column(
        "devices",
        sa.Column("reported_queue_length", sa.Integer(), server_default=sa.text("0"), nullable=False),
    )
    op.create_check_constraint(
        "ck_devices_reported_queue", "devices", "reported_queue_length >= 0"
    )

    _offline_columns("sales")
    _offline_columns("rides")

    op.create_table(
        "offline_exceptions",
        sa.Column("id", sa.UUID(), primary_key=True),
        sa.Column("device_id", sa.UUID(), sa.ForeignKey("devices.id"), nullable=False),
        sa.Column("sale_id", sa.UUID(), sa.ForeignKey("sales.id"), nullable=True, unique=True),
        sa.Column("ride_id", sa.UUID(), sa.ForeignKey("rides.id"), nullable=True, unique=True),
        sa.Column("student_id", sa.UUID(), sa.ForeignKey("students.id"), nullable=False),
        sa.Column("codes", postgresql.ARRAY(sa.String(length=30)), nullable=False),
        sa.Column("status", sa.String(length=10), server_default="OPEN", nullable=False),
        sa.Column("note", sa.String(length=300), nullable=True),
        sa.Column("reviewed_at", sa.DateTime(timezone=True), nullable=True),
        _created_at(),
        sa.CheckConstraint("(sale_id IS NULL) <> (ride_id IS NULL)", name="ck_offline_exceptions_one"),
        sa.CheckConstraint("cardinality(codes) >= 1", name="ck_offline_exceptions_codes"),
        sa.CheckConstraint("status IN ('OPEN','REVIEWED')", name="ck_offline_exceptions_status"),
        sa.CheckConstraint(
            "(status = 'REVIEWED') = (reviewed_at IS NOT NULL AND note IS NOT NULL)",
            name="ck_offline_exceptions_review",
        ),
    )
    op.create_index(
        "ix_offline_exceptions_status_created", "offline_exceptions", ["status", "created_at"]
    )

    op.create_table(
        "sync_rejections",
        sa.Column("id", sa.UUID(), primary_key=True),
        sa.Column("device_id", sa.UUID(), sa.ForeignKey("devices.id"), nullable=False),
        sa.Column("client_id", sa.UUID(), nullable=False),
        sa.Column("seq", sa.Integer(), nullable=False),
        sa.Column("tapped_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("code", sa.String(length=30), nullable=False),
        sa.Column("detail", sa.String(length=300), nullable=False),
        sa.Column("payload", postgresql.JSONB(), nullable=False),
        _created_at(),
        sa.UniqueConstraint("device_id", "client_id", name="uq_sync_rejections_device_client"),
        sa.CheckConstraint("seq >= 1", name="ck_sync_rejections_seq"),
    )
    op.create_index("ix_sync_rejections_device_seq", "sync_rejections", ["device_id", "seq"])


def downgrade() -> None:
    op.drop_index("ix_sync_rejections_device_seq", table_name="sync_rejections")
    op.drop_table("sync_rejections")
    op.drop_index("ix_offline_exceptions_status_created", table_name="offline_exceptions")
    op.drop_table("offline_exceptions")

    _drop_offline_columns("rides")
    _drop_offline_columns("sales")

    op.drop_constraint("ck_devices_reported_queue", "devices", type_="check")
    for column in ("reported_queue_length", "last_sync_at", "last_refresh_at"):
        op.drop_column("devices", column)

    op.drop_constraint("ck_cards_offline_limit_transit", "cards", type_="check")
    op.drop_constraint("ck_cards_offline_limit_meals", "cards", type_="check")
    op.drop_column("cards", "offline_limit_transit")
    op.drop_column("cards", "offline_limit_meals")

    op.drop_table("offline_limit_defaults")
