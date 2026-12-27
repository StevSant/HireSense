from __future__ import annotations

import logging
from typing import Any

from pydantic import ValidationError

from hiresense.interview.domain.pitch_answer_feedback import PitchAnswerFeedback
from hiresense.interview.domain.pitch_coach_error import PitchCoachError
from hiresense.interview.domain.pitch_coach_unavailable_error import PitchCoachUnavailableError
from hiresense.interview.domain.pitch_issue import PitchIssue
from hiresense.interview.domain.pitch_review import PitchReview
from hiresense.shared.kernel import extract_json
from hiresense.shared.kernel.prompt_boundary import PromptBoundary
from hiresense.shared.ports import LLMPort

logger = logging.getLogger(__name__)

# Conversational English. Only used to tell the speaker how long a script runs.
_WORDS_PER_MINUTE = 150
_TRANSCRIPT_CHAR_LIMIT = 12000
_ANSWER_CHAR_LIMIT = 4000

_SYSTEM_PROMPT = (
    "You are a startup founder who reviews short project videos from engineers you might "
    "hire. Be direct, specific and kind. Judge clarity, evidence of the speaker's own "
    "engineering judgment, and whether you would book a call. Do not reward feature tours "
    "or lists of technologies. "
    "Never invent facts, numbers, users or results: where the speaker should add one, write "
    "a [bracketed placeholder]. "
    f"{PromptBoundary.untrusted_content_instruction()} "
    "Return only valid JSON."
)


class PitchCoachService:
    """Reviews a project walkthrough and the answers that follow it."""

    def __init__(self, llm: LLMPort | None) -> None:
        self._llm = llm

    async def review(
        self, *, transcript: str, target_seconds: int, feedback_received: str | None = None
    ) -> PitchReview:
        words = len(transcript.split())
        parts = [
            "Review this project video transcript.",
            f"It runs about {_spoken_seconds(words)} seconds; the target is {target_seconds}.",
            PromptBoundary.untrusted_transcript_content(
                transcript, max_chars=_TRANSCRIPT_CHAR_LIMIT
            ),
        ]
        if feedback_received:
            parts += [
                "The company replied with this:",
                PromptBoundary.untrusted_email_content(
                    feedback_received, max_chars=_ANSWER_CHAR_LIMIT
                ),
            ]
        parts.append(
            "Return JSON with:\n"
            '- "first_impression": one sentence, what you would think after watching\n'
            '- "strengths": up to 3 strings\n'
            '- "issues": up to 5 of {"quote", "problem", "fix"}, most damaging first; '
            '"quote" must be copied exactly from the transcript\n'
            '- "missing": what you still needed to hear, up to 4 strings\n'
            '- "suggested_script": a rewrite in the speaker\'s own plain voice, at most '
            f"{target_seconds * _WORDS_PER_MINUTE // 60} words: the problem, one demo path, "
            "one hard technical problem and how it was solved, one trade-off\n"
            '- "likely_questions": 5 follow-up questions you would ask on a call'
        )
        data = await self._ask("\n\n".join(parts))
        try:
            return PitchReview(
                word_count=words,
                estimated_seconds=_spoken_seconds(words),
                target_seconds=target_seconds,
                first_impression=data["first_impression"],
                strengths=data.get("strengths") or [],
                issues=_grounded_issues(data.get("issues") or [], transcript),
                missing=data.get("missing") or [],
                suggested_script=data.get("suggested_script") or "",
                likely_questions=data.get("likely_questions") or [],
            )
        except (KeyError, TypeError, ValidationError) as exc:
            raise PitchCoachError("pitch review was not usable") from exc

    async def review_answer(
        self, *, question: str, answer: str, transcript: str | None = None
    ) -> PitchAnswerFeedback:
        parts = [f"You asked the candidate: {question}", "They answered:"]
        parts.append(
            PromptBoundary.untrusted_transcript_content(answer, max_chars=_ANSWER_CHAR_LIMIT)
        )
        if transcript:
            parts += [
                "Their earlier project video, for context:",
                PromptBoundary.untrusted_transcript_content(
                    transcript, max_chars=_TRANSCRIPT_CHAR_LIMIT
                ),
            ]
        parts.append(
            'Return JSON with "verdict" (one sentence), "what_worked" (up to 3 strings), '
            '"what_to_change" (up to 3 strings, each a concrete edit) and '
            '"follow_up_question" (what you would ask next).'
        )
        data = await self._ask("\n\n".join(parts))
        try:
            return PitchAnswerFeedback.model_validate(data)
        except ValidationError as exc:
            raise PitchCoachError("answer feedback was not usable") from exc

    async def _ask(self, prompt: str) -> dict[str, Any]:
        if self._llm is None:
            raise PitchCoachUnavailableError("no LLM configured")
        data = extract_json(await self._llm.complete(prompt, system=_SYSTEM_PROMPT))
        if not isinstance(data, dict):
            logger.warning("Pitch coach: unparseable LLM response")
            raise PitchCoachError("the model reply was not valid JSON")
        return data


def _spoken_seconds(words: int) -> int:
    return round(words * 60 / _WORDS_PER_MINUTE)


def _grounded_issues(raw: list[dict[str, Any]], transcript: str) -> list[PitchIssue]:
    """Keep only criticism of something the speaker really said."""
    spoken = _normalized(transcript)
    issues = [PitchIssue.model_validate(item) for item in raw]
    return [i for i in issues if (quote := _normalized(i.quote)) and quote in spoken]


def _normalized(text: str) -> str:
    return " ".join(text.replace("\u2019", "'").strip(" \"'.\u2026").lower().split())
