from __future__ import annotations

from hiresense.ingestion.domain.job_scorer import score_job_against_skills, score_jobs
from hiresense.ingestion.domain.models import NormalizedJob
from hiresense.shared.kernel import build_skill_set


def _job(*, skills: list[str], description: str = "") -> NormalizedJob:
    return NormalizedJob(
        id="1",
        title="Engineer",
        company="acme",
        description=description,
        skills=skills,
        source="x",
        source_type="api",
        url="https://example.com",
    )


def test_drops_level_qualifiers_and_blanks() -> None:
    skills = ["Python (primary)", "Golang (básico)", "FastAPI", "", "(basic)"]

    assert build_skill_set(skills) == {"python", "golang", "fastapi"}


def test_does_not_resolve_aliases() -> None:
    """ "golang" must stay as written: the scorer also searches prose for these
    terms, and the canonical "go" would match "go to market"."""
    assert build_skill_set(["Golang"]) == {"golang"}


def test_qualified_profile_skill_matches_a_plain_job_tag() -> None:
    [scored] = score_jobs([_job(skills=["Python"])], ["Python (primary)"])

    assert scored.match_score == 1.0


def test_qualified_profile_skill_matches_the_job_description() -> None:
    job = _job(skills=[], description="We use Python daily.")

    score = score_job_against_skills(job, build_skill_set(["Python (primary)"]))

    assert score is not None and score > 0


def test_leading_dot_is_part_of_the_skill_name() -> None:
    skill_set = build_skill_set([".NET (basic)"])

    assert skill_set == {".net"}
    assert score_job_against_skills(_job(skills=[".NET"]), skill_set) == 1.0
