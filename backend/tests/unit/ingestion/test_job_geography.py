import pytest

from hiresense.ingestion.domain.job_geography import (
    is_us_location,
    names_latin_america,
    names_no_place,
)


@pytest.mark.parametrize(
    "location",
    [
        "Toronto, CA",
        "Vancouver, BC, CA",
        "Berlin, DE",
        "Bangalore, IN",
        "Bogotá, CO",
        "Buenos Aires, AR",
        "Tel Aviv, IL",
        "Casablanca, MA",
        "Jakarta, ID",
    ],
)
def test_country_codes_are_not_us_states(location: str) -> None:
    assert not is_us_location(location)


@pytest.mark.parametrize(
    "location",
    [
        "Boston",
        "Austin, Texas",
        "Remote - California",
        "San Mateo, CA",
        "Denver, CO",
        "Toronto, CA; San Francisco, CA",
    ],
)
def test_ordinary_us_locations(location: str) -> None:
    assert is_us_location(location)


def test_a_listed_country_outranks_the_text() -> None:
    assert not is_us_location("Springfield, IN", ["India"])
    assert is_us_location("Remote", ["United States of America"])


@pytest.mark.parametrize(
    "location",
    [
        "Anywhere in the US",
        "Anywhere in Europe",
        "Remote - global (US only)",
        "Remote / Global team, based in Germany",
    ],
)
def test_restricted_remote_is_not_worldwide(location: str) -> None:
    assert not names_no_place(location)


def test_anywhere_in_the_world_is_worldwide() -> None:
    assert names_no_place("Anywhere in the world")


def test_region_with_a_country_lock_is_not_open_to_latin_america() -> None:
    assert not names_latin_america("Remote - Americas (US only)")
    assert names_latin_america("Remote (LATAM only)")
