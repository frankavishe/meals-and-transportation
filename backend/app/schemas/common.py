import re
from datetime import datetime
from typing import Annotated, Literal
from zoneinfo import ZoneInfo

from pydantic import AfterValidator, Field

from app.config import settings

DAR = ZoneInfo(settings.timezone)

Pocket = Literal["MEALS", "TRANSIT"]

# Whole shillings only: strict rejects 10.5, 10.0 and "100".
Amount = Annotated[int, Field(strict=True, gt=0, le=settings.max_amount)]

# Timestamps are returned in Dar es Salaam time (+03:00).
DarTime = Annotated[datetime, AfterValidator(lambda d: d.astimezone(DAR))]

_PHONE_PATTERNS = [
    re.compile(r"^0([67]\d{8})$"),
    re.compile(r"^([67]\d{8})$"),
    re.compile(r"^255([67]\d{8})$"),
]


def normalise_phone(raw: str) -> str:
    """Accept 07.., 7.., 2557.., +2557.. (also 06..); return +255XXXXXXXXX."""
    digits = re.sub(r"[\s\-()]", "", raw or "").removeprefix("+")
    for pattern in _PHONE_PATTERNS:
        match = pattern.match(digits)
        if match:
            return f"+255{match.group(1)}"
    raise ValueError("Phone must be a Tanzanian mobile number, e.g. 0712345678")


def normalise_uid(raw: str) -> str:
    """NFC UID as uppercase hex without separators, 8-20 characters."""
    uid = re.sub(r"[\s:\-]", "", raw or "").upper()
    if not re.fullmatch(r"[0-9A-F]{8,20}", uid):
        raise ValueError("Card UID must be 8-20 hexadecimal characters")
    return uid


PhoneNumber = Annotated[str, AfterValidator(normalise_phone)]
NfcUid = Annotated[str, AfterValidator(normalise_uid)]
