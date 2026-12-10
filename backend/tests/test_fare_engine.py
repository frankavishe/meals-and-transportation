"""US2 milestone: the fare engine across every stage pair (research R1). Pure: no database."""

import itertools

import pytest

from app.ledger.errors import DomainError
from app.services.fares import quote, validate_bands

# (stages, adult, student)
FOUR_BANDS = [(1, 400, 200), (2, 600, 300), (3, 800, 400)]


def _bands(n: int) -> list[tuple[int, int, int]]:
    return [(s, 200 * s + 200, 100 * s + 100) for s in range(1, n + 1)]


@pytest.mark.parametrize(("stage_count", "band_count"), [(2, 1), (4, 3), (7, 6), (7, 3)])
def test_every_ordered_pair_on_stage_routes(stage_count, band_count):
    bands = _bands(band_count)
    by_stages = {s: (adult, student) for s, adult, student in bands}
    pairs = list(itertools.permutations(range(1, stage_count + 1), 2))
    assert len(pairs) == stage_count * (stage_count - 1)
    for a, b in pairs:
        q = quote("STAGE", bands, stage_count, a, b)
        travelled = abs(a - b)
        adult, student = by_stages[min(travelled, band_count)]
        assert q.stages == travelled, (a, b)
        assert (q.student_fare, q.adult_fare) == (student, adult), (a, b)
        # direction does not matter
        assert quote("STAGE", bands, stage_count, b, a) == q


def test_four_stage_route_examples():
    assert quote("STAGE", FOUR_BANDS, 4, 1, 2).student_fare == 200
    assert quote("STAGE", FOUR_BANDS, 4, 1, 3).student_fare == 300
    assert quote("STAGE", FOUR_BANDS, 4, 1, 4).student_fare == 400
    assert quote("STAGE", FOUR_BANDS, 4, 4, 1).student_fare == 400
    assert quote("STAGE", FOUR_BANDS, 4, 3, 2).student_fare == 200


def test_rides_longer_than_the_top_band_use_the_top_band():
    bands = [(1, 400, 200), (2, 600, 300)]
    assert quote("STAGE", bands, 7, 1, 7).student_fare == 300
    assert quote("STAGE", bands, 7, 1, 7).stages == 6


def test_flat_route_any_pair_and_no_destination():
    bands = [(1, 500, 250)]
    for a, b in itertools.permutations(range(1, 6), 2):
        assert quote("FLAT", bands, 5, a, b).student_fare == 250
    q = quote("FLAT", bands, 5, 3, None)
    assert q.student_fare == 250 and q.stages == 1


@pytest.mark.parametrize(
    ("kind", "boarding", "alighting"),
    [
        ("STAGE", 2, 2),
        ("FLAT", 2, 2),
        ("STAGE", 0, 2),
        ("STAGE", 1, 5),
        ("STAGE", 5, 1),
        ("FLAT", 6, None),
        ("STAGE", 1, None),
    ],
)
def test_invalid_stages(kind, boarding, alighting):
    bands = FOUR_BANDS if kind == "STAGE" else [(1, 500, 250)]
    with pytest.raises(DomainError) as exc:
        quote(kind, bands, 4, boarding, alighting)
    assert exc.value.code == "STAGE_INVALID"


@pytest.mark.parametrize(
    ("kind", "bands"),
    [
        ("STAGE", [(1, 400, 200), (3, 800, 400)]),  # gap
        ("STAGE", [(2, 400, 200)]),  # does not start at 1
        ("FLAT", [(1, 400, 200), (2, 600, 300)]),  # flat with two bands
        ("STAGE", []),
        ("STAGE", [(1, 400, 500)]),  # student above adult
        ("STAGE", [(1, 0, 0)]),
        ("BUS", [(1, 400, 200)]),
    ],
)
def test_validate_bands_rejects(kind, bands):
    with pytest.raises(DomainError) as exc:
        validate_bands(kind, bands)
    assert exc.value.code == "VALIDATION"


def test_validate_bands_accepts_equal_fares_and_unsorted_input():
    validate_bands("STAGE", [(2, 300, 300), (1, 200, 200)])
    validate_bands("FLAT", [(1, 500, 500)])
