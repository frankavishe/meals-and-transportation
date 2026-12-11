import uuid

from pydantic import BaseModel, ConfigDict

from app.schemas.common import DarTime, NfcUid


class CardIn(BaseModel):
    nfc_uid: NfcUid


class ReplaceCardIn(BaseModel):
    new_nfc_uid: NfcUid


class CardOut(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: uuid.UUID
    nfc_uid: str
    student_id: uuid.UUID
    status: str
    replaces_card_id: uuid.UUID | None
    offline_limit_meals: int | None = None
    offline_limit_transit: int | None = None
    issued_at: DarTime
    updated_at: DarTime


class CardLookup(BaseModel):
    id: uuid.UUID
    nfc_uid: str
    status: str
    student_id: uuid.UUID
    student_name: str


class ReplaceCardOut(BaseModel):
    old: CardOut
    new: CardOut
