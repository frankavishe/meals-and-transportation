import uuid
from datetime import time
from typing import Annotated, Literal

from pydantic import (
    AfterValidator,
    BaseModel,
    ConfigDict,
    Field,
    PlainSerializer,
    StringConstraints,
    model_validator,
)

from app.models.canteen import ALLERGENS
from app.schemas.common import Amount, DarTime, NfcUid

Allergen = Literal[ALLERGENS]


def _no_duplicates(values: list) -> list:
    if len(set(values)) != len(values):
        raise ValueError("Duplicate values are not allowed")
    return values


AllergenList = Annotated[list[Allergen], AfterValidator(_no_duplicates)]

# Session times are written and shown as "HH:MM" (seconds are accepted on input).
HhMm = Annotated[time, PlainSerializer(lambda t: t.strftime("%H:%M"), return_type=str)]
SessionCode = Annotated[str, StringConstraints(pattern=r"^[A-Z_]{2,20}$")]
CanteenName = Annotated[str, StringConstraints(strip_whitespace=True, min_length=1, max_length=200)]
ItemName = Annotated[str, StringConstraints(strip_whitespace=True, min_length=1, max_length=100)]
Label = Annotated[str, StringConstraints(strip_whitespace=True, min_length=1, max_length=100)]
Qty = Annotated[int, Field(strict=True, ge=1, le=20)]


# ---------------------------------------------------------------- admin


class CanteenIn(BaseModel):
    school_id: uuid.UUID
    name: CanteenName


class CanteenOut(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: uuid.UUID
    school_id: uuid.UUID
    name: str
    created_at: DarTime


class SessionIn(BaseModel):
    code: SessionCode
    start_time: time
    end_time: time

    @model_validator(mode="after")
    def _order(self):
        if self.start_time >= self.end_time:
            raise ValueError("start_time must be before end_time")
        return self


class SessionPatch(BaseModel):
    start_time: time | None = None
    end_time: time | None = None


class SessionOut(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: uuid.UUID
    canteen_id: uuid.UUID
    code: str
    start_time: HhMm
    end_time: HhMm


class ItemIn(BaseModel):
    name: ItemName
    price: Amount
    is_meal: bool = False
    allergens: AllergenList = []


class ItemPatch(BaseModel):
    name: ItemName | None = None
    price: Amount | None = None
    is_meal: bool | None = None
    allergens: AllergenList | None = None
    active: bool | None = None


class ItemOut(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: uuid.UUID
    canteen_id: uuid.UUID
    name: str
    price: int
    is_meal: bool
    allergens: list[str]
    active: bool
    created_at: DarTime
    updated_at: DarTime


class DeviceIn(BaseModel):
    label: Label


class DeviceOut(BaseModel):
    """Never carries a secret."""

    model_config = ConfigDict(from_attributes=True)

    id: uuid.UUID
    kind: str
    canteen_id: uuid.UUID | None
    vehicle_id: uuid.UUID | None = None
    label: str
    status: str
    created_at: DarTime
    last_seen_at: DarTime | None
    revoked_at: DarTime | None


class DeviceRegistered(BaseModel):
    device: DeviceOut
    secret: str


class CanteenDetail(CanteenOut):
    sessions: list[SessionOut]
    items: list[ItemOut]
    devices: list[DeviceOut]


class SchoolLimitIn(BaseModel):
    daily_meal_limit: Amount | None


class DevSeedIn(BaseModel):
    school_id: uuid.UUID


class DevSeedOut(BaseModel):
    canteen: CanteenOut
    device: DeviceOut
    secret: str


# ---------------------------------------------------------------- terminal


class MenuCanteen(BaseModel):
    id: uuid.UUID
    name: str


class MenuDevice(BaseModel):
    id: uuid.UUID
    label: str


class SessionBrief(BaseModel):
    code: str
    start_time: HhMm
    end_time: HhMm


class MenuItemOut(BaseModel):
    """Allergen tags are deliberately absent: they are never sent to a terminal."""

    id: uuid.UUID
    name: str
    price: int
    is_meal: bool


class MenuOut(BaseModel):
    canteen: MenuCanteen
    device: MenuDevice
    current_session: SessionBrief | None
    sessions: list[SessionBrief]
    items: list[MenuItemOut]
    server_time: DarTime


class LookupIn(BaseModel):
    card_uid: NfcUid


class LookupOut(BaseModel):
    first_name: str
    class_name: str
    meals_balance: int
    daily_limit: int | None
    spent_today: int
    remaining_today: int | None
    current_session: str | None
    meal_taken_this_session: bool


class SaleLineIn(BaseModel):
    menu_item_id: uuid.UUID
    qty: Qty


class SaleIn(BaseModel):
    card_uid: NfcUid
    items: list[SaleLineIn] = Field(min_length=1, max_length=20)

    @model_validator(mode="after")
    def _unique_items(self):
        ids = [line.menu_item_id for line in self.items]
        if len(set(ids)) != len(ids):
            raise ValueError("Each menu item may appear only once")
        return self


class SaleItemOut(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    menu_item_id: uuid.UUID
    name: str
    unit_price: int
    is_meal: bool
    qty: int


class SaleOut(BaseModel):
    id: uuid.UUID
    client_sale_id: uuid.UUID
    status: str
    student_id: uuid.UUID
    first_name: str
    canteen_id: uuid.UUID
    device_id: uuid.UUID
    device_label: str
    session_code: str | None
    items: list[SaleItemOut]
    total: int
    meals_balance_after: int
    journal_entry_id: uuid.UUID
    void_entry_id: uuid.UUID | None
    void_reason: str | None
    created_at: DarTime
    voided_at: DarTime | None
    replayed: bool = False


class AdminSaleOut(SaleOut):
    student_name: str
    offline: bool = False
    device_seq: int | None = None
    synced_at: DarTime | None = None
    device_tapped_at: DarTime | None = None


class SalePage(BaseModel):
    items: list[AdminSaleOut]
    page: int
    page_size: int
    total: int


class VoidIn(BaseModel):
    reason: Annotated[str, StringConstraints(strip_whitespace=True, min_length=1, max_length=300)]


# ---------------------------------------------------------------- guardian


class CanteenSettingsOut(BaseModel):
    allergens: list[str]
    guardian_daily_meal_limit: int | None
    school_daily_meal_limit: int | None
    effective_daily_meal_limit: int | None
    allergen_options: list[str]


class AllergensIn(BaseModel):
    allergens: AllergenList


class MealLimitIn(BaseModel):
    daily_meal_limit: Amount | None
