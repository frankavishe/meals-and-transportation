"""Canteen point of sale (Phase 3): canteens, meal sessions, menu, devices and sales."""

import uuid
from datetime import datetime, time

from sqlalchemy import (
    BigInteger,
    Boolean,
    CheckConstraint,
    DateTime,
    ForeignKey,
    Index,
    Integer,
    String,
    Text,
    Time,
    UniqueConstraint,
    func,
    text,
)
from sqlalchemy.dialects.postgresql import ARRAY, UUID
from sqlalchemy.orm import Mapped, mapped_column, relationship

from app.db import Base
from app.models.common import created_at, uuid_pk

# Fixed allergen list (research R6). Kept small on purpose: the least health data about minors.
ALLERGENS = ("PEANUT", "TREE_NUT", "MILK", "EGG", "FISH", "SHELLFISH", "WHEAT", "SOY", "SESAME")

# For CHECK constraints: 'PEANUT','TREE_NUT',...
ALLERGENS_SQL = ",".join(f"'{a}'" for a in ALLERGENS)

POSTED = "POSTED"
VOIDED = "VOIDED"
DEVICE_ACTIVE = "ACTIVE"
DEVICE_REVOKED = "REVOKED"
CANTEEN_DEVICE = "CANTEEN"
DALADALA_DEVICE = "DALADALA"


class Canteen(Base):
    __tablename__ = "canteens"
    __table_args__ = (
        UniqueConstraint("school_id", "name", name="uq_canteens_school_name"),
        CheckConstraint("char_length(name) BETWEEN 1 AND 200", name="ck_canteens_name"),
    )

    id: Mapped[uuid.UUID] = uuid_pk()
    school_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("schools.id"), nullable=False)
    name: Mapped[str] = mapped_column(String(200), nullable=False)
    created_at: Mapped[datetime] = created_at()


class MealSession(Base):
    __tablename__ = "meal_sessions"
    __table_args__ = (
        UniqueConstraint("canteen_id", "code", name="uq_meal_sessions_canteen_code"),
        CheckConstraint("code ~ '^[A-Z_]{2,20}$'", name="ck_meal_sessions_code"),
        CheckConstraint("start_time < end_time", name="ck_meal_sessions_times"),
    )

    id: Mapped[uuid.UUID] = uuid_pk()
    canteen_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("canteens.id"), nullable=False)
    code: Mapped[str] = mapped_column(String(20), nullable=False)
    start_time: Mapped[time] = mapped_column(Time, nullable=False)
    end_time: Mapped[time] = mapped_column(Time, nullable=False)


class MenuItem(Base):
    __tablename__ = "menu_items"
    __table_args__ = (
        CheckConstraint("char_length(name) BETWEEN 1 AND 100", name="ck_menu_items_name"),
        CheckConstraint("price > 0", name="ck_menu_items_price"),
        CheckConstraint(
            f"allergens <@ ARRAY[{ALLERGENS_SQL}]::text[]", name="ck_menu_items_allergens"
        ),
        Index("ix_menu_items_canteen", "canteen_id"),
    )

    id: Mapped[uuid.UUID] = uuid_pk()
    canteen_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("canteens.id"), nullable=False)
    name: Mapped[str] = mapped_column(String(100), nullable=False)
    price: Mapped[int] = mapped_column(BigInteger, nullable=False)
    is_meal: Mapped[bool] = mapped_column(
        Boolean, nullable=False, default=False, server_default=text("false")
    )
    allergens: Mapped[list[str]] = mapped_column(
        ARRAY(Text), nullable=False, default=list, server_default=text("'{}'")
    )
    active: Mapped[bool] = mapped_column(
        Boolean, nullable=False, default=True, server_default=text("true")
    )
    created_at: Mapped[datetime] = created_at()
    updated_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), server_default=func.now(), onupdate=func.now(), nullable=False
    )


class StudentAllergen(Base):
    __tablename__ = "student_allergens"
    __table_args__ = (
        CheckConstraint(f"allergen IN ({ALLERGENS_SQL})", name="ck_student_allergens_allergen"),
    )

    student_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("students.id"), primary_key=True)
    allergen: Mapped[str] = mapped_column(String(20), primary_key=True)


class Device(Base):
    """A registered terminal (canteen or daladala). It has no secret column: the secret is
    derived (003 research R2)."""

    __tablename__ = "devices"
    __table_args__ = (
        CheckConstraint("kind IN ('CANTEEN','DALADALA')", name="ck_devices_kind"),
        CheckConstraint(
            "kind <> 'CANTEEN' OR canteen_id IS NOT NULL", name="ck_devices_canteen"
        ),
        CheckConstraint(
            "kind <> 'DALADALA' OR vehicle_id IS NOT NULL", name="ck_devices_vehicle"
        ),
        CheckConstraint("char_length(label) BETWEEN 1 AND 100", name="ck_devices_label"),
        CheckConstraint("status IN ('ACTIVE','REVOKED')", name="ck_devices_status"),
        CheckConstraint("reported_queue_length >= 0", name="ck_devices_reported_queue"),
    )

    id: Mapped[uuid.UUID] = uuid_pk()
    kind: Mapped[str] = mapped_column(String(20), nullable=False, default=CANTEEN_DEVICE)
    canteen_id: Mapped[uuid.UUID | None] = mapped_column(ForeignKey("canteens.id"))
    # Daladala conductor terminals are bound to a vehicle (Phase 4).
    vehicle_id: Mapped[uuid.UUID | None] = mapped_column(ForeignKey("vehicles.id"))
    label: Mapped[str] = mapped_column(String(100), nullable=False)
    status: Mapped[str] = mapped_column(
        String(10), nullable=False, default=DEVICE_ACTIVE, server_default=DEVICE_ACTIVE
    )
    created_at: Mapped[datetime] = created_at()
    last_seen_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    revoked_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    # Offline sync state (Phase 5).
    last_refresh_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    last_sync_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    reported_queue_length: Mapped[int] = mapped_column(
        Integer, nullable=False, default=0, server_default=text("0")
    )


class DeviceNonce(Base):
    __tablename__ = "device_nonces"
    __table_args__ = (
        CheckConstraint("char_length(nonce) BETWEEN 16 AND 64", name="ck_device_nonces_nonce"),
    )

    device_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("devices.id"), primary_key=True)
    nonce: Mapped[str] = mapped_column(String(64), primary_key=True)
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), server_default=func.now(), nullable=False, index=True
    )


class Sale(Base):
    """Operational record of a canteen sale. Money moves only through its ledger entries."""

    __tablename__ = "sales"
    __table_args__ = (
        UniqueConstraint("device_id", "client_sale_id", name="uq_sales_device_client"),
        CheckConstraint("total > 0", name="ck_sales_total"),
        CheckConstraint("status IN ('POSTED','VOIDED')", name="ck_sales_status"),
        CheckConstraint(
            "(status = 'VOIDED') = (void_entry_id IS NOT NULL)", name="ck_sales_void_entry"
        ),
        Index("ix_sales_student_created", "student_id", "created_at"),
        Index("ix_sales_canteen_created", "canteen_id", "created_at"),
        CheckConstraint(
            "offline = (device_seq IS NOT NULL) AND offline = (synced_at IS NOT NULL)",
            name="ck_sales_offline",
        ),
        CheckConstraint("device_seq IS NULL OR device_seq >= 1", name="ck_sales_device_seq"),
        Index(
            "ix_sales_device_seq",
            "device_id",
            "device_seq",
            postgresql_where=text("device_seq IS NOT NULL"),
        ),
    )

    id: Mapped[uuid.UUID] = uuid_pk()
    device_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("devices.id"), nullable=False)
    canteen_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("canteens.id"), nullable=False)
    student_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("students.id"), nullable=False)
    card_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("cards.id"), nullable=False)
    client_sale_id: Mapped[uuid.UUID] = mapped_column(UUID(as_uuid=True), nullable=False)
    request_hash: Mapped[str] = mapped_column(String(64), nullable=False)
    total: Mapped[int] = mapped_column(BigInteger, nullable=False)
    session_code: Mapped[str | None] = mapped_column(String(20))
    status: Mapped[str] = mapped_column(
        String(10), nullable=False, default=POSTED, server_default=POSTED
    )
    journal_entry_id: Mapped[uuid.UUID] = mapped_column(
        ForeignKey("journal_entries.id"), nullable=False, unique=True
    )
    void_entry_id: Mapped[uuid.UUID | None] = mapped_column(
        ForeignKey("journal_entries.id"), unique=True
    )
    void_reason: Mapped[str | None] = mapped_column(String(300))
    created_at: Mapped[datetime] = created_at()
    voided_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    # Offline taps (Phase 5): created_at is the tap time; device_tapped_at keeps the device's
    # own time when it was replaced because the clock looked wrong.
    offline: Mapped[bool] = mapped_column(
        Boolean, nullable=False, default=False, server_default=text("false")
    )
    device_seq: Mapped[int | None] = mapped_column(Integer)
    synced_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    device_tapped_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))

    items: Mapped[list["SaleItem"]] = relationship(order_by="SaleItem.id", lazy="selectin")


class SaleItem(Base):
    __tablename__ = "sale_items"
    __table_args__ = (
        CheckConstraint("unit_price > 0", name="ck_sale_items_unit_price"),
        CheckConstraint("qty BETWEEN 1 AND 20", name="ck_sale_items_qty"),
    )

    id: Mapped[int] = mapped_column(BigInteger, primary_key=True, autoincrement=True)
    sale_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("sales.id"), nullable=False, index=True)
    menu_item_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("menu_items.id"), nullable=False)
    name: Mapped[str] = mapped_column(String(100), nullable=False)
    unit_price: Mapped[int] = mapped_column(BigInteger, nullable=False)
    is_meal: Mapped[bool] = mapped_column(Boolean, nullable=False)
    qty: Mapped[int] = mapped_column(Integer, nullable=False)
