import pytest

from hiresense.ingestion.domain.job_filter import JobQueryParams, filter_and_paginate
from hiresense.ingestion.domain.models import NormalizedJob
from hiresense.ingestion.domain.opportunity import (
    InternationalPathway,
    OpportunityType,
    classify_opportunity_type,
    international_pathways,
    is_worldwide_remote,
)


def _job(**overrides: object) -> NormalizedJob:
    values: dict[str, object] = {
        "id": "1",
        "title": "Software Engineer",
        "company": "Acme",
        "description": "Build useful software.",
        "source": "remotive",
        "source_type": "api",
        "url": "https://example.com/job",
    }
    values.update(overrides)
    return NormalizedJob(**values)


def test_internship_type_wins_over_generic_source_employment_type() -> None:
    assert (
        classify_opportunity_type("full_time", "Software Engineering Intern")
        == OpportunityType.INTERNSHIP
    )
    assert _job(
        employment_type="full_time", title="Software Engineering Intern"
    ).opportunity_type == ("internship")


def test_junior_role_without_explicit_employment_type_is_entry_level() -> None:
    assert classify_opportunity_type(None, "Junior Backend Engineer") == OpportunityType.ENTRY_LEVEL


def test_international_pathways_only_include_explicit_or_structured_routes() -> None:
    assert international_pathways(
        visa_sponsorship_available=True,
        remote_modality="on_site",
        countries=["United States"],
    ) == ["international", "visa_sponsorship", "us_visa_sponsorship", "us_move"]
    assert international_pathways(
        visa_sponsorship_available=None,
        remote_modality="remote",
        countries=[],
    ) == ["international", "worldwide_remote", "remote_latam"]
    assert (
        international_pathways(
            visa_sponsorship_available=None,
            remote_modality="on_site",
            countries=["United States"],
        )
        == []
    )


def test_filter_by_internship_and_international_pathway() -> None:
    jobs = [
        _job(id="intern", title="Software Engineering Intern", employment_type="full_time"),
        _job(
            id="sponsored",
            title="Software Engineer",
            visa_sponsorship_available=True,
            location="Berlin, Germany",
            remote_modality="on_site",
        ),
        _job(
            id="local",
            title="Software Engineer",
            location="New York, NY",
            remote_modality="on_site",
        ),
    ]

    internships = filter_and_paginate(
        jobs, JobQueryParams(opportunity_type=OpportunityType.INTERNSHIP)
    )
    assert [job.id for job in internships.jobs] == ["intern"]

    international = filter_and_paginate(
        jobs, JobQueryParams(international_pathway=InternationalPathway.INTERNATIONAL)
    )
    assert [job.id for job in international.jobs] == ["sponsored"]


@pytest.mark.parametrize(
    ("location", "expected"),
    [
        ("", True),
        ("Remote", True),
        ("Remote (Worldwide)", True),
        ("100% Remote - Anywhere", True),
        ("Remote Spain", False),
        ("USA", False),
    ],
)
def test_worldwide_remote_needs_a_location_that_names_no_place(
    location: str, expected: bool
) -> None:
    assert is_worldwide_remote("remote", [], location) is expected


@pytest.mark.parametrize(
    ("facts", "expected"),
    [
        ({"location": "Latin America"}, True),
        ({"location": "Remote (EU/LatAm/US)"}, True),
        ({"location": "REMOTE (Americas & Europe)"}, True),
        ({"location": "Remote", "remote_modality": "remote"}, True),
        ({"remote_modality": "remote", "countries": ["Chile", "Peru", "Colombia"]}, True),
        # One country is a restriction to that country, not a regional role.
        ({"remote_modality": "remote", "countries": ["Chile"]}, False),
        ({"location": "Latin America", "remote_modality": "on_site"}, False),
        ({"location": "Remote - US"}, False),
        ({"location": "Latina, Italy"}, False),
    ],
)
def test_remote_from_latin_america_route(facts: dict[str, object], expected: bool) -> None:
    assert ("remote_latam" in _job(**facts).international_pathways) is expected


@pytest.mark.parametrize(
    ("location", "expected"),
    [
        ("San Francisco, CA", True),
        ("Remote - US", True),
        ("New York City, NY; London, UK", True),
        ("United States", True),
        ("Remote Spain", False),
        ("London, UK", False),
        ("Toronto, ON, CAN", False),
        ("Join us in Berlin", False),
    ],
)
def test_us_sponsorship_route_needs_both_the_us_and_sponsorship(
    location: str, expected: bool
) -> None:
    job = _job(location=location, visa_sponsorship_available=True)

    assert ("us_visa_sponsorship" in job.international_pathways) is expected
    assert "us_visa_sponsorship" not in _job(location=location).international_pathways


def test_us_internship_route() -> None:
    title = "Software Engineering Intern"

    assert "us_internship" in _job(title=title, location="Seattle, WA").international_pathways
    assert "us_internship" not in _job(title=title, location="Berlin").international_pathways
    assert "us_internship" not in _job(location="Seattle, WA").international_pathways
    mentions_interns = _job(location="Seattle, WA", description="You will mentor an intern.")
    assert "us_internship" not in mentions_interns.international_pathways


def test_us_internship_is_not_offered_when_the_posting_refuses_sponsorship() -> None:
    job = _job(
        title="Software Engineering Intern",
        location="Seattle, WA",
        visa_sponsorship_available=False,
    )

    assert "us_internship" not in job.international_pathways


def test_past_h1b_sponsor_route_needs_a_us_role_that_does_not_refuse() -> None:
    known = {"location": "Austin, TX", "employer_h1b_approvals": 12}

    assert "us_past_sponsor" in _job(**known).international_pathways
    assert "us_past_sponsor" not in _job(**known | {"location": "Paris"}).international_pathways
    assert (
        "us_past_sponsor"
        not in _job(**known, visa_sponsorship_available=False).international_pathways
    )
    assert (
        "us_past_sponsor"
        not in _job(**known | {"employer_h1b_approvals": 0}).international_pathways
    )


def test_us_role_open_to_people_without_a_visa_is_a_lead_not_an_offer() -> None:
    open_role = {"location": "New York, NY, US", "requires_existing_work_authorization": False}

    assert _job(**open_role).international_pathways == ["us_visa_not_required", "us_move"]
    assert _job(**open_role | {"location": "Paris"}).international_pathways == []
    assert _job(**open_role, visa_sponsorship_available=False).international_pathways == []
    assert _job(location="New York, NY, US").international_pathways == []
