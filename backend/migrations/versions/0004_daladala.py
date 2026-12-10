"""daladala fares

Revision ID: 0004
Revises: 0003
Create Date: 2026-12-10

"""
from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op

revision: str = "0004"
down_revision: str | Sequence[str] | None = "0003"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None

OLD_TYPES = "entry_type IN ('DEV_CREDIT','POCKET_TRANSFER','REVERSAL','TOPUP','MEAL_PURCHASE')"
NEW_TYPES = (
    "entry_type IN ('DEV_CREDIT','POCKET_TRANSFER','REVERSAL','TOPUP','MEAL_PURCHASE',"
    "'FARE_PAYMENT','PASS_PURCHASE')"
)


def _created_at() -> sa.Column:
    return sa.Column(
        "created_at", sa.DateTime(timezone=True), server_default=sa.text("now()"), nullable=False
    )


def upgrade() -> None:
    op.drop_constraint("ck_journal_entries_type", "journal_entries", type_="check")
    op.create_check_constraint("ck_journal_entries_type", "journal_entries", NEW_TYPES)

    op.add_column("students", sa.Column("transit_daily_ride_cap", sa.Integer(), nullable=True))
    op.create_check_constraint(
        "ck_students_transit_daily_ride_cap",
        "students",
        "transit_daily_ride_cap IS NULL OR transit_daily_ride_cap > 0",
    )
    op.add_column("students", sa.Column("transit_daily_spend_cap", sa.BigInteger(), nullable=True))
    op.create_check_constraint(
        "ck_students_transit_daily_spend_cap",
        "students",
        "transit_daily_spend_cap IS NULL OR transit_daily_spend_cap > 0",
    )

    op.create_table(
        "operators",
        sa.Column("id", sa.UUID(), nullable=False),
        sa.Column("name", sa.String(length=200), nullable=False),
        sa.Column("kind", sa.String(length=10), nullable=False),
        _created_at(),
        sa.CheckConstraint("char_length(name) BETWEEN 1 AND 200", name="ck_operators_name"),
        sa.CheckConstraint("kind IN ('SACCO','OWNER')", name="ck_operators_kind"),
        sa.PrimaryKeyConstraint("id"),
        sa.UniqueConstraint("name"),
    )

    op.create_table(
        "conductors",
        sa.Column("id", sa.UUID(), nullable=False),
        sa.Column("operator_id", sa.UUID(), nullable=False),
        sa.Column("name", sa.String(length=200), nullable=False),
        sa.Column("phone", sa.String(length=20), nullable=False),
        _created_at(),
        sa.CheckConstraint("char_length(name) BETWEEN 1 AND 200", name="ck_conductors_name"),
        sa.ForeignKeyConstraint(["operator_id"], ["operators.id"]),
        sa.PrimaryKeyConstraint("id"),
        sa.UniqueConstraint("operator_id", "phone", name="uq_conductors_operator_phone"),
    )

    op.create_table(
        "routes",
        sa.Column("id", sa.UUID(), nullable=False),
        sa.Column("operator_id", sa.UUID(), nullable=False),
        sa.Column("latra_code", sa.String(length=20), nullable=False),
        sa.Column("origin", sa.String(length=100), nullable=False),
        sa.Column("destination", sa.String(length=100), nullable=False),
        sa.Column("fare_kind", sa.String(length=10), nullable=True),
        sa.Column("pass_price", sa.BigInteger(), nullable=True),
        sa.Column("active", sa.Boolean(), server_default=sa.text("true"), nullable=False),
        _created_at(),
        sa.Column(
            "updated_at", sa.DateTime(timezone=True), server_default=sa.text("now()"),
            nullable=False,
        ),
        sa.CheckConstraint("latra_code ~ '^[A-Z0-9-]{1,20}$'", name="ck_routes_code"),
        sa.CheckConstraint("char_length(origin) BETWEEN 1 AND 100", name="ck_routes_origin"),
        sa.CheckConstraint(
            "char_length(destination) BETWEEN 1 AND 100", name="ck_routes_destination"
        ),
        sa.CheckConstraint(
            "fare_kind IS NULL OR fare_kind IN ('FLAT','STAGE')", name="ck_routes_fare_kind"
        ),
        sa.CheckConstraint("pass_price IS NULL OR pass_price > 0", name="ck_routes_pass_price"),
        sa.ForeignKeyConstraint(["operator_id"], ["operators.id"]),
        sa.PrimaryKeyConstraint("id"),
        sa.UniqueConstraint("operator_id", "latra_code", name="uq_routes_operator_code"),
    )

    op.create_table(
        "route_stages",
        sa.Column("id", sa.UUID(), nullable=False),
        sa.Column("route_id", sa.UUID(), nullable=False),
        sa.Column("seq", sa.Integer(), nullable=False),
        sa.Column("name", sa.String(length=100), nullable=False),
        sa.CheckConstraint("seq >= 1", name="ck_route_stages_seq"),
        sa.CheckConstraint("char_length(name) BETWEEN 1 AND 100", name="ck_route_stages_name"),
        sa.ForeignKeyConstraint(["route_id"], ["routes.id"]),
        sa.PrimaryKeyConstraint("id"),
        sa.UniqueConstraint("route_id", "seq", name="uq_route_stages_seq"),
        sa.UniqueConstraint("route_id", "name", name="uq_route_stages_name"),
    )
    op.create_index("ix_route_stages_route_id", "route_stages", ["route_id"])

    op.create_table(
        "fare_bands",
        sa.Column("route_id", sa.UUID(), nullable=False),
        sa.Column("stages", sa.Integer(), nullable=False),
        sa.Column("adult_fare", sa.BigInteger(), nullable=False),
        sa.Column("student_fare", sa.BigInteger(), nullable=False),
        sa.CheckConstraint("stages >= 1", name="ck_fare_bands_stages"),
        sa.CheckConstraint("adult_fare > 0", name="ck_fare_bands_adult"),
        sa.CheckConstraint("student_fare > 0", name="ck_fare_bands_student"),
        sa.CheckConstraint("student_fare <= adult_fare", name="ck_fare_bands_concession"),
        sa.ForeignKeyConstraint(["route_id"], ["routes.id"]),
        sa.PrimaryKeyConstraint("route_id", "stages"),
    )

    op.create_table(
        "vehicles",
        sa.Column("id", sa.UUID(), nullable=False),
        sa.Column("operator_id", sa.UUID(), nullable=False),
        sa.Column("plate", sa.String(length=10), nullable=False),
        sa.Column("route_id", sa.UUID(), nullable=True),
        sa.Column("conductor_id", sa.UUID(), nullable=True),
        sa.Column("active", sa.Boolean(), server_default=sa.text("true"), nullable=False),
        _created_at(),
        sa.CheckConstraint("plate ~ '^[A-Z0-9]{4,10}$'", name="ck_vehicles_plate"),
        sa.ForeignKeyConstraint(["operator_id"], ["operators.id"]),
        sa.ForeignKeyConstraint(["route_id"], ["routes.id"]),
        sa.ForeignKeyConstraint(["conductor_id"], ["conductors.id"]),
        sa.PrimaryKeyConstraint("id"),
        sa.UniqueConstraint("plate"),
    )
    op.create_index(
        "uq_vehicles_conductor",
        "vehicles",
        ["conductor_id"],
        unique=True,
        postgresql_where=sa.text("conductor_id IS NOT NULL"),
    )

    op.add_column("devices", sa.Column("vehicle_id", sa.UUID(), nullable=True))
    op.create_foreign_key("devices_vehicle_id_fkey", "devices", "vehicles", ["vehicle_id"], ["id"])
    op.drop_constraint("ck_devices_kind", "devices", type_="check")
    op.create_check_constraint("ck_devices_kind", "devices", "kind IN ('CANTEEN','DALADALA')")
    op.create_check_constraint(
        "ck_devices_vehicle", "devices", "kind <> 'DALADALA' OR vehicle_id IS NOT NULL"
    )

    op.create_table(
        "transit_passes",
        sa.Column("id", sa.UUID(), nullable=False),
        sa.Column("student_id", sa.UUID(), nullable=False),
        sa.Column("route_id", sa.UUID(), nullable=False),
        sa.Column("operator_id", sa.UUID(), nullable=False),
        sa.Column("valid_from", sa.Date(), nullable=False),
        sa.Column("valid_to", sa.Date(), nullable=False),
        sa.Column("price", sa.BigInteger(), nullable=False),
        sa.Column("journal_entry_id", sa.UUID(), nullable=False),
        _created_at(),
        sa.CheckConstraint("valid_to = valid_from + 6", name="ck_transit_passes_validity"),
        sa.CheckConstraint("price > 0", name="ck_transit_passes_price"),
        sa.ForeignKeyConstraint(["student_id"], ["students.id"]),
        sa.ForeignKeyConstraint(["route_id"], ["routes.id"]),
        sa.ForeignKeyConstraint(["operator_id"], ["operators.id"]),
        sa.ForeignKeyConstraint(["journal_entry_id"], ["journal_entries.id"]),
        sa.PrimaryKeyConstraint("id"),
        sa.UniqueConstraint("journal_entry_id"),
    )
    op.create_index(
        "ix_transit_passes_student_route",
        "transit_passes",
        ["student_id", "route_id", "valid_from"],
    )

    op.create_table(
        "rides",
        sa.Column("id", sa.UUID(), nullable=False),
        sa.Column("device_id", sa.UUID(), nullable=False),
        sa.Column("vehicle_id", sa.UUID(), nullable=False),
        sa.Column("route_id", sa.UUID(), nullable=False),
        sa.Column("operator_id", sa.UUID(), nullable=False),
        sa.Column("conductor_id", sa.UUID(), nullable=True),
        sa.Column("student_id", sa.UUID(), nullable=False),
        sa.Column("card_id", sa.UUID(), nullable=False),
        sa.Column("client_ride_id", sa.UUID(), nullable=False),
        sa.Column("request_hash", sa.String(length=64), nullable=False),
        sa.Column("route_code", sa.String(length=20), nullable=False),
        sa.Column("boarding_stage", sa.String(length=100), nullable=False),
        sa.Column("alighting_stage", sa.String(length=100), nullable=True),
        sa.Column("stages", sa.Integer(), nullable=False),
        sa.Column("fare", sa.BigInteger(), nullable=False),
        sa.Column("pass_id", sa.UUID(), nullable=True),
        sa.Column("status", sa.String(length=10), server_default="POSTED", nullable=False),
        sa.Column("journal_entry_id", sa.UUID(), nullable=True),
        sa.Column("void_key", sa.String(length=100), nullable=True),
        sa.Column("void_entry_id", sa.UUID(), nullable=True),
        sa.Column("void_reason", sa.String(length=300), nullable=True),
        _created_at(),
        sa.Column("voided_at", sa.DateTime(timezone=True), nullable=True),
        sa.CheckConstraint("stages >= 1", name="ck_rides_stages"),
        sa.CheckConstraint("fare >= 0", name="ck_rides_fare"),
        sa.CheckConstraint("(pass_id IS NOT NULL) = (fare = 0)", name="ck_rides_pass"),
        sa.CheckConstraint("status IN ('POSTED','VOIDED')", name="ck_rides_status"),
        sa.CheckConstraint("(fare > 0) = (journal_entry_id IS NOT NULL)", name="ck_rides_entry"),
        sa.CheckConstraint(
            "(status = 'VOIDED') = (void_key IS NOT NULL)", name="ck_rides_void_key"
        ),
        sa.CheckConstraint(
            "void_entry_id IS NULL OR status = 'VOIDED'", name="ck_rides_void_entry"
        ),
        sa.ForeignKeyConstraint(["device_id"], ["devices.id"]),
        sa.ForeignKeyConstraint(["vehicle_id"], ["vehicles.id"]),
        sa.ForeignKeyConstraint(["route_id"], ["routes.id"]),
        sa.ForeignKeyConstraint(["operator_id"], ["operators.id"]),
        sa.ForeignKeyConstraint(["conductor_id"], ["conductors.id"]),
        sa.ForeignKeyConstraint(["student_id"], ["students.id"]),
        sa.ForeignKeyConstraint(["card_id"], ["cards.id"]),
        sa.ForeignKeyConstraint(["pass_id"], ["transit_passes.id"]),
        sa.ForeignKeyConstraint(["journal_entry_id"], ["journal_entries.id"]),
        sa.ForeignKeyConstraint(["void_entry_id"], ["journal_entries.id"]),
        sa.PrimaryKeyConstraint("id"),
        sa.UniqueConstraint("device_id", "client_ride_id", name="uq_rides_device_client"),
        sa.UniqueConstraint("journal_entry_id"),
        sa.UniqueConstraint("void_entry_id"),
    )
    op.create_index("ix_rides_student_created", "rides", ["student_id", "created_at"])
    op.create_index(
        "ix_rides_card_vehicle_created", "rides", ["card_id", "vehicle_id", "created_at"]
    )
    op.create_index("ix_rides_operator_created", "rides", ["operator_id", "created_at"])


def downgrade() -> None:
    # The ledger is append-only: refuse rather than delete fare or pass entries.
    bind = op.get_bind()
    entries = bind.execute(
        sa.text(
            "SELECT count(*) FROM journal_entries "
            "WHERE entry_type IN ('FARE_PAYMENT','PASS_PURCHASE')"
        )
    ).scalar()
    devices = bind.execute(sa.text("SELECT count(*) FROM devices WHERE kind = 'DALADALA'")).scalar()
    if entries or devices:
        raise RuntimeError(
            f"Cannot downgrade 0004: {entries} fare/pass journal entries and {devices} daladala "
            "devices exist. The ledger is append-only; restore from a backup instead."
        )

    op.drop_index("ix_rides_operator_created", table_name="rides")
    op.drop_index("ix_rides_card_vehicle_created", table_name="rides")
    op.drop_index("ix_rides_student_created", table_name="rides")
    op.drop_table("rides")
    op.drop_index("ix_transit_passes_student_route", table_name="transit_passes")
    op.drop_table("transit_passes")
    op.drop_constraint("ck_devices_vehicle", "devices", type_="check")
    op.drop_constraint("ck_devices_kind", "devices", type_="check")
    op.create_check_constraint("ck_devices_kind", "devices", "kind IN ('CANTEEN')")
    op.drop_constraint("devices_vehicle_id_fkey", "devices", type_="foreignkey")
    op.drop_column("devices", "vehicle_id")
    op.drop_index("uq_vehicles_conductor", table_name="vehicles")
    op.drop_table("vehicles")
    op.drop_table("fare_bands")
    op.drop_index("ix_route_stages_route_id", table_name="route_stages")
    op.drop_table("route_stages")
    op.drop_table("routes")
    op.drop_table("conductors")
    op.drop_table("operators")
    op.drop_constraint("ck_students_transit_daily_spend_cap", "students", type_="check")
    op.drop_column("students", "transit_daily_spend_cap")
    op.drop_constraint("ck_students_transit_daily_ride_cap", "students", type_="check")
    op.drop_column("students", "transit_daily_ride_cap")
    op.drop_constraint("ck_journal_entries_type", "journal_entries", type_="check")
    op.create_check_constraint("ck_journal_entries_type", "journal_entries", OLD_TYPES)
