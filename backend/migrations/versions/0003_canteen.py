"""canteen point of sale

Revision ID: 0003
Revises: 0002
Create Date: 2026-12-10

"""
from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op
from sqlalchemy.dialects import postgresql

revision: str = "0003"
down_revision: str | Sequence[str] | None = "0002"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None

OLD_TYPES = "entry_type IN ('DEV_CREDIT','POCKET_TRANSFER','REVERSAL','TOPUP')"
NEW_TYPES = "entry_type IN ('DEV_CREDIT','POCKET_TRANSFER','REVERSAL','TOPUP','MEAL_PURCHASE')"

# Frozen copy of app.models.canteen.ALLERGENS at the time of this migration.
ALLERGENS = "'PEANUT','TREE_NUT','MILK','EGG','FISH','SHELLFISH','WHEAT','SOY','SESAME'"


def _created_at() -> sa.Column:
    return sa.Column(
        "created_at", sa.DateTime(timezone=True), server_default=sa.text("now()"), nullable=False
    )


def upgrade() -> None:
    op.drop_constraint("ck_journal_entries_type", "journal_entries", type_="check")
    op.create_check_constraint("ck_journal_entries_type", "journal_entries", NEW_TYPES)

    op.add_column("schools", sa.Column("daily_meal_limit", sa.BigInteger(), nullable=True))
    op.create_check_constraint(
        "ck_schools_daily_meal_limit", "schools", "daily_meal_limit IS NULL OR daily_meal_limit > 0"
    )
    op.add_column(
        "students", sa.Column("guardian_daily_meal_limit", sa.BigInteger(), nullable=True)
    )
    op.create_check_constraint(
        "ck_students_guardian_daily_meal_limit",
        "students",
        "guardian_daily_meal_limit IS NULL OR guardian_daily_meal_limit > 0",
    )

    op.create_table(
        "canteens",
        sa.Column("id", sa.UUID(), nullable=False),
        sa.Column("school_id", sa.UUID(), nullable=False),
        sa.Column("name", sa.String(length=200), nullable=False),
        _created_at(),
        sa.CheckConstraint("char_length(name) BETWEEN 1 AND 200", name="ck_canteens_name"),
        sa.ForeignKeyConstraint(["school_id"], ["schools.id"]),
        sa.PrimaryKeyConstraint("id"),
        sa.UniqueConstraint("school_id", "name", name="uq_canteens_school_name"),
    )

    op.create_table(
        "meal_sessions",
        sa.Column("id", sa.UUID(), nullable=False),
        sa.Column("canteen_id", sa.UUID(), nullable=False),
        sa.Column("code", sa.String(length=20), nullable=False),
        sa.Column("start_time", sa.Time(), nullable=False),
        sa.Column("end_time", sa.Time(), nullable=False),
        sa.CheckConstraint("code ~ '^[A-Z_]{2,20}$'", name="ck_meal_sessions_code"),
        sa.CheckConstraint("start_time < end_time", name="ck_meal_sessions_times"),
        sa.ForeignKeyConstraint(["canteen_id"], ["canteens.id"]),
        sa.PrimaryKeyConstraint("id"),
        sa.UniqueConstraint("canteen_id", "code", name="uq_meal_sessions_canteen_code"),
    )

    op.create_table(
        "menu_items",
        sa.Column("id", sa.UUID(), nullable=False),
        sa.Column("canteen_id", sa.UUID(), nullable=False),
        sa.Column("name", sa.String(length=100), nullable=False),
        sa.Column("price", sa.BigInteger(), nullable=False),
        sa.Column("is_meal", sa.Boolean(), server_default=sa.text("false"), nullable=False),
        sa.Column(
            "allergens",
            postgresql.ARRAY(sa.Text()),
            server_default=sa.text("'{}'"),
            nullable=False,
        ),
        sa.Column("active", sa.Boolean(), server_default=sa.text("true"), nullable=False),
        _created_at(),
        sa.Column(
            "updated_at", sa.DateTime(timezone=True), server_default=sa.text("now()"), nullable=False
        ),
        sa.CheckConstraint("char_length(name) BETWEEN 1 AND 100", name="ck_menu_items_name"),
        sa.CheckConstraint("price > 0", name="ck_menu_items_price"),
        sa.CheckConstraint(
            f"allergens <@ ARRAY[{ALLERGENS}]::text[]", name="ck_menu_items_allergens"
        ),
        sa.ForeignKeyConstraint(["canteen_id"], ["canteens.id"]),
        sa.PrimaryKeyConstraint("id"),
    )
    op.create_index("ix_menu_items_canteen", "menu_items", ["canteen_id"])

    op.create_table(
        "student_allergens",
        sa.Column("student_id", sa.UUID(), nullable=False),
        sa.Column("allergen", sa.String(length=20), nullable=False),
        sa.CheckConstraint(f"allergen IN ({ALLERGENS})", name="ck_student_allergens_allergen"),
        sa.ForeignKeyConstraint(["student_id"], ["students.id"]),
        sa.PrimaryKeyConstraint("student_id", "allergen"),
    )

    op.create_table(
        "devices",
        sa.Column("id", sa.UUID(), nullable=False),
        sa.Column("kind", sa.String(length=20), nullable=False),
        sa.Column("canteen_id", sa.UUID(), nullable=True),
        sa.Column("label", sa.String(length=100), nullable=False),
        sa.Column("status", sa.String(length=10), server_default="ACTIVE", nullable=False),
        _created_at(),
        sa.Column("last_seen_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("revoked_at", sa.DateTime(timezone=True), nullable=True),
        sa.CheckConstraint("kind IN ('CANTEEN')", name="ck_devices_kind"),
        sa.CheckConstraint("kind <> 'CANTEEN' OR canteen_id IS NOT NULL", name="ck_devices_canteen"),
        sa.CheckConstraint("char_length(label) BETWEEN 1 AND 100", name="ck_devices_label"),
        sa.CheckConstraint("status IN ('ACTIVE','REVOKED')", name="ck_devices_status"),
        sa.ForeignKeyConstraint(["canteen_id"], ["canteens.id"]),
        sa.PrimaryKeyConstraint("id"),
    )

    op.create_table(
        "device_nonces",
        sa.Column("device_id", sa.UUID(), nullable=False),
        sa.Column("nonce", sa.String(length=64), nullable=False),
        _created_at(),
        sa.CheckConstraint("char_length(nonce) BETWEEN 16 AND 64", name="ck_device_nonces_nonce"),
        sa.ForeignKeyConstraint(["device_id"], ["devices.id"]),
        sa.PrimaryKeyConstraint("device_id", "nonce"),
    )
    op.create_index("ix_device_nonces_created_at", "device_nonces", ["created_at"])

    op.create_table(
        "sales",
        sa.Column("id", sa.UUID(), nullable=False),
        sa.Column("device_id", sa.UUID(), nullable=False),
        sa.Column("canteen_id", sa.UUID(), nullable=False),
        sa.Column("student_id", sa.UUID(), nullable=False),
        sa.Column("card_id", sa.UUID(), nullable=False),
        sa.Column("client_sale_id", sa.UUID(), nullable=False),
        sa.Column("request_hash", sa.String(length=64), nullable=False),
        sa.Column("total", sa.BigInteger(), nullable=False),
        sa.Column("session_code", sa.String(length=20), nullable=True),
        sa.Column("status", sa.String(length=10), server_default="POSTED", nullable=False),
        sa.Column("journal_entry_id", sa.UUID(), nullable=False),
        sa.Column("void_entry_id", sa.UUID(), nullable=True),
        sa.Column("void_reason", sa.String(length=300), nullable=True),
        _created_at(),
        sa.Column("voided_at", sa.DateTime(timezone=True), nullable=True),
        sa.CheckConstraint("total > 0", name="ck_sales_total"),
        sa.CheckConstraint("status IN ('POSTED','VOIDED')", name="ck_sales_status"),
        sa.CheckConstraint(
            "(status = 'VOIDED') = (void_entry_id IS NOT NULL)", name="ck_sales_void_entry"
        ),
        sa.ForeignKeyConstraint(["device_id"], ["devices.id"]),
        sa.ForeignKeyConstraint(["canteen_id"], ["canteens.id"]),
        sa.ForeignKeyConstraint(["student_id"], ["students.id"]),
        sa.ForeignKeyConstraint(["card_id"], ["cards.id"]),
        sa.ForeignKeyConstraint(["journal_entry_id"], ["journal_entries.id"]),
        sa.ForeignKeyConstraint(["void_entry_id"], ["journal_entries.id"]),
        sa.PrimaryKeyConstraint("id"),
        sa.UniqueConstraint("device_id", "client_sale_id", name="uq_sales_device_client"),
        sa.UniqueConstraint("journal_entry_id"),
        sa.UniqueConstraint("void_entry_id"),
    )
    op.create_index("ix_sales_student_created", "sales", ["student_id", "created_at"])
    op.create_index("ix_sales_canteen_created", "sales", ["canteen_id", "created_at"])

    op.create_table(
        "sale_items",
        sa.Column("id", sa.BigInteger(), autoincrement=True, nullable=False),
        sa.Column("sale_id", sa.UUID(), nullable=False),
        sa.Column("menu_item_id", sa.UUID(), nullable=False),
        sa.Column("name", sa.String(length=100), nullable=False),
        sa.Column("unit_price", sa.BigInteger(), nullable=False),
        sa.Column("is_meal", sa.Boolean(), nullable=False),
        sa.Column("qty", sa.Integer(), nullable=False),
        sa.CheckConstraint("unit_price > 0", name="ck_sale_items_unit_price"),
        sa.CheckConstraint("qty BETWEEN 1 AND 20", name="ck_sale_items_qty"),
        sa.ForeignKeyConstraint(["sale_id"], ["sales.id"]),
        sa.ForeignKeyConstraint(["menu_item_id"], ["menu_items.id"]),
        sa.PrimaryKeyConstraint("id"),
    )
    op.create_index("ix_sale_items_sale_id", "sale_items", ["sale_id"])


def downgrade() -> None:
    # Fails if MEAL_PURCHASE entries exist: the ledger is append-only, so they cannot be removed.
    op.drop_index("ix_sale_items_sale_id", table_name="sale_items")
    op.drop_table("sale_items")
    op.drop_index("ix_sales_canteen_created", table_name="sales")
    op.drop_index("ix_sales_student_created", table_name="sales")
    op.drop_table("sales")
    op.drop_index("ix_device_nonces_created_at", table_name="device_nonces")
    op.drop_table("device_nonces")
    op.drop_table("devices")
    op.drop_table("student_allergens")
    op.drop_index("ix_menu_items_canteen", table_name="menu_items")
    op.drop_table("menu_items")
    op.drop_table("meal_sessions")
    op.drop_table("canteens")
    op.drop_constraint("ck_students_guardian_daily_meal_limit", "students", type_="check")
    op.drop_column("students", "guardian_daily_meal_limit")
    op.drop_constraint("ck_schools_daily_meal_limit", "schools", type_="check")
    op.drop_column("schools", "daily_meal_limit")
    op.drop_constraint("ck_journal_entries_type", "journal_entries", type_="check")
    op.create_check_constraint("ck_journal_entries_type", "journal_entries", OLD_TYPES)
