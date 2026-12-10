import uuid
from datetime import datetime

from sqlalchemy import BigInteger, CheckConstraint, String
from sqlalchemy.orm import Mapped, mapped_column

from app.db import Base
from app.models.common import created_at, uuid_pk


class School(Base):
    __tablename__ = "schools"
    __table_args__ = (
        CheckConstraint(
            "daily_meal_limit IS NULL OR daily_meal_limit > 0", name="ck_schools_daily_meal_limit"
        ),
    )

    id: Mapped[uuid.UUID] = uuid_pk()
    name: Mapped[str] = mapped_column(String(200), unique=True, nullable=False)
    location: Mapped[str | None] = mapped_column(String(200))
    # School default daily canteen limit in TZS (Phase 3); null means no limit.
    daily_meal_limit: Mapped[int | None] = mapped_column(BigInteger)
    created_at: Mapped[datetime] = created_at()
