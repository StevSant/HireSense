import pytest

from hiresense.submission.domain import (
    AgentContext,
    AnswerSource,
    EscalateAction,
    FieldAnswer,
    FillFieldsAction,
    FormAgentService,
    FormField,
    PageObservation,
    SubmitAction,
    UploadFileAction,
)


class _Answerer:
    def __init__(self, answers=None):
        self.answers = answers or []
        self.calls = []

    async def answer(self, *, fields, **_grounding):
        self.calls.append([f.selector for f in fields])
        return self.answers


def _ctx(**kw):
    base = dict(
        prefill={},
        claim_texts=[],
        screening_answers=[],
        job_text="",
        needs_cv_upload=False,
        needs_letter_upload=False,
    )
    base.update(kw)
    return AgentContext(**base)


def _obs(fields, **kw):
    return PageObservation(url="https://x.test/apply", title="Apply", fields=fields, **kw)


def _svc(answerer=None, threshold=0.75, dry_run=True):
    return FormAgentService(
        answerer or _Answerer(), confidence_threshold=threshold, dry_run=dry_run
    )


async def test_captcha_escalates_before_anything_else():
    answerer = _Answerer()
    obs = _obs(
        [FormField(selector="#a", label="Email", field_type="text", required=True)],
        captcha_detected=True,
    )
    action = await _svc(answerer).next_action(
        observation=obs, context=_ctx(prefill={"email": "a@b.c"})
    )
    assert isinstance(action, EscalateAction)
    assert "captcha" in action.reason.lower()
    assert answerer.calls == []


async def test_deterministic_fields_never_reach_the_llm():
    answerer = _Answerer()
    obs = _obs(
        [
            FormField(selector="#e", label="Email", field_type="text", required=True),
            FormField(selector="#p", label="Phone", field_type="text", required=True),
        ]
    )
    action = await _svc(answerer).next_action(
        observation=obs, context=_ctx(prefill={"email": "a@b.c", "phone": "+34600"})
    )
    assert isinstance(action, FillFieldsAction)
    assert {f.canonical_key for f in action.fills} == {"email", "phone"}
    assert all(f.source is AnswerSource.DETERMINISTIC_MAP for f in action.fills)
    assert all(f.confidence == 1.0 for f in action.fills)
    assert answerer.calls == []


async def test_only_residual_required_fields_go_to_the_llm():
    answerer = _Answerer(
        [
            FieldAnswer(
                selector="#w",
                canonical_key=None,
                value="Because I like it.",
                confidence=0.8,
                source=AnswerSource.LLM,
            )
        ]
    )
    obs = _obs(
        [
            FormField(
                selector="#e",
                label="Email",
                field_type="text",
                required=True,
                current_value="a@b.c",
            ),
            FormField(
                selector="#w",
                label="Why do you want this role?",
                field_type="textarea",
                required=True,
            ),
            FormField(
                selector="#o",
                label="How did you hear about us?",
                field_type="text",
                required=False,
            ),
        ]
    )
    await _svc(answerer).next_action(observation=obs, context=_ctx(prefill={"email": "a@b.c"}))
    assert answerer.calls == [["#w"]]


async def test_low_confidence_escalates_naming_the_field():
    answerer = _Answerer(
        [
            FieldAnswer(
                selector="#s",
                canonical_key="desired_salary",
                value="90000",
                confidence=0.2,
                source=AnswerSource.LLM,
            )
        ]
    )
    obs = _obs([FormField(selector="#s", label="Desired salary", field_type="text", required=True)])
    action = await _svc(answerer).next_action(observation=obs, context=_ctx())
    assert isinstance(action, EscalateAction)
    assert action.fields == ["#s"]


async def test_ungrounded_answer_is_demoted_and_escalates():
    """The grounding rule and the confidence gate compose: an invented number
    is zeroed by grounding, which the gate then turns into an escalation even
    though the model reported high confidence.

    The label deliberately does not match the canonical field map, so the
    question reaches the model rather than being answered from the profile.
    """
    answerer = _Answerer(
        [
            FieldAnswer(
                selector="#y",
                canonical_key="years_of_experience",
                value="12",
                confidence=0.99,
                source=AnswerSource.LLM,
            )
        ]
    )
    obs = _obs(
        [
            FormField(
                selector="#y",
                label="How many years have you shipped Rust to production?",
                field_type="text",
                required=True,
            )
        ]
    )
    action = await _svc(answerer).next_action(observation=obs, context=_ctx())
    assert isinstance(action, EscalateAction)
    assert action.fields == ["#y"]


async def test_all_filled_and_confident_submits():
    obs = _obs(
        [
            FormField(
                selector="#e",
                label="Email",
                field_type="text",
                required=True,
                current_value="a@b.c",
            ),
            FormField(selector="#sub", label="Submit Application", field_type="submit"),
        ]
    )
    action = await _svc().next_action(observation=obs, context=_ctx(prefill={"email": "a@b.c"}))
    assert isinstance(action, SubmitAction)
    assert action.selector == "#sub"
    assert action.dry_run is True


async def test_live_mode_marks_submit_not_dry_run():
    obs = _obs(
        [
            FormField(
                selector="#e",
                label="Email",
                field_type="text",
                required=True,
                current_value="a@b.c",
            ),
            FormField(selector="#sub", label="Submit Application", field_type="submit"),
        ]
    )
    action = await _svc(dry_run=False).next_action(
        observation=obs, context=_ctx(prefill={"email": "a@b.c"})
    )
    assert isinstance(action, SubmitAction)
    assert action.dry_run is False


async def test_resume_file_input_requests_cv_upload():
    obs = _obs([FormField(selector="#cv", label="Resume/CV", field_type="file", required=True)])
    action = await _svc().next_action(observation=obs, context=_ctx(needs_cv_upload=True))
    assert isinstance(action, UploadFileAction)
    assert action.artifact == "cv"
    assert action.selector == "#cv"


async def test_cover_letter_file_input_requests_letter_upload():
    obs = _obs([FormField(selector="#cl", label="Cover Letter", field_type="file", required=False)])
    action = await _svc().next_action(observation=obs, context=_ctx(needs_letter_upload=True))
    assert isinstance(action, UploadFileAction)
    assert action.artifact == "cover_letter"


async def test_no_submit_control_escalates_rather_than_guessing():
    obs = _obs(
        [
            FormField(
                selector="#e",
                label="Email",
                field_type="text",
                required=True,
                current_value="a@b.c",
            )
        ]
    )
    action = await _svc().next_action(observation=obs, context=_ctx(prefill={"email": "a@b.c"}))
    assert isinstance(action, EscalateAction)
    assert "submit" in action.reason.lower()


async def test_llm_returning_nothing_for_a_required_field_escalates():
    answerer = _Answerer([])
    obs = _obs(
        [
            FormField(
                selector="#w", label="Why do you want this?", field_type="textarea", required=True
            )
        ]
    )
    action = await _svc(answerer).next_action(observation=obs, context=_ctx())
    assert isinstance(action, EscalateAction)
    assert action.fields == ["#w"]


async def test_page_with_no_form_at_all_says_so():
    """A closed posting commonly 302s to the company careers index, which has no
    inputs. Reporting 'every field is filled' about a page with no fields sends
    the reader hunting for a bug that does not exist."""
    obs = _obs([])
    action = await _svc().next_action(observation=obs, context=_ctx())
    assert isinstance(action, EscalateAction)
    assert "no form fields were detected" in action.reason.lower()
    assert "https://x.test/apply" in action.reason


async def test_filled_form_missing_only_a_submit_control_keeps_the_old_message():
    obs = _obs(
        [
            FormField(
                selector="#e",
                label="Email",
                field_type="text",
                required=True,
                current_value="a@b.c",
            )
        ]
    )
    action = await _svc().next_action(observation=obs, context=_ctx(prefill={"email": "a@b.c"}))
    assert isinstance(action, EscalateAction)
    assert "no submit control" in action.reason.lower()


async def test_page_with_only_a_submit_button_is_treated_as_formless():
    """No value-bearing field exists, so there is nothing the agent failed to
    fill. Pinned because the branch condition looks at non-submit fields only."""
    obs = _obs([FormField(selector="#go", label="Submit Application", field_type="submit")])
    action = await _svc().next_action(observation=obs, context=_ctx())
    assert isinstance(action, SubmitAction)


async def test_page_with_only_a_non_submit_button_reports_no_fields():
    obs = _obs([FormField(selector="#x", label="Share this job", field_type="button")])
    action = await _svc().next_action(observation=obs, context=_ctx())
    assert isinstance(action, EscalateAction)
    assert "no form fields were detected" in action.reason.lower()


def _control(label, field_type="button", selector=None):
    return FormField(selector=selector or f"#{label}", label=label, field_type=field_type)


@pytest.mark.parametrize("decoy", ["Apply", "Apply with LinkedIn"])
async def test_submit_prefers_the_final_button_over_an_earlier_apply(decoy):
    """Greenhouse's top "Apply" only scrolls; Lever's leaves for LinkedIn."""
    obs = _obs([_control(decoy), _control("Submit application", "submit", "#final")])
    action = await _svc().next_action(observation=obs, context=_ctx())
    assert isinstance(action, SubmitAction)
    assert action.selector == "#final"


async def test_accented_cv_label_requests_the_upload():
    obs = _obs([FormField(selector="#cv", label="Currículum*", field_type="file", required=True)])
    action = await _svc().next_action(observation=obs, context=_ctx(needs_cv_upload=True))
    assert isinstance(action, UploadFileAction)
    assert action.artifact == "cv"


async def test_never_submits_with_a_required_file_missing():
    obs = _obs(
        [
            FormField(selector="#t", label="Transcript", field_type="file", required=True),
            _control("Submit application", "submit"),
        ]
    )
    action = await _svc().next_action(observation=obs, context=_ctx(needs_cv_upload=True))
    assert isinstance(action, EscalateAction)
    assert "Transcript" in action.reason
    assert action.fields == ["#t"]


async def test_a_yes_no_answer_is_never_typed_into_a_text_field():
    """It typed "True" as the address the candidate would work from."""
    obs = _obs(
        [
            FormField(
                selector="#address",
                label='Address you plan to work from? If you would relocate, type "relocating".',
                field_type="text",
            ),
            _control("Submit application", "submit"),
        ]
    )
    action = await _svc().next_action(
        observation=obs, context=_ctx(prefill={"willing_to_relocate": True})
    )
    assert isinstance(action, SubmitAction)


@pytest.mark.parametrize("field_type", ["select", "combobox", "checkbox", "radio"])
async def test_a_required_choice_goes_to_a_human_after_the_rest_is_filled(field_type):
    choice = FormField(
        selector="#visa", label="Visa sponsorship?", field_type=field_type, required=True
    )
    email = FormField(selector="#e", label="Email", field_type="text", required=True)
    ctx = _ctx(prefill={"email": "a@b.com", "requires_visa_sponsorship": True})

    first = await _svc().next_action(observation=_obs([choice, email]), context=ctx)
    assert isinstance(first, FillFieldsAction)
    assert [f.selector for f in first.fills] == ["#e"]

    filled = email.model_copy(update={"current_value": "a@b.com"})
    obs = _obs([choice, filled, _control("Submit application", "submit")])
    second = await _svc().next_action(observation=obs, context=ctx)
    assert isinstance(second, EscalateAction)
    assert second.fields == []
    assert "Visa sponsorship?" in second.reason


def _visa(**kw):
    base = dict(
        selector="#visa",
        label="Do you require visa sponsorship?",
        field_type="combobox",
        required=True,
        options=["Yes", "No"],
    )
    return FormField(**{**base, **kw})


def _choice(**kw):
    base = dict(
        selector="#visa",
        value="Yes",
        confidence=0.95,
        source=AnswerSource.LLM,
        evidence="requires_visa_sponsorship",
    )
    return FieldAnswer(**{**base, **kw})


async def test_a_supported_dropdown_answer_is_chosen():
    svc = _svc(_Answerer([_choice()]))
    action = await svc.next_action(
        observation=_obs([_visa()]), context=_ctx(prefill={"requires_visa_sponsorship": True})
    )
    assert isinstance(action, FillFieldsAction)
    assert [(f.selector, f.value) for f in action.fills] == [("#visa", "Yes")]


@pytest.mark.parametrize(
    "answer",
    [
        _choice(value="Maybe"),
        _choice(evidence=None),
        _choice(evidence="willing_to_relocate"),
        _choice(evidence="email"),
        _choice(evidence="a sentence the candidate never wrote"),
        _choice(value="No"),
    ],
    ids=[
        "not-an-option",
        "no-evidence",
        "unknown-key",
        "contact-detail",
        "quote",
        "contradicts-the-profile",
    ],
)
async def test_an_unsupported_dropdown_answer_goes_to_a_human(answer):
    action = await _svc(_Answerer([answer])).next_action(
        observation=_obs([_visa()]),
        context=_ctx(prefill={"requires_visa_sponsorship": True, "email": "a@b.c"}),
    )
    assert isinstance(action, EscalateAction)
    assert action.fields == ["#visa"]
    assert action.drafts == {}


@pytest.mark.parametrize(
    "kw",
    [
        dict(label="Agreement to Arbitrate", options=["I agree"]),
        dict(label="Please choose", options=["I acknowledge the privacy policy"]),
        dict(label="Gender", options=["Female", "Male"]),
        dict(label="Género", options=["Femenino", "Masculino"]),
        dict(label="Are you Hispanic/Latino?"),
        dict(label="Country", options=[]),
        dict(label="Code of Conduct", options=["I accept"]),
        dict(label="How do you identify?", options=["Man", "Woman"]),
        dict(label="Type your name to certify this", field_type="text", options=[]),
    ],
)
async def test_agreements_and_demographics_are_never_answered(kw):
    answerer = _Answerer([_choice()])
    action = await _svc(answerer).next_action(
        observation=_obs([_visa(**kw), _control("Submit application", "submit")]),
        context=_ctx(prefill={"requires_visa_sponsorship": True}),
    )
    assert isinstance(action, EscalateAction)
    assert kw["label"] in action.reason
    assert answerer.calls == []


async def test_an_unsure_answer_is_kept_as_a_draft():
    essay = FormField(selector="#why", label="Why us?", field_type="textarea", required=True)
    draft = _choice(selector="#why", value="Because of the mission.", confidence=0.5)
    action = await _svc(_Answerer([draft])).next_action(observation=_obs([essay]), context=_ctx())
    assert isinstance(action, EscalateAction)
    assert action.drafts == {"#why": "Because of the mission."}


async def test_answers_can_rest_on_the_cv():
    years = FormField(selector="#y", label="Python since?", field_type="text", required=True)
    answer = _choice(selector="#y", value="Since 2023", evidence=None)
    svc = _svc(_Answerer([answer]))
    without = await svc.next_action(observation=_obs([years]), context=_ctx())
    assert isinstance(without, EscalateAction)
    with_cv = await svc.next_action(
        observation=_obs([years]), context=_ctx(cv_text="Python developer since 2023.")
    )
    assert isinstance(with_cv, FillFieldsAction)


async def test_an_answer_the_candidate_gave_before_counts_as_evidence():
    """Otherwise the same question came back from the review queue forever."""
    salary = FormField(selector="#s", label="Salary?", field_type="text", required=True)
    answer = _choice(selector="#s", value="70000 EUR", evidence=None)
    action = await _svc(_Answerer([answer])).next_action(
        observation=_obs([salary]), context=_ctx(screening_answers=[("Salary?", "70000 EUR")])
    )
    assert isinstance(action, FillFieldsAction)


async def test_a_choice_the_candidate_made_in_the_review_queue_is_reused():
    answerer = _Answerer()
    action = await _svc(answerer).next_action(
        observation=_obs([_visa()]),
        context=_ctx(screening_answers=[("Do you require  visa sponsorship?", "No")]),
    )
    assert isinstance(action, FillFieldsAction)
    assert [f.value for f in action.fills] == ["No"]
    assert answerer.calls == []


async def test_an_answer_about_one_employer_is_never_reused_for_another():
    worked_here = _visa(label="Have you ever worked for this company?")
    action = await _svc().next_action(
        observation=_obs([worked_here]),
        context=_ctx(screening_answers=[("Have you ever worked for this company?", "No")]),
    )
    assert isinstance(action, EscalateAction)
    assert action.fields == []
    assert "worked for this company" in action.reason


async def test_agreements_still_stop_a_form_whose_other_answers_are_known():
    agreement = _visa(selector="#agree", label="Agreement to Arbitrate", options=["I agree"])
    action = await _svc(_Answerer([_choice()])).next_action(
        observation=_obs([_visa(), agreement]),
        context=_ctx(prefill={"requires_visa_sponsorship": True}),
    )
    assert isinstance(action, EscalateAction)
    assert "Arbitrate" in action.reason


@pytest.mark.parametrize(
    ("value", "grounded"),
    [("7", False), ("2017", False), ("no", False), ("Since 2017", True)],
)
async def test_the_cv_does_not_support_a_lone_number_or_yes_no(value, grounded):
    field = FormField(selector="#k", label="Kubernetes?", field_type="text", required=True)
    action = await _svc(_Answerer([_choice(selector="#k", value=value)])).next_action(
        observation=_obs([field]), context=_ctx(cv_text="Node developer since 2017")
    )
    assert isinstance(action, FillFieldsAction) is grounded
