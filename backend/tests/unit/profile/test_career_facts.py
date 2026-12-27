from hiresense.profile.domain import ApplyProfile, CareerLevel, render_career_facts


def test_renders_only_the_facts_the_user_declared():
    profile = ApplyProfile(
        career_level=CareerLevel.JUNIOR,
        years_of_experience=1,
        expected_graduation="September 2027",
    )

    assert render_career_facts(profile) == (
        "Career level: junior\nYears of paid experience: 1\nExpected graduation: September 2027"
    )


def test_is_empty_when_nothing_is_declared():
    assert render_career_facts(None) == ""
    assert render_career_facts(ApplyProfile()) == ""


def test_zero_years_is_a_declared_fact():
    assert render_career_facts(ApplyProfile(years_of_experience=0)) == "Years of paid experience: 0"


def test_never_leaks_salary_or_visa_answers_into_scoring():
    profile = ApplyProfile(desired_salary="$120k", work_authorization="none")

    assert render_career_facts(profile) == ""
