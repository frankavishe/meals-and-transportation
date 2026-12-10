import uuid
from typing import Annotated, Literal

from pydantic import BaseModel, Field, StringConstraints

from app.models import TopUp
from app.schemas.common import Amount, DarTime, PhoneNumber, Pocket


class TopUpIn(BaseModel):
    student_id: uuid.UUID
    pocket: Pocket
    # Whole shillings; the 1,000-500,000 range is checked by the service (TOPUP_LIMIT).
    amount: Amount
    payer_phone: PhoneNumber


class GuardianTransferIn(BaseModel):
    student_id: uuid.UUID
    from_pocket: Pocket
    to_pocket: Pocket
    amount: Amount


class TopUpOut(BaseModel):
    id: uuid.UUID
    student_id: uuid.UUID
    student_name: str
    guardian_id: uuid.UUID
    pocket: str
    amount: int
    payer_phone: str
    provider: str
    order_reference: str
    status: str
    provider_reference: str | None
    failure_reason: str | None
    journal_entry_id: uuid.UUID | None
    created_at: DarTime
    updated_at: DarTime
    replayed: bool = False

    @classmethod
    def fields_of(cls, topup: TopUp) -> dict:
        return {
            "id": topup.id,
            "student_id": topup.student_id,
            "student_name": topup.student.full_name,
            "guardian_id": topup.guardian_id,
            "pocket": topup.pocket,
            "amount": topup.amount,
            "payer_phone": topup.payer_phone,
            "provider": topup.provider,
            "order_reference": topup.order_reference,
            "status": topup.status,
            "provider_reference": topup.provider_reference,
            "failure_reason": topup.failure_reason,
            "journal_entry_id": topup.journal_entry_id,
            "created_at": topup.created_at,
            "updated_at": topup.updated_at,
        }

    @classmethod
    def build(cls, topup: TopUp, replayed: bool = False) -> "TopUpOut":
        return cls(**cls.fields_of(topup), replayed=replayed)


class AdminTopUpOut(TopUpOut):
    guardian_name: str
    school_id: uuid.UUID

    @classmethod
    def build(cls, topup: TopUp, replayed: bool = False) -> "AdminTopUpOut":
        return cls(
            **cls.fields_of(topup),
            guardian_name=topup.guardian.name,
            school_id=topup.student.school_id,
        )


class TopUpPage(BaseModel):
    items: list[AdminTopUpOut]
    page: int
    page_size: int
    total: int


class SimulateIn(BaseModel):
    outcome: Literal["SUCCESS", "FAILED"]
    amount: Annotated[int, Field(strict=True, ge=0)] | None = None
    message: Annotated[str, StringConstraints(max_length=200)] | None = None


class WebhookAck(BaseModel):
    ok: bool = True
    status: str
