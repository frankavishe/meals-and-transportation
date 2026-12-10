"""The daladala fare engine (research R1). Pure: no database, so every stage pair is testable.

A route has `stage_count` ordered stages (seq 1..N) and fare bands by the number of stages
travelled. A ride costs the band for |boarding - alighting| stages, clamped to the highest
band. Students pay the student (concession) fare.
"""

from dataclasses import dataclass

from app.ledger.errors import DomainError
from app.models.transit import FLAT, STAGE

# (stages, adult_fare, student_fare)
Band = tuple[int, int, int]


@dataclass(frozen=True)
class Quote:
    stages: int
    student_fare: int
    adult_fare: int


def validate_bands(kind: str, bands: list[Band]) -> None:
    """Bands run 1..N without gaps; FLAT has exactly one; fares > 0; student <= adult."""
    if kind not in (FLAT, STAGE):
        raise DomainError("VALIDATION", "Fare kind must be FLAT or STAGE")
    if not bands:
        raise DomainError("VALIDATION", "A fare needs at least one band")
    if kind == FLAT and len(bands) != 1:
        raise DomainError("VALIDATION", "A flat fare has exactly one band")
    ordered = sorted(bands)
    if [b[0] for b in ordered] != list(range(1, len(ordered) + 1)):
        raise DomainError("VALIDATION", "Fare bands must run 1, 2, 3 ... stages without gaps")
    for stages, adult, student in ordered:
        if adult <= 0 or student <= 0:
            raise DomainError("VALIDATION", "Fares must be above zero")
        if student > adult:
            raise DomainError(
                "VALIDATION", f"The student fare for {stages} stage(s) is above the adult fare"
            )


def _check_seq(seq: int, stage_count: int) -> None:
    if not 1 <= seq <= stage_count:
        raise DomainError("STAGE_INVALID", "That stage is not on this route")


def quote(
    fare_kind: str,
    bands: list[Band],
    stage_count: int,
    boarding_seq: int,
    alighting_seq: int | None,
) -> Quote:
    """The fare for one ride. Direction does not matter."""
    _check_seq(boarding_seq, stage_count)
    if alighting_seq is None:
        if fare_kind != FLAT:
            raise DomainError("STAGE_INVALID", "Choose where the student is going")
        stages = 1
    else:
        _check_seq(alighting_seq, stage_count)
        if alighting_seq == boarding_seq:
            raise DomainError("STAGE_INVALID", "Boarding and destination stages are the same")
        stages = abs(alighting_seq - boarding_seq)

    by_stages = {b[0]: b for b in bands}
    band = by_stages[1] if fare_kind == FLAT else by_stages[min(stages, max(by_stages))]
    return Quote(stages=stages, student_fare=band[2], adult_fare=band[1])
