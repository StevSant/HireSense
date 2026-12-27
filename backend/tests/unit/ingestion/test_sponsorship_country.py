import pytest

from hiresense.ingestion.domain.work_authorization_facts import add_work_authorization_facts

GERMANY_ONLY = (
    "We can sponsor visas to Germany; for any other country, you need to have existing right to "
    "work."
)


def _sponsors(description: str, location: str, countries: list[str] | None = None) -> bool | None:
    job = {"description": description, "location": location, "countries": countries}
    return add_work_authorization_facts(job)["visa_sponsorship_available"]


@pytest.mark.parametrize(
    "location",
    ["New York, United States", "Texas, United States", "San Francisco, CA", "London, UK", "Spain"],
)
def test_an_offer_for_one_country_does_not_cover_a_job_in_another(location: str) -> None:
    assert _sponsors(GERMANY_ONLY, location) is None


@pytest.mark.parametrize(
    "location", ["Germany", "Berlin, Germany", "Berlin", "Germany or Spain", "", "Remote"]
)
def test_an_offer_for_one_country_stands_unless_the_job_is_clearly_elsewhere(location: str) -> None:
    assert _sponsors(GERMANY_ONLY, location) is True


def test_the_country_list_counts_as_the_job_location() -> None:
    assert _sponsors(GERMANY_ONLY, "Remote", ["United States"]) is None
    assert _sponsors(GERMANY_ONLY, "Remote", ["Germany", "Spain"]) is True


@pytest.mark.parametrize(
    ("description", "location", "expected"),
    [
        (
            "We sponsor visas for Germany, Austria and the Netherlands.",
            "Amsterdam, Netherlands",
            True,
        ),
        ("We sponsor visas for Germany, Austria and the Netherlands.", "Madrid, Spain", None),
        ("Visa sponsorship is available for the United States.", "Austin, TX", True),
        ("Visa sponsorship is available in the US.", "London, United Kingdom", None),
        ("We sponsor visas for this role.", "New York, United States", True),
        ("We sponsor visas for Software Engineers.", "New York, United States", True),
        # A second offer without a country covers every location.
        ("We sponsor visas to Germany. We sponsor visas.", "New York, United States", True),
        ("We do not sponsor visas to Germany.", "New York, United States", False),
    ],
)
def test_reads_the_countries_an_offer_names(
    description: str, location: str, expected: bool | None
) -> None:
    assert _sponsors(description, location) is expected


def test_a_source_provided_answer_is_kept() -> None:
    job = {
        "description": GERMANY_ONLY,
        "location": "New York, United States",
        "visa_sponsorship_available": True,
    }

    assert add_work_authorization_facts(job)["visa_sponsorship_available"] is True
