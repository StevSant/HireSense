import pytest

from hiresense.ingestion.domain.level_gap import level_gap
from hiresense.ingestion.domain.seniority import SeniorityLevel


@pytest.mark.parametrize(
    ("title", "description", "expected"),
    [
        ("Software Engineer", "Our founders bring 15+ years of experience.", 0),
        ("Software Engineer", "Requires 5+ years of experience. Entry level welcome.", 0),
        ("Member of Technical Staff", "New grads welcome.", 0),
        ("Staff Engineer", "", 3),
        ("Software Engineer", "You have 6+ years of experience.", 2),
    ],
)
def test_level_gap_for_a_junior(title: str, description: str, expected: int) -> None:
    assert level_gap(SeniorityLevel.JUNIOR, title, description) == expected
