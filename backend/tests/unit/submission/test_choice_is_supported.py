import pytest

from hiresense.submission.domain import choice_is_supported

_PROFILE = {
    "requires_visa_sponsorship": True,
    "willing_to_relocate": True,
    "location": "Manta, Ecuador",
    "years_of_experience": 1,
}


@pytest.mark.parametrize(
    ("label", "option", "key", "expected"),
    [
        ("Will you require visa sponsorship?", "Yes", "requires_visa_sponsorship", True),
        ("Will you require visa sponsorship?", "No", "requires_visa_sponsorship", False),
        ("Can you work without sponsorship?", "Yes", "requires_visa_sponsorship", False),
        (
            "Are you authorized to work, or do you need sponsorship?",
            "Yes",
            "requires_visa_sponsorship",
            False,
        ),
        (
            "Will you need sponsorship to keep work authorization?",
            "Yes, I will",
            "requires_visa_sponsorship",
            True,
        ),
        ("Are you open to relocation?", "Yes", "willing_to_relocate", True),
        ("Do you require relocation assistance?", "Yes", "willing_to_relocate", False),
        ("Have you held a security clearance?", "Yes", "willing_to_relocate", False),
        ("Country", "Ecuador", "location", True),
        ("Country", "Peru", "location", False),
        ("Are you based in Peru?", "Yes", "location", False),
        ("Years of experience", "Less than 1 year", "years_of_experience", False),
    ],
)
def test_a_profile_value_supports_only_the_option_it_agrees_with(label, option, key, expected):
    assert choice_is_supported(label, option, key, _PROFILE) is expected
