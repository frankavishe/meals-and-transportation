"""Server time in Africa/Dar_es_Salaam, shared by the canteen and transit services.

Each service module imports `clock` by name, so tests monkeypatch it on that module
(for example `app.services.canteen.clock` or `app.services.transit.clock`).
"""

from datetime import datetime, time, timedelta

from app.schemas.common import DAR


def clock() -> datetime:
    return datetime.now(DAR)


def today_bounds(now: datetime) -> tuple[datetime, datetime]:
    """Start and end of `now`'s calendar day in Dar es Salaam."""
    start = datetime.combine(now.astimezone(DAR).date(), time.min, tzinfo=DAR)
    return start, start + timedelta(days=1)
