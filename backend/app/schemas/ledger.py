import uuid
from typing import Annotated

from pydantic import BaseModel, StringConstraints

from app.models import JournalEntry
from app.schemas.common import Amount, DarTime, Pocket


class PostingOut(BaseModel):
    account_id: uuid.UUID
    account_kind: str
    amount: int


class EntryOut(BaseModel):
    id: uuid.UUID
    entry_type: str
    description: str
    created_at: DarTime
    reverses_entry_id: uuid.UUID | None
    postings: list[PostingOut]
    replayed: bool = False

    @classmethod
    def build(cls, entry: JournalEntry, replayed: bool = False) -> "EntryOut":
        return cls(
            id=entry.id,
            entry_type=entry.entry_type,
            description=entry.description,
            created_at=entry.created_at,
            reverses_entry_id=entry.reverses_entry_id,
            postings=[
                PostingOut(account_id=p.account_id, account_kind=p.account.kind, amount=p.amount)
                for p in entry.postings
            ],
            replayed=replayed,
        )


class DevCreditIn(BaseModel):
    student_id: uuid.UUID
    pocket: Pocket
    amount: Amount
    description: Annotated[str, StringConstraints(max_length=200)] = ""


class TransferIn(BaseModel):
    student_id: uuid.UUID
    from_pocket: Pocket
    to_pocket: Pocket
    amount: Amount
    guardian_id: uuid.UUID
    guardian_authorised: bool


class ReverseIn(BaseModel):
    reason: Annotated[str, StringConstraints(strip_whitespace=True, min_length=1, max_length=200)]


class TrialBalance(BaseModel):
    accounts_total: int
    by_kind: dict[str, int]


class StatementLine(BaseModel):
    entry_id: uuid.UUID
    created_at: DarTime
    entry_type: str
    description: str
    amount: int
    balance_after: int


class StatementPage(BaseModel):
    items: list[StatementLine]
    page: int
    page_size: int
    total: int
