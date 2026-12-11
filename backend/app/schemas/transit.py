"""Shapes for the daladala API (contracts/api.md). Daladala only (Principle I)."""

import re
import uuid
from datetime import date
from typing import Annotated, Literal

from pydantic import (
    AfterValidator,
    BaseModel,
    BeforeValidator,
    ConfigDict,
    Field,
    StringConstraints,
    model_validator,
)

from app.ledger.errors import DomainError
from app.models.transit import MAX_STAGES
from app.schemas.canteen import DeviceIn, DeviceOut, VoidIn  # noqa: F401  (re-exported)
from app.schemas.common import Amount, DarTime, NfcUid, PhoneNumber
from app.services.fares import validate_bands

Name200 = Annotated[str, StringConstraints(strip_whitespace=True, min_length=1, max_length=200)]
Name100 = Annotated[str, StringConstraints(strip_whitespace=True, min_length=1, max_length=100)]
Seq = Annotated[int, Field(strict=True, ge=1, le=MAX_STAGES)]


def normalise_plate(raw: str) -> str:
    plate = re.sub(r"\s+", "", str(raw)).upper()
    if not re.fullmatch(r"[A-Z0-9]{4,10}", plate):
        raise ValueError("Plate must be 4-10 letters and digits, e.g. T123ABC")
    return plate


def normalise_code(raw: str) -> str:
    code = str(raw).strip().upper()
    if not re.fullmatch(r"[A-Z0-9-]{1,20}", code):
        raise ValueError("Route code must be 1-20 letters, digits or dashes")
    return code


def _unique_stages(names: list[str]) -> list[str]:
    if len({n.casefold() for n in names}) != len(names):
        raise ValueError("Stage names must be unique on a route")
    return names


Plate = Annotated[str, BeforeValidator(normalise_plate)]
RouteCode = Annotated[str, BeforeValidator(normalise_code)]
StageList = Annotated[
    list[Name100], Field(min_length=2, max_length=MAX_STAGES), AfterValidator(_unique_stages)
]


# ---------------------------------------------------------------- fares


class BandIn(BaseModel):
    stages: Annotated[int, Field(strict=True, ge=1, le=MAX_STAGES)]
    adult_fare: Amount
    student_fare: Amount


class FareIn(BaseModel):
    kind: Literal["FLAT", "STAGE"]
    bands: list[BandIn] = Field(min_length=1, max_length=MAX_STAGES)

    @model_validator(mode="after")
    def _bands(self):
        try:
            validate_bands(
                self.kind, [(b.stages, b.adult_fare, b.student_fare) for b in self.bands]
            )
        except DomainError as exc:
            raise ValueError(exc.detail) from None
        return self

    def as_tuples(self) -> list[tuple[int, int, int]]:
        return sorted((b.stages, b.adult_fare, b.student_fare) for b in self.bands)


class BandOut(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    stages: int
    adult_fare: int
    student_fare: int


# ---------------------------------------------------------------- admin


class OperatorIn(BaseModel):
    name: Name200
    kind: Literal["SACCO", "OWNER"]


class OperatorOut(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: uuid.UUID
    name: str
    kind: str
    created_at: DarTime


class ConductorIn(BaseModel):
    name: Name200
    phone: PhoneNumber


class ConductorOut(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: uuid.UUID
    operator_id: uuid.UUID
    name: str
    phone: str


class VehicleIn(BaseModel):
    plate: Plate


class VehiclePatch(BaseModel):
    route_id: uuid.UUID | None = None
    conductor_id: uuid.UUID | None = None
    active: bool | None = None


class VehicleOut(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: uuid.UUID
    operator_id: uuid.UUID
    plate: str
    route_id: uuid.UUID | None
    conductor_id: uuid.UUID | None
    active: bool


class StageOut(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    seq: int
    name: str


class RouteIn(BaseModel):
    latra_code: RouteCode
    origin: Name100
    destination: Name100
    stages: StageList
    fare: FareIn | None = None
    pass_price: Amount | None = None


class RoutePatch(BaseModel):
    active: bool


class StagesIn(BaseModel):
    stages: StageList


class PassPriceIn(BaseModel):
    pass_price: Amount | None


class RouteSummary(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: uuid.UUID
    operator_id: uuid.UUID
    latra_code: str
    origin: str
    destination: str
    active: bool
    fare_kind: str | None
    pass_price: int | None


class RouteOut(RouteSummary):
    stages: list[StageOut]
    bands: list[BandOut]


class OperatorDetail(OperatorOut):
    vehicles: list[VehicleOut]
    conductors: list[ConductorOut]
    routes: list[RouteSummary]
    devices: list[DeviceOut]


class DeviceRegistered(BaseModel):
    device: DeviceOut
    secret: str


# ---------------------------------------------------------------- terminal


class TerminalBand(BaseModel):
    """Adult fares are not sent to a terminal: students always pay the student fare."""

    stages: int
    student_fare: int


class TerminalRoute(BaseModel):
    id: uuid.UUID
    latra_code: str
    origin: str
    destination: str
    fare_kind: str
    stages: list[StageOut]
    bands: list[TerminalBand]


class Named(BaseModel):
    id: uuid.UUID
    name: str


class TerminalDevice(BaseModel):
    id: uuid.UUID
    label: str


class TerminalVehicle(BaseModel):
    id: uuid.UUID
    plate: str


class TerminalConductor(BaseModel):
    name: str


class TerminalRouteOut(BaseModel):
    device: TerminalDevice
    vehicle: TerminalVehicle
    operator: Named
    conductor: TerminalConductor | None
    route: TerminalRoute | None
    server_time: DarTime


class RideIn(BaseModel):
    card_uid: NfcUid
    boarding_seq: Seq
    alighting_seq: Seq | None = None


LookupIn = RideIn


class LookupOut(BaseModel):
    first_name: str
    transit_balance: int
    stages: int
    fare: int
    pass_valid_to: date | None
    rides_today: int
    rides_remaining_today: int | None
    spend_remaining_today: int | None
    recent_tap: bool


class RideOut(BaseModel):
    id: uuid.UUID
    client_ride_id: uuid.UUID
    replayed: bool = False
    status: str
    route_code: str
    boarding_stage: str
    alighting_stage: str | None
    stages: int
    fare: int
    paid_with: Literal["FARE", "PASS"]
    pass_valid_to: date | None
    first_name: str
    transit_balance_after: int
    journal_entry_id: uuid.UUID | None
    created_at: DarTime


class RideAdminOut(BaseModel):
    id: uuid.UUID
    client_ride_id: uuid.UUID
    status: str
    route_code: str
    boarding_stage: str
    alighting_stage: str | None
    stages: int
    fare: int
    paid_with: Literal["FARE", "PASS"]
    student_id: uuid.UUID
    student_name: str
    vehicle_id: uuid.UUID
    vehicle_plate: str
    operator_id: uuid.UUID
    operator_name: str
    device_id: uuid.UUID
    journal_entry_id: uuid.UUID | None
    void_entry_id: uuid.UUID | None
    void_reason: str | None
    created_at: DarTime
    voided_at: DarTime | None
    offline: bool = False
    device_seq: int | None = None
    synced_at: DarTime | None = None
    device_tapped_at: DarTime | None = None


class RidePage(BaseModel):
    items: list[RideAdminOut]
    total: int


class DevSeedOut(BaseModel):
    operator: OperatorOut
    vehicle: VehicleOut
    route: RouteOut
    device: DeviceOut
    secret: str


# ---------------------------------------------------------------- guardian


class CapsIn(BaseModel):
    daily_ride_cap: Annotated[int, Field(strict=True, ge=1, le=50)] | None
    daily_spend_cap: Amount | None


class CapsOut(BaseModel):
    daily_ride_cap: int | None
    daily_spend_cap: int | None


class PassIn(BaseModel):
    route_id: uuid.UUID


class PassOut(BaseModel):
    id: uuid.UUID
    route_id: uuid.UUID
    route_code: str
    operator_name: str
    valid_from: date
    valid_to: date
    price: int
    active: bool
    journal_entry_id: uuid.UUID


class PassBought(PassOut):
    transit_balance_after: int
    replayed: bool = False


class TodayOut(BaseModel):
    rides: int
    spent: int


class RecentRide(BaseModel):
    created_at: DarTime
    route_code: str
    boarding_stage: str
    alighting_stage: str | None
    fare: int
    paid_with: Literal["FARE", "PASS"]
    status: str


class PassRoute(BaseModel):
    id: uuid.UUID
    latra_code: str
    origin: str
    destination: str
    operator_name: str
    pass_price: int


class TransitOverview(BaseModel):
    transit_balance: int
    caps: CapsOut
    today: TodayOut
    passes: list[PassOut]
    recent_rides: list[RecentRide]
    pass_routes: list[PassRoute]
