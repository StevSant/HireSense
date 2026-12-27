import time

import pytest

from hiresense.ingestion.domain.level_gap import role_level
from hiresense.ingestion.domain.posting_text import plain_posting_text, posting_excerpt

COMPANY = "<h2>About us</h2><p>" + "We are a company with a mission. " * 100 + "</p>"
REQUIREMENTS = "<h3>Requirements</h3><ul><li>Python and FastAPI</li><li>1+ years</li></ul>"


def test_plain_text_drops_markup_and_keeps_line_breaks() -> None:
    raw = '<p><span style="font-weight: 400;">R&amp;D role</span></p><ul><li>Python</li></ul>'

    assert plain_posting_text(raw) == "R&D role\nPython"


def test_plain_text_handles_escaped_markup() -> None:
    assert plain_posting_text("&lt;p&gt;Build APIs&lt;/p&gt;") == "Build APIs"


def test_plain_text_keeps_comparison_signs() -> None:
    assert plain_posting_text("latency < 5 ms and > 1 region") == "latency < 5 ms and > 1 region"


def test_short_posting_is_returned_whole() -> None:
    assert posting_excerpt(REQUIREMENTS, 500) == "Requirements\nPython and FastAPI\n1+ years"


def test_long_posting_keeps_its_requirements() -> None:
    excerpt = posting_excerpt(COMPANY + REQUIREMENTS, 600)

    assert len(excerpt) <= 600
    assert "Python and FastAPI" in excerpt


def test_long_posting_starts_at_the_role_when_one_is_marked() -> None:
    role = "<h3>About the role</h3><p>You will build billing.</p>"
    filler = "<p>" + "More detail here. " * 60 + "</p>"

    excerpt = posting_excerpt(COMPANY + role + filler + REQUIREMENTS, 600)

    assert excerpt.startswith("About the role\nYou will build billing.")
    assert "Python and FastAPI" in excerpt


def test_without_a_heading_the_beginning_is_kept() -> None:
    assert posting_excerpt("word " * 500, 50) == ("word " * 10)


@pytest.mark.parametrize(
    "text",
    ["<" + " " * 50_000, "a" + "\u2003" * 50_000 + "b", "1" + "\u2003" * 50_000, "<a" * 50_000],
)
def test_hostile_text_is_read_in_linear_time(text: str) -> None:
    started = time.perf_counter()

    posting_excerpt(text, 3500)
    role_level("Engineer", text)

    # Quadratic patterns took seconds to minutes here; linear ones take milliseconds.
    assert time.perf_counter() - started < 1.0
