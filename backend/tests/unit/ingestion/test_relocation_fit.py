import pytest

from hiresense.ingestion.domain.annual_usd_salary import annual_usd_salary
from hiresense.ingestion.domain.job_filter import JobQueryParams, filter_and_paginate
from hiresense.ingestion.domain.models import NormalizedJob
from hiresense.ingestion.domain.opportunity import InternationalPathway
from hiresense.ingestion.domain.relocation_fit import with_relocation_fit
from hiresense.ingestion.domain.seniority import SeniorityLevel


def _job(**overrides: object) -> NormalizedJob:
    values: dict[str, object] = {
        "id": "1",
        "title": "Software Engineer",
        "company": "Acme",
        "description": "Build useful software.",
        "source": "remotive",
        "source_type": "api",
        "url": "https://example.com/job",
        "location": "Austin, TX",
    }
    return NormalizedJob(**values | overrides)


@pytest.mark.parametrize(
    ("text", "expected"),
    [
        ("USD 120000-130000", 130_000),
        ("$85k–$145k + equity", 145_000),
        ("$120k USD + 10% equity (+ grow over time)", 120_000),
        ("$90,000 - $110,000 + 401k", 110_000),
        ("$80,000 with 401(k)", 80_000),
        ("USD 300-450/mo", None),
        ("$14 - $20/hour", None),
        ("USD 24-30", None),
        ("CAD 65000-90000", None),
        ("C$150,000", None),
        ("220K–300K", None),
        (None, None),
    ],
)
def test_annual_usd_salary(text: str | None, expected: int | None) -> None:
    assert annual_usd_salary(text) == expected


def test_stated_sponsorship_outranks_a_better_match_without_it() -> None:
    sponsored = with_relocation_fit(_job(visa_sponsorship_available=True, match_score=0.3), 100_000)
    past = with_relocation_fit(
        _job(employer_h1b_approvals=500, match_score=1.0, salary_range="$200k"), 100_000
    )

    assert sponsored.relocation_score > past.relocation_score
    assert past.relocation_reasons == ["500 new H-1B approvals on record", "Pays up to $200,000"]


def test_move_to_us_keeps_only_us_routes_best_chance_first() -> None:
    jobs = [
        _job(id="intern", title="Software Engineering Intern", match_score=0.9),
        _job(id="sponsor", visa_sponsorship_available=True, match_score=0.4),
        _job(id="refuses", visa_sponsorship_available=False, match_score=1.0),
        _job(id="berlin", location="Berlin", visa_sponsorship_available=True, match_score=1.0),
        _job(id="plain", match_score=1.0),
    ]

    page = filter_and_paginate(
        [with_relocation_fit(job, 100_000) for job in jobs],
        JobQueryParams(international_pathway=InternationalPathway.US_MOVE, sort="relocation_desc"),
    )

    assert [job.id for job in page.jobs] == ["sponsor", "intern"]


@pytest.mark.parametrize(
    ("overrides", "out_of_reach"),
    [
        ({"title": "Staff Software Engineer"}, True),
        ({"title": "Senior Software Engineer"}, True),
        ({"description": "Requires 6+ years of experience."}, True),
        ({"description": "Requires 3+ years of experience."}, False),
        ({"description": "Work with senior engineers."}, False),
        ({"title": "Junior Software Engineer"}, False),
    ],
)
def test_roles_two_levels_up_rank_below_reachable_sponsors(
    overrides: dict[str, object], out_of_reach: bool
) -> None:
    job = _job(**{"visa_sponsorship_available": True, "match_score": 1.0} | overrides)
    reachable = _job(visa_sponsorship_available=True, match_score=0.0)

    ranked = with_relocation_fit(job, 100_000, SeniorityLevel.JUNIOR)
    baseline = with_relocation_fit(reachable, 100_000, SeniorityLevel.JUNIOR)

    assert (ranked.relocation_score < baseline.relocation_score) is out_of_reach
    assert ("Asks for more experience than you have" in ranked.relocation_reasons) is out_of_reach


def test_unknown_candidate_level_is_never_held_against_a_role() -> None:
    job = with_relocation_fit(_job(title="Staff Engineer", visa_sponsorship_available=True), 0)

    assert job.relocation_reasons == ["Posting mentions visa sponsorship"]
