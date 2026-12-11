"""Offline snapshot, sync and offline administration (005 contracts/api.md)."""

import itertools
import uuid
from datetime import date
from typing import Annotated, Literal

from pydantic import BaseModel, ConfigDict, Field, model_validator

from app.config import settings
from app.models.transit import MAX_STAGES
from app.schemas.canteen import MenuOut, Qty
from app.schemas.common import DarTime, NfcUid
from app.schemas.transit import TerminalRouteOut

MAX_BATCH = 100

Limit = Annotated[int, Field(strict=True, ge=0, le=settings.max_amount)]
Seq = Annotated[int, Field(strict=True, ge=1)]
StageSeq = Annotated[int, Field(strict=True, ge=1, le=MAX_STAGES)]
Price = Annotated[int, Field(strict=True, ge=1, le=settings.max_amount)]
Fare = Annotated[int, Field(strict=True, ge=0, le=settings.max_amount)]

# ---------------------------------------------------------------- snapshot


class BlockedCardOut(BaseModel):
    """A blocked, lost or replaced card: its UID only, so the terminal refuses it (FR-003)."""

    uid: str
    status: Literal["BLOCKED"]


class CanteenCardOut(BaseModel):
    uid: str
    status: Literal["ACTIVE"]
    first_name: str
    class_name: str
    balance: int
    offline_limit: int
    daily_limit: int | None
    spent_today: int
    sessions_used: list[str]
    disallowed_item_ids: list[uuid.UUID]


class PassBrief(BaseModel):
    id: uuid.UUID
    valid_from: date
    valid_to: date


class DaladalaCardOut(BaseModel):
    uid: str
    status: Literal["ACTIVE"]
    first_name: str
    balance: int
    offline_limit: int
    ride_cap: int | None
    spend_cap: int | None
    rides_today: int
    spent_today: int
    last_ride_at: DarTime | None
    pass_: PassBrief | None = Field(serialization_alias="pass")


class _SnapshotBase(BaseModel):
    issued_at: DarTime
    day: date
    last_seq: int
    offline_window_hours: int


class CanteenOfflineDataOut(_SnapshotBase):
    menu: MenuOut
    cards: list[Annotated[CanteenCardOut | BlockedCardOut, Field(discriminator="status")]]


class DaladalaOfflineDataOut(_SnapshotBase):
    route: TerminalRouteOut
    cards: list[Annotated[DaladalaCardOut | BlockedCardOut, Field(discriminator="status")]]


# ---------------------------------------------------------------- sync


class SyncTapIn(BaseModel):
    """The envelope of one queued tap. Its contents are validated one tap at a time by the
    service (CanteenTapContent / DaladalaTapContent), so a single malformed tap is rejected
    on its own and never blocks the terminal's queue."""

    model_config = ConfigDict(extra="allow")

    client_id: uuid.UUID
    seq: Seq
    tapped_at: DarTime
    snapshot_issued_at: DarTime


class SyncIn(BaseModel):
    queue_length: Annotated[int, Field(strict=True, ge=0)]
    taps: list[SyncTapIn] = Field(default_factory=list, max_length=MAX_BATCH)

    @model_validator(mode="after")
    def _ordered(self):
        seqs = [t.seq for t in self.taps]
        if any(b <= a for a, b in itertools.pairwise(seqs)):
            raise ValueError("Taps must be in strictly increasing seq order")
        if self.queue_length < len(self.taps):
            raise ValueError("queue_length must be at least the number of taps sent")
        return self


class OfflineSaleLine(BaseModel):
    menu_item_id: uuid.UUID
    qty: Qty
    unit_price: Price


class CanteenTapContent(BaseModel):
    card_uid: NfcUid
    items: list[OfflineSaleLine] = Field(min_length=1, max_length=20)

    @model_validator(mode="after")
    def _unique_items(self):
        ids = [line.menu_item_id for line in self.items]
        if len(set(ids)) != len(ids):
            raise ValueError("Each menu item may appear only once")
        return self


class DaladalaTapContent(BaseModel):
    card_uid: NfcUid
    route_id: uuid.UUID
    boarding_seq: StageSeq
    alighting_seq: StageSeq | None = None
    fare: Fare
    pass_id: uuid.UUID | None = None

    @model_validator(mode="after")
    def _pass_iff_free(self):
        if (self.fare == 0) != (self.pass_id is not None):
            raise ValueError("A ride is free exactly when it is a pass ride")
        return self


Outcome = Literal["POSTED", "POSTED_WITH_EXCEPTION", "DUPLICATE", "REJECTED"]


class SyncResultOut(BaseModel):
    client_id: uuid.UUID
    seq: int
    outcome: Outcome
    id: uuid.UUID | None = None
    exceptions: list[str] = Field(default_factory=list)
    code: str | None = None
    detail: str | None = None


class SyncOut(BaseModel):
    synced_at: DarTime
    results: list[SyncResultOut]


# ---------------------------------------------------------------- admin


class OfflineLimitsIn(BaseModel):
    meals: Limit
    transit: Limit


class OfflineLimitsOut(BaseModel):
    meals: int
    transit: int


class CardOfflineLimitsIn(BaseModel):
    meals: Limit | None
    transit: Limit | None


class CardOfflineLimitsOut(BaseModel):
    id: uuid.UUID
    nfc_uid: str
    status: str
    offline_limit_meals: int | None
    offline_limit_transit: int | None
    effective_offline_limit_meals: int
    effective_offline_limit_transit: int


class DeviceSyncOut(BaseModel):
    id: uuid.UUID
    kind: str
    label: str
    status: str
    place: str
    last_seen_at: DarTime | None
    last_refresh_at: DarTime | None
    last_sync_at: DarTime | None
    reported_queue_length: int
    max_seq: int
    gaps: list[int]
    gap_count: int
    rejected_count: int
    open_exceptions: int
    lagging: bool


class ExceptionOut(BaseModel):
    id: uuid.UUID
    device_id: uuid.UUID
    device_label: str
    kind: Literal["SALE", "RIDE"]
    sale_id: uuid.UUID | None
    ride_id: uuid.UUID | None
    student_id: uuid.UUID
    student_name: str
    amount: int
    tapped_at: DarTime
    synced_at: DarTime | None
    codes: list[str]
    status: str
    note: str | None
    reviewed_at: DarTime | None
    record_status: str


class ExceptionPage(BaseModel):
    items: list[ExceptionOut]
    page: int
    page_size: int
    total: int


class ReviewIn(BaseModel):
    note: str = Field(min_length=1, max_length=300)


class RejectionOut(BaseModel):
    id: uuid.UUID
    device_id: uuid.UUID
    device_label: str
    client_id: uuid.UUID
    seq: int
    tapped_at: DarTime
    code: str
    detail: str
    payload: dict
    created_at: DarTime


class RejectionPage(BaseModel):
    items: list[RejectionOut]
    page: int
    page_size: int
    total: int


class NegativeBalanceOut(BaseModel):
    student_id: uuid.UUID
    full_name: str
    school_id: uuid.UUID
    class_name: str
    meals: int
    transit: int
