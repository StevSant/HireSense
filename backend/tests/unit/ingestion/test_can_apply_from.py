from __future__ import annotations

import pytest

from hiresense.ingestion.domain.can_apply_from import can_apply_from
from hiresense.ingestion.domain.models import NormalizedJob


def _job(location: str, **fields) -> NormalizedJob:
    return NormalizedJob(
        id="1",
        title="Engineer",
        company="Acme",
        description="",
        skills=[],
        location=location,
        source="linkedin",
        source_type="api",
        language="en",
        url="https://example.com/1",
        **fields,
    )


_US_ONLY = [
    "United States",
    "USA Only",
    "Boise, ID",
    "San Francisco, CA, US / Remote (US)",
    "Anywhere in the US",
    "Remote - US",
]


@pytest.mark.parametrize("location", _US_ONLY)
def test_a_us_job_needs_sponsorship_or_no_visa_requirement(location: str) -> None:
    assert not can_apply_from(_job(location), "Ecuador")
    assert not can_apply_from(_job(location, visa_sponsorship_available=False), "Ecuador")
    assert can_apply_from(_job(location, visa_sponsorship_available=True), "Ecuador")
    assert can_apply_from(_job(location, requires_existing_work_authorization=False), "Ecuador")


def test_a_refusal_to_sponsor_beats_a_missing_authorization_requirement() -> None:
    job = _job(
        "Austin, TX",
        visa_sponsorship_available=False,
        requires_existing_work_authorization=False,
    )
    assert not can_apply_from(job, "Ecuador")


def test_the_us_rule_covers_structured_countries_and_remote_roles() -> None:
    listed = {"countries": ["United States"]}
    assert not can_apply_from(_job("Plano", **listed), "Ecuador")
    assert can_apply_from(_job("Plano", visa_sponsorship_available=True, **listed), "Ecuador")
    assert not can_apply_from(_job("USA", remote_modality="remote"), "Ecuador")


@pytest.mark.parametrize(
    "location",
    [
        "REMOTE (US or anywhere)",
        "NYC OR REMOTE",
        "Remote; Europe; United States",
        "Remote (Americas & Europe)",
        "Remote - US, LATAM",
        "United States, Ecuador",
    ],
)
def test_a_job_also_open_beyond_the_us_stays(location: str) -> None:
    assert can_apply_from(_job(location), "Ecuador")


def test_latin_america_does_not_cover_someone_elsewhere() -> None:
    assert not can_apply_from(_job("Remote - US, LATAM"), "Spain")


@pytest.mark.parametrize("home", ["United States", "USA", "us"])
def test_someone_in_the_us_sees_us_jobs(home: str) -> None:
    assert can_apply_from(_job("Boise, ID"), home)
    assert can_apply_from(_job("Plano", countries=["United States"]), home)


def test_sponsorship_elsewhere_does_not_open_another_countrys_list() -> None:
    job = _job("Berlin", countries=["Germany"], visa_sponsorship_available=True)
    assert not can_apply_from(job, "Ecuador")
