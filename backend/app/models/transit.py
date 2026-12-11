"""Daladala fares (Phase 4): operators, conductors, routes, stages, fares, vehicles, passes
and rides. Daladala only (constitution Principle I)."""

import uuid
from datetime import date, datetime

from sqlalchemy import (
    BigInteger,
    Boolean,
    CheckConstraint,
    Date,
    DateTime,
    ForeignKey,
    Index,
    Integer,
    String,
    UniqueConstraint,
    func,
    text,
)
from sqlalchemy.dialects.postgresql import UUID
from sqlalchemy.orm import Mapped, mapped_column, relationship

from app.db import Base
from app.models.canteen import POSTED
from app.models.common import created_at, uuid_pk

SACCO = "SACCO"
OWNER = "OWNER"
OPERATOR_KINDS = (SACCO, OWNER)
FLAT = "FLAT"
STAGE = "STAGE"
FARE_KINDS = (FLAT, STAGE)
MAX_STAGES = 40
PASS_DAYS = 7


class Operator(Base):
    __tablename__ = "operators"
    __table_args__ = (
        CheckConstraint("char_length(name) BETWEEN 1 AND 200", name="ck_operators_name"),
        CheckConstraint("kind IN ('SACCO','OWNER')", name="ck_operators_kind"),
    )

    id: Mapped[uuid.UUID] = uuid_pk()
    name: Mapped[str] = mapped_column(String(200), nullable=False, unique=True)
    kind: Mapped[str] = mapped_column(String(10), nullable=False)
    created_at: Mapped[datetime] = created_at()


class Conductor(Base):
    __tablename__ = "conductors"
    __table_args__ = (
        CheckConstraint("char_length(name) BETWEEN 1 AND 200", name="ck_conductors_name"),
        UniqueConstraint("operator_id", "phone", name="uq_conductors_operator_phone"),
    )

    id: Mapped[uuid.UUID] = uuid_pk()
    operator_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("operators.id"), nullable=False)
    name: Mapped[str] = mapped_column(String(200), nullable=False)
    phone: Mapped[str] = mapped_column(String(20), nullable=False)
    created_at: Mapped[datetime] = created_at()


class Route(Base):
    __tablename__ = "routes"
    __table_args__ = (
        UniqueConstraint("operator_id", "latra_code", name="uq_routes_operator_code"),
        CheckConstraint("latra_code ~ '^[A-Z0-9-]{1,20}$'", name="ck_routes_code"),
        CheckConstraint("char_length(origin) BETWEEN 1 AND 100", name="ck_routes_origin"),
        CheckConstraint(
            "char_length(destination) BETWEEN 1 AND 100", name="ck_routes_destination"
        ),
        CheckConstraint(
            "fare_kind IS NULL OR fare_kind IN ('FLAT','STAGE')", name="ck_routes_fare_kind"
        ),
        CheckConstraint("pass_price IS NULL OR pass_price > 0", name="ck_routes_pass_price"),
    )

    id: Mapped[uuid.UUID] = uuid_pk()
    operator_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("operators.id"), nullable=False)
    latra_code: Mapped[str] = mapped_column(String(20), nullable=False)
    origin: Mapped[str] = mapped_column(String(100), nullable=False)
    destination: Mapped[str] = mapped_column(String(100), nullable=False)
    fare_kind: Mapped[str | None] = mapped_column(String(10))
    pass_price: Mapped[int | None] = mapped_column(BigInteger)
    active: Mapped[bool] = mapped_column(
        Boolean, nullable=False, default=True, server_default=text("true")
    )
    created_at: Mapped[datetime] = created_at()
    updated_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), server_default=func.now(), onupdate=func.now(), nullable=False
    )

    stages: Mapped[list["RouteStage"]] = relationship(
        order_by="RouteStage.seq", lazy="selectin", cascade="all, delete-orphan"
    )
    bands: Mapped[list["FareBand"]] = relationship(
        order_by="FareBand.stages", lazy="selectin", cascade="all, delete-orphan"
    )


class RouteStage(Base):
    __tablename__ = "route_stages"
    __table_args__ = (
        UniqueConstraint("route_id", "seq", name="uq_route_stages_seq"),
        UniqueConstraint("route_id", "name", name="uq_route_stages_name"),
        CheckConstraint("seq >= 1", name="ck_route_stages_seq"),
        CheckConstraint("char_length(name) BETWEEN 1 AND 100", name="ck_route_stages_name"),
    )

    id: Mapped[uuid.UUID] = uuid_pk()
    route_id: Mapped[uuid.UUID] = mapped_column(
        ForeignKey("routes.id"), nullable=False, index=True
    )
    seq: Mapped[int] = mapped_column(Integer, nullable=False)
    name: Mapped[str] = mapped_column(String(100), nullable=False)


class FareBand(Base):
    __tablename__ = "fare_bands"
    __table_args__ = (
        CheckConstraint("stages >= 1", name="ck_fare_bands_stages"),
        CheckConstraint("adult_fare > 0", name="ck_fare_bands_adult"),
        CheckConstraint("student_fare > 0", name="ck_fare_bands_student"),
        CheckConstraint("student_fare <= adult_fare", name="ck_fare_bands_concession"),
    )

    route_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("routes.id"), primary_key=True)
    stages: Mapped[int] = mapped_column(Integer, primary_key=True)
    adult_fare: Mapped[int] = mapped_column(BigInteger, nullable=False)
    student_fare: Mapped[int] = mapped_column(BigInteger, nullable=False)


class Vehicle(Base):
    __tablename__ = "vehicles"
    __table_args__ = (
        CheckConstraint("plate ~ '^[A-Z0-9]{4,10}$'", name="ck_vehicles_plate"),
        Index(
            "uq_vehicles_conductor",
            "conductor_id",
            unique=True,
            postgresql_where=text("conductor_id IS NOT NULL"),
        ),
    )

    id: Mapped[uuid.UUID] = uuid_pk()
    operator_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("operators.id"), nullable=False)
    plate: Mapped[str] = mapped_column(String(10), nullable=False, unique=True)
    route_id: Mapped[uuid.UUID | None] = mapped_column(ForeignKey("routes.id"))
    conductor_id: Mapped[uuid.UUID | None] = mapped_column(ForeignKey("conductors.id"))
    active: Mapped[bool] = mapped_column(
        Boolean, nullable=False, default=True, server_default=text("true")
    )
    created_at: Mapped[datetime] = created_at()


class TransitPass(Base):
    """A 7-day pass for one route, bought from the Transit pocket (research R6)."""

    __tablename__ = "transit_passes"
    __table_args__ = (
        CheckConstraint("valid_to = valid_from + 6", name="ck_transit_passes_validity"),
        CheckConstraint("price > 0", name="ck_transit_passes_price"),
        Index("ix_transit_passes_student_route", "student_id", "route_id", "valid_from"),
    )

    id: Mapped[uuid.UUID] = uuid_pk()
    student_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("students.id"), nullable=False)
    route_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("routes.id"), nullable=False)
    operator_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("operators.id"), nullable=False)
    valid_from: Mapped[date] = mapped_column(Date, nullable=False)
    valid_to: Mapped[date] = mapped_column(Date, nullable=False)
    price: Mapped[int] = mapped_column(BigInteger, nullable=False)
    journal_entry_id: Mapped[uuid.UUID] = mapped_column(
        ForeignKey("journal_entries.id"), nullable=False, unique=True
    )
    created_at: Mapped[datetime] = created_at()


class Ride(Base):
    """One fare tap. Money moves only through its ledger entry; a pass ride has none."""

    __tablename__ = "rides"
    __table_args__ = (
        UniqueConstraint("device_id", "client_ride_id", name="uq_rides_device_client"),
        CheckConstraint("stages >= 1", name="ck_rides_stages"),
        CheckConstraint("fare >= 0", name="ck_rides_fare"),
        CheckConstraint("(pass_id IS NOT NULL) = (fare = 0)", name="ck_rides_pass"),
        CheckConstraint("status IN ('POSTED','VOIDED')", name="ck_rides_status"),
        CheckConstraint("(fare > 0) = (journal_entry_id IS NOT NULL)", name="ck_rides_entry"),
        CheckConstraint("(status = 'VOIDED') = (void_key IS NOT NULL)", name="ck_rides_void_key"),
        CheckConstraint(
            "void_entry_id IS NULL OR status = 'VOIDED'", name="ck_rides_void_entry"
        ),
        Index("ix_rides_student_created", "student_id", "created_at"),
        Index("ix_rides_card_vehicle_created", "card_id", "vehicle_id", "created_at"),
        Index("ix_rides_operator_created", "operator_id", "created_at"),
        CheckConstraint(
            "offline = (device_seq IS NOT NULL) AND offline = (synced_at IS NOT NULL)",
            name="ck_rides_offline",
        ),
        CheckConstraint("device_seq IS NULL OR device_seq >= 1", name="ck_rides_device_seq"),
        Index(
            "ix_rides_device_seq",
            "device_id",
            "device_seq",
            postgresql_where=text("device_seq IS NOT NULL"),
        ),
    )

    id: Mapped[uuid.UUID] = uuid_pk()
    device_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("devices.id"), nullable=False)
    vehicle_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("vehicles.id"), nullable=False)
    route_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("routes.id"), nullable=False)
    operator_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("operators.id"), nullable=False)
    conductor_id: Mapped[uuid.UUID | None] = mapped_column(ForeignKey("conductors.id"))
    student_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("students.id"), nullable=False)
    card_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("cards.id"), nullable=False)
    client_ride_id: Mapped[uuid.UUID] = mapped_column(UUID(as_uuid=True), nullable=False)
    request_hash: Mapped[str] = mapped_column(String(64), nullable=False)
    route_code: Mapped[str] = mapped_column(String(20), nullable=False)
    boarding_stage: Mapped[str] = mapped_column(String(100), nullable=False)
    alighting_stage: Mapped[str | None] = mapped_column(String(100))
    stages: Mapped[int] = mapped_column(Integer, nullable=False)
    fare: Mapped[int] = mapped_column(BigInteger, nullable=False)
    pass_id: Mapped[uuid.UUID | None] = mapped_column(ForeignKey("transit_passes.id"))
    status: Mapped[str] = mapped_column(
        String(10), nullable=False, default=POSTED, server_default=POSTED
    )
    journal_entry_id: Mapped[uuid.UUID | None] = mapped_column(
        ForeignKey("journal_entries.id"), unique=True
    )
    void_key: Mapped[str | None] = mapped_column(String(100))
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
