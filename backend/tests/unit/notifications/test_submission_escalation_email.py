import uuid

from hiresense.notifications.domain import render_submission_escalation_email
from hiresense.submission.domain import SUBMIT_CLICKED_KEY, SUBMIT_INTENT_KEY, SubmissionAttempt


class _Attempt:
    def __init__(self, job_id, reason):
        self.job_id = job_id
        self.escalation_reason = reason


def test_singular_subject_reads_correctly():
    subject, _ = render_submission_escalation_email([_Attempt("j1", "Desired salary")])
    assert subject == "HireSense: 1 application needs your answer before applying"


def test_plural_subject_reads_correctly():
    subject, _ = render_submission_escalation_email(
        [_Attempt("j1", "Desired salary"), _Attempt("j2", "Start date")]
    )
    assert subject == "HireSense: 2 applications need your answer before applying"


def test_body_names_each_job_and_reason():
    _, body = render_submission_escalation_email(
        [_Attempt("greenhouse:123", "Needs a human answer: Desired salary")]
    )
    assert "greenhouse:123" in body
    assert "Desired salary" in body


def test_body_explains_that_answers_are_remembered():
    _, body = render_submission_escalation_email([_Attempt("j1", "x")])
    assert "will not be asked again" in body


def test_long_lists_are_truncated_with_a_remainder_line():
    attempts = [_Attempt(f"job-{i}", "reason") for i in range(13)]
    _, body = render_submission_escalation_email(attempts)
    assert "job-9" in body
    assert "job-10" not in body
    assert "and 3 more" in body


def test_missing_reason_falls_back_to_a_readable_default():
    _, body = render_submission_escalation_email([_Attempt("j1", None)])
    assert "needs review" in body


# --- #275: post-click escalations get different copy -------------------------


class _Clicked(_Attempt):
    may_have_been_submitted = True


def test_pre_click_body_says_nothing_goes_out_until_reviewed():
    _, body = render_submission_escalation_email([_Attempt("j1", "Desired salary")])
    assert "Nothing goes out until you look" in body
    assert "MAY already have been submitted" not in body


def test_post_click_escalation_warns_it_may_already_be_submitted():
    subject, body = render_submission_escalation_email(
        [_Clicked("greenhouse:9", "Submit was clicked but the form did not leave the page")]
    )
    assert subject == "HireSense: 1 application needs your attention"
    assert "MAY already have been submitted" in body
    assert "Check the employer's site" in body
    assert "greenhouse:9" in body
    # Nothing was asked, so nothing is saved to the profile, and nothing claims
    # the application is still held back.
    assert "saved to your" not in body
    assert "Nothing goes out" not in body


def test_mixed_batch_uses_a_neutral_subject_and_both_sections():
    subject, body = render_submission_escalation_email(
        [_Attempt("j1", "Desired salary"), _Clicked("j2", "Runner lost after submit")]
    )
    assert subject == "HireSense: 2 applications need your attention"
    clicked_at = body.index("MAY already have been submitted")
    paused_at = body.index("Nothing goes out until you look")
    # The urgent section comes first; the answer footer follows only the
    # paused section.
    assert clicked_at < body.index("- j2:") < paused_at < body.index("- j1:")
    assert body.index("saved to your profile") > paused_at


def test_the_listing_cap_spans_both_sections():
    attempts = [_Clicked(f"sent-{i}", "r") for i in range(8)] + [
        _Attempt(f"paused-{i}", "r") for i in range(5)
    ]
    _, body = render_submission_escalation_email(attempts)
    assert "sent-7" in body
    assert "paused-1" in body
    assert "paused-2" not in body
    assert "and 3 more" in body


def _real_attempt(evidence):
    return SubmissionAttempt(
        application_id=uuid.uuid4(),
        job_id="j",
        channel="ats_form",
        target_url="https://x.test",
        evidence=evidence,
    )


def test_submission_attempt_reports_whether_it_may_have_been_submitted():
    assert _real_attempt({}).may_have_been_submitted is False
    assert _real_attempt({SUBMIT_CLICKED_KEY: True}).may_have_been_submitted is True
    checkpointed = _real_attempt({SUBMIT_INTENT_KEY: "2026-11-30T10:00:00+00:00"})
    assert checkpointed.may_have_been_submitted is True


def test_a_real_checkpointed_attempt_gets_the_post_click_copy():
    subject, body = render_submission_escalation_email(
        [_real_attempt({SUBMIT_INTENT_KEY: "2026-11-30T10:00:00+00:00"})]
    )
    assert "before applying" not in subject
    assert "MAY already have been submitted" in body
