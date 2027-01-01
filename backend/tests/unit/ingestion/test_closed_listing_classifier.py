from __future__ import annotations

from pathlib import Path

from hiresense.ingestion.domain.closed_listing_classifier import (
    Verdict,
    classify_listing,
)
from hiresense.shared.config.groups import IngestionSettings

MARKERS = [
    "no longer accepting",
    "position has been filled",
    "this job is closed",
    "ya no está disponible",
]


def test_404_is_closed() -> None:
    assert classify_listing(status_code=404, body="", markers=MARKERS) == Verdict.CLOSED


def test_410_is_closed() -> None:
    assert classify_listing(status_code=410, body="x", markers=MARKERS) == Verdict.CLOSED


def test_200_with_marker_is_closed() -> None:
    body = "<h1>This Job Is Closed</h1>"
    assert classify_listing(status_code=200, body=body, markers=MARKERS) == Verdict.CLOSED


def test_200_with_spanish_marker_is_closed() -> None:
    body = "<p>Esta oferta YA NO ESTÁ DISPONIBLE.</p>"
    assert classify_listing(status_code=200, body=body, markers=MARKERS) == Verdict.CLOSED


def test_200_plain_is_open() -> None:
    assert classify_listing(status_code=200, body="Apply now!", markers=MARKERS) == Verdict.OPEN


def test_5xx_is_unknown() -> None:
    assert classify_listing(status_code=503, body="", markers=MARKERS) == Verdict.UNKNOWN


def test_empty_markers_keeps_200_open() -> None:
    assert classify_listing(status_code=200, body="filled", markers=[]) == Verdict.OPEN


def _workday_page(*, available: bool) -> str:
    """The inline script of a Workday job page, which answers 200 either way."""
    return f"""<script>
        window.workday = window.workday || {{
          tenant: "acme",
          siteId: "Careers",
          postingAvailable: {str(available).lower()},
          requestLocale: "en-US",
        }};
      </script>"""


def _default_markers() -> list[str]:
    return IngestionSettings.model_fields["job_closed_markers"].default


def test_removed_workday_posting_is_closed_by_default_markers() -> None:
    body = _workday_page(available=False)
    verdict = classify_listing(status_code=200, body=body, markers=_default_markers())
    assert verdict == Verdict.CLOSED


def test_live_workday_posting_stays_open_with_default_markers() -> None:
    body = _workday_page(available=True)
    verdict = classify_listing(status_code=200, body=body, markers=_default_markers())
    assert verdict == Verdict.OPEN


def test_env_example_lists_the_default_markers() -> None:
    env_example = Path(__file__).parents[3] / ".env.example"
    line = next(
        line
        for line in env_example.read_text(encoding="utf-8").splitlines()
        if line.startswith("JOB_CLOSED_MARKERS=")
    )
    assert line.removeprefix("JOB_CLOSED_MARKERS=").split(",") == _default_markers()
