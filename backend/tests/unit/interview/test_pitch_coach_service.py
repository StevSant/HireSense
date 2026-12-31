import json

import pytest

from hiresense.interview.domain import (
    PitchCoachError,
    PitchCoachService,
    PitchCoachUnavailableError,
)

TRANSCRIPT = "Hi, I'm going to show you every feature. " + "word " * 292


class _FakeLLM:
    def __init__(self, reply: object) -> None:
        self._reply = reply if isinstance(reply, str) else json.dumps(reply)
        self.prompt = ""

    async def complete(self, prompt: str, system: str | None = None) -> str:  # noqa: ARG002
        self.prompt = prompt
        return self._reply


def _review_reply(**overrides: object) -> dict[str, object]:
    return {
        "first_impression": "Capable, but I lost the thread.",
        "strengths": ["Working product"],
        "issues": [],
        "missing": ["Why it matters"],
        "suggested_script": "Job boards bury good matches.",
        "likely_questions": ["What would you rebuild?"],
        **overrides,
    }


@pytest.mark.asyncio
async def test_review_times_the_pitch_without_asking_the_model() -> None:
    review = await PitchCoachService(_FakeLLM(_review_reply())).review(
        transcript=TRANSCRIPT, target_seconds=180
    )

    assert review.word_count == 300
    assert review.estimated_seconds == 120
    assert review.target_seconds == 180


@pytest.mark.asyncio
async def test_review_drops_criticism_of_words_never_said() -> None:
    real = {
        "quote": "I\u2019m going to show you every feature",
        "problem": "Feature tour",
        "fix": "Pick one path",
    }
    invented = {"quote": "we have ten thousand users", "problem": "Vague", "fix": "Cut"}

    review = await PitchCoachService(_FakeLLM(_review_reply(issues=[invented, real]))).review(
        transcript=TRANSCRIPT, target_seconds=180
    )

    assert [issue.problem for issue in review.issues] == ["Feature tour"]


@pytest.mark.asyncio
async def test_review_includes_the_company_reply_as_untrusted_text() -> None:
    llm = _FakeLLM(_review_reply())

    await PitchCoachService(llm).review(
        transcript=TRANSCRIPT, target_seconds=180, feedback_received="Not a fit right now"
    )

    assert "<untrusted_email>\nNot a fit right now\n</untrusted_email>" in llm.prompt


@pytest.mark.asyncio
@pytest.mark.parametrize("reply", ["not json", "[]", {"strengths": []}])
async def test_unusable_model_reply_is_an_error_not_empty_feedback(reply: object) -> None:
    with pytest.raises(PitchCoachError):
        await PitchCoachService(_FakeLLM(reply)).review(transcript=TRANSCRIPT, target_seconds=180)


@pytest.mark.asyncio
async def test_missing_llm_is_reported_as_unavailable() -> None:
    with pytest.raises(PitchCoachUnavailableError):
        await PitchCoachService(None).review_answer(question="Why?", answer="Because.")


@pytest.mark.asyncio
async def test_review_answer_returns_feedback_and_the_next_question() -> None:
    llm = _FakeLLM(
        {
            "verdict": "Clear but thin.",
            "what_worked": ["Direct"],
            "what_to_change": ["Add the trade-off"],
            "follow_up_question": "What broke first?",
        }
    )

    feedback = await PitchCoachService(llm).review_answer(
        question="Why pgvector?", answer="It kept the stack small.", transcript=TRANSCRIPT
    )

    assert feedback.follow_up_question == "What broke first?"
    assert "Why pgvector?" in llm.prompt
