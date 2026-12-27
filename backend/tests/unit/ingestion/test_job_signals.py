import pytest

from hiresense.ingestion.domain.job_signals import (
    find_skills,
    known_skills,
    read_job_signals,
    skill_demand_score,
)
from hiresense.ingestion.domain.models import NormalizedJob
from hiresense.ingestion.domain.seniority import SeniorityLevel


def _job(title: str, description: str, company: str = "Acme") -> NormalizedJob:
    return NormalizedJob(
        id="1",
        title=title,
        company=company,
        description=description,
        source="x",
        source_type="api",
        url="https://example.com",
    )


@pytest.mark.parametrize(
    ("text", "expected"),
    [
        ("Python, Postgres and k8s.", {"python", "postgresql", "kubernetes"}),
        ("Python/Django or Node.js", {"python", "django", "node.js"}),
        ("C++ and C# (.NET)", {"c++", "c#", ".net"}),
        ("Experience with Go, Rust", {"go", "rust"}),
        ("Go to market with swift action", set()),
        ("JavaScript only", {"javascript"}),
        ("Spring Boot and GitHub Actions", {"spring boot", "github actions"}),
        ("Python-based and AWS-native", {"python", "aws"}),
        ("scikit-learn", {"scikit-learn"}),
        ("Join our R & D team, a Swift-moving one, for a typical workday", set()),
        ("", set()),
    ],
)
def test_find_skills(text: str, expected: set[str]) -> None:
    assert find_skills(text) == expected


def test_known_skills_reads_messy_profile_entries() -> None:
    skills = ["Python (primary)", "AWS (EC2", "Golang", "go", "Clean Architecture", "Watercolor"]

    assert known_skills(skills) == {"python", "aws", "go", "clean architecture"}


def test_employer_name_is_not_a_requirement() -> None:
    signals = read_job_signals(_job("Engineer", "Databricks uses Python.", "Databricks"))

    assert signals.skills == {"python"}


def test_level_comes_from_the_title() -> None:
    assert read_job_signals(_job("Staff Engineer", "")).level is SeniorityLevel.LEAD


def test_changed_text_is_read_again() -> None:
    assert read_job_signals(_job("Engineer", "Python")).skills == {"python"}
    assert read_job_signals(_job("Engineer", "Java")).skills == {"java"}


def test_demand_score_prefers_the_job_that_asks_for_what_you_have() -> None:
    known = known_skills(["Python", "FastAPI", "Docker", "Git", "PostgreSQL"])
    fits = read_job_signals(_job("Python Developer", "FastAPI, PostgreSQL, Docker"))
    other = read_job_signals(_job("C++ Engineer", "C++, CUDA, Python scripts, Docker, Git, Linux"))

    assert skill_demand_score(fits, known) > 0.6
    assert skill_demand_score(other, known) < 0.3


def test_demand_score_is_zero_when_nothing_is_asked_for() -> None:
    signals = read_job_signals(_job("Account Executive", "Sell things."))

    assert skill_demand_score(signals, frozenset({"python"})) == 0.0
