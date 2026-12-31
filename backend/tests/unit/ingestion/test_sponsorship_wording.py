import pytest

from hiresense.ingestion.domain.work_authorization_facts import extract_work_authorization_facts


def _sponsors(text: str) -> bool | None:
    return extract_work_authorization_facts(text).visa_sponsorship_available


@pytest.mark.parametrize(
    "text",
    [
        "We are not currently able to offer visa sponsorship.",
        "We are no longer able to provide visa sponsorship.",
        "We aren't able to offer visa sponsorship",
        "We do not currently have visa sponsorship available for this role.",
        "At this time, we do not have visa sponsorship available.",
        "Visa sponsorship available: No",
        "Sponsorship available? No",
        "Is visa sponsorship available? No.",
        "Visa sponsorship is available: no",
        "This position is not eligible for visa sponsorship.",
        "We don't offer any visa sponsorship.",
        "We will not be sponsoring visas.",
        "We are unable to offer employment visa sponsorship.",
        "Visa sponsorship is not provided.",
        "Visa sponsorship: not available",
        "We are not able to provide immigration or visa sponsorship.",
        "Must be authorized to work in the U.S. without sponsorship.",
    ],
)
def test_refusals(text: str) -> None:
    assert _sponsors(text) is False


@pytest.mark.parametrize(
    "text",
    [
        "Visa sponsorship: Yes",
        "Is visa sponsorship available? Yes",
        "<ul><li>No travel</li><li>Visa sponsorship available</li></ul>",
        "No travel\nVisa sponsorship available",
        "Don't worry, we offer visa sponsorship.",
        "Visa sponsorship is available, but relocation is not.",
        "If we make you an offer, we can sponsor visas.",
    ],
)
def test_offers(text: str) -> None:
    assert _sponsors(text) is True


@pytest.mark.parametrize(
    "text",
    [
        "If visa sponsorship is available for this role it will be noted.",
        "We are not, at this time, able to offer visa sponsorship.",
        "We cannot guarantee visa sponsorship.",
        "Not sure if you need visa sponsorship?",
        "Benefits include but are not limited to visa sponsorship advice.",
    ],
)
def test_unclear_wording_is_never_read_as_an_offer(text: str) -> None:
    assert _sponsors(text) is not True
