import pytest

from hiresense.ingestion.domain.job_filter import JobQueryParams, filter_and_paginate
from hiresense.ingestion.domain.models import NormalizedJob, RawJobListing
from hiresense.ingestion.domain.normalizers.getonboard_normalizer import GetOnBoardNormalizer
from hiresense.ingestion.domain.seniority import SeniorityLevel
from hiresense.ingestion.domain.with_role_level import with_role_level


def _job(title: str = "Engineer", description: str = "", **metadata: object) -> NormalizedJob:
    return NormalizedJob(
        id="a",
        title=title,
        company="Acme",
        description=description,
        source="x",
        source_type="api",
        url="https://example.com/a",
        source_metadata=metadata,
    )


@pytest.mark.parametrize(
    ("job", "level", "years", "above"),
    [
        (_job("Senior Engineer"), "senior", None, 2),
        (_job(description="You have 3+ years of experience."), "mid", 3, 1),
        (_job(description="1+ years of experience."), "junior", 1, 0),
        (_job(stated_level="mid"), "mid", None, 1),
        (_job("Senior Engineer", stated_level="junior"), "junior", None, 0),
        (_job(min_experience="6+ years"), "senior", 6, 2),
        (_job(), None, None, None),
    ],
)
def test_role_level_for_a_junior(
    job: NormalizedJob, level: str | None, years: int | None, above: int | None
) -> None:
    result = with_role_level(job, SeniorityLevel.JUNIOR)

    assert result.role_level == level
    assert result.min_years_experience == years
    assert result.levels_above_candidate == above


def test_no_comparison_without_a_candidate_level() -> None:
    result = with_role_level(_job("Senior Engineer"), SeniorityLevel.UNKNOWN)

    assert result.role_level == "senior"
    assert result.levels_above_candidate is None


def test_seniority_filter_agrees_with_the_level_shown() -> None:
    jobs = [_job(description="Work with senior engineers.", stated_level="junior")]

    senior = filter_and_paginate(jobs, JobQueryParams(seniority_levels=[SeniorityLevel.SENIOR]))
    junior = filter_and_paginate(jobs, JobQueryParams(seniority_levels=[SeniorityLevel.JUNIOR]))

    assert (senior.total, junior.total) == (0, 1)


def test_get_on_board_level_and_applicants_are_kept() -> None:
    raw = RawJobListing(
        source="getonboard",
        source_id="1",
        raw_data={
            "attributes": {
                "title": "Dev",
                "seniority": {"data": {"id": 3, "type": "seniority"}},
                "applications_count": 141,
            }
        },
    )

    metadata = GetOnBoardNormalizer().normalize(raw)["source_metadata"]

    assert metadata == {"stated_level": "mid", "applicants": 141}


@pytest.mark.parametrize(
    ("title", "description", "level"),
    [
        ("Engineer", "This is an entry level role with a growth path.", "junior"),
        ("Ingeniero Full-Stack", "Buscamos un/a desarrollador/a junior.", "junior"),
        ("Software Engineer, New Grad", "", "junior"),
        ("Software Engineer I, Backend", "", "junior"),
        ("Software Engineer II", "", None),
        ("Engineer", "Mentor junior engineers.", None),
        ("Engineer", "We are looking for someone to mentor junior engineers.", None),
        ("Engineer", "This is not an entry-level position.", None),
        ("Engineer", "Associate or bachelor's degree.", None),
        ("Engineer", "Excluding internship experience.", None),
    ],
)
def test_level_and_role_type_agree(title: str, description: str, level: str | None) -> None:
    job = _job(title, description)

    assert with_role_level(job, SeniorityLevel.JUNIOR).role_level == level
    assert (job.opportunity_type == "entry_level") == (level == "junior")


def test_internship_contract_is_intern_level() -> None:
    job = _job().model_copy(update={"employment_type": "internship"})

    assert with_role_level(job, SeniorityLevel.JUNIOR).role_level == "intern"


def test_board_stated_junior_is_an_entry_level_role() -> None:
    assert _job(stated_level="junior").opportunity_type == "entry_level"
