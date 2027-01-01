from __future__ import annotations

import logging
import unicodedata

from hiresense.applications.domain import match_canonical_key
from hiresense.submission.domain.agent_action import (
    AgentAction,
    EscalateAction,
    FillFieldsAction,
    SubmitAction,
    UploadFileAction,
)
from hiresense.submission.domain.agent_context import AgentContext
from hiresense.submission.domain.answer_source import AnswerSource
from hiresense.submission.domain.choice_needs_candidate import choice_needs_candidate
from hiresense.submission.domain.field_answer import FieldAnswer
from hiresense.submission.domain.form_field import FormField
from hiresense.submission.domain.grounding import enforce_grounding
from hiresense.submission.domain.is_about_this_job import is_about_this_job
from hiresense.submission.domain.page_observation import PageObservation
from hiresense.submission.domain.ports.form_answer_port import FormAnswerPort

logger = logging.getLogger(__name__)

# Label fragments that identify the two document uploads every ATS asks for.
_CV_LABEL_HINTS = ("resume", "cv", "curriculum")
_LETTER_LABEL_HINTS = ("cover letter", "covering letter", "carta")

# Field types that carry a submit control rather than a value.
_SUBMIT_TYPES = frozenset({"submit", "button"})
# Fields answered by choosing, not typing. The runner can pick from a dropdown;
# a required checkbox is nearly always an agreement, and radio buttons are seen
# one by one without their question, so those two go to a human.
_CHOICE_TYPES = frozenset({"select", "combobox", "checkbox", "radio"})
_DROPDOWN_TYPES = frozenset({"select", "combobox"})
# Longer saved answers are prose, which may name another employer.
_MAX_REUSED_CHARS = 120
_SUBMIT_LABEL_HINTS = ("submit", "apply", "send application", "enviar", "postular")


# Labels that can only be the final submit, unlike "Apply", which Greenhouse also
# puts on a button that merely scrolls to the form, and Lever on "Apply with LinkedIn".
_FINAL_SUBMIT_HINTS = ("submit", "send application", "enviar")


def _fold(text: str) -> str:
    """Lowercase without accents, so "Currículum" matches "curriculum"."""
    decomposed = unicodedata.normalize("NFKD", text.casefold())
    return "".join(char for char in decomposed if not unicodedata.combining(char))


def _is_cv_input(field: FormField) -> bool:
    label = _fold(field.label)
    return field.field_type == "file" and any(h in label for h in _CV_LABEL_HINTS)


def _is_letter_input(field: FormField) -> bool:
    label = field.label.casefold()
    return field.field_type == "file" and any(h in label for h in _LETTER_LABEL_HINTS)


def _find_submit(observation: PageObservation) -> FormField | None:
    candidates = [
        field
        for field in observation.fields
        if field.field_type in _SUBMIT_TYPES
        and any(hint in field.label.casefold() for hint in _SUBMIT_LABEL_HINTS)
    ]
    for field in candidates:
        if any(hint in field.label.casefold() for hint in _FINAL_SUBMIT_HINTS):
            return field
    return candidates[0] if candidates else None


def _is_choosable(field: FormField) -> bool:
    return (
        field.field_type in _DROPDOWN_TYPES
        and bool(field.options)
        and not choice_needs_candidate(field.label, field.options)
    )


def _approved_answer(field: FormField, context: AgentContext) -> FieldAnswer | None:
    """The candidate's own earlier answer to this exact question, if it still fits.

    Long answers are left to the answerer to adapt, and a question about one
    employer is never answered with what was said to another.
    """
    question = " ".join(field.label.split()).casefold()
    if not question or is_about_this_job(field.label):
        return None
    for asked, reply in context.screening_answers:
        if " ".join(asked.split()).casefold() != question:
            continue
        if field.field_type in _DROPDOWN_TYPES:
            fits = reply in field.options
        else:
            fits = len(reply) <= _MAX_REUSED_CHARS
        if fits:
            return FieldAnswer(
                selector=field.selector,
                value=reply,
                confidence=1.0,
                source=AnswerSource.PROFILE,
                rationale="the candidate answered this question before",
            )
    return None


def _by_hand_reason(fields: list[FormField]) -> str:
    labels = "; ".join(dict.fromkeys(f.label or f.selector for f in fields))
    return f"Only you can answer these, on the employer's form: {labels}"


class FormAgentService:
    """Decides the single next action to take on an application form.

    Resolution is cheap-first and deliberately layered:

    1. A CAPTCHA or identity challenge escalates immediately, before any
       reasoning and regardless of confidence. There is no automated answer to
       "prove you are a human", and pretending otherwise is how accounts get
       banned.
    2. Document uploads are handled structurally, not by the model.
    3. Fields whose label maps onto a known profile key are filled verbatim
       from the profile, for free, and never reach an LLM.
    4. Only the *residual required* fields are sent to the model, in one batch.
    5. Every generated answer is passed through the grounding validator before
       the confidence gate sees it.

    The service is pure: it performs no I/O beyond the injected answerer port
    and holds no per-attempt state, so the caller drives the loop.
    """

    def __init__(
        self,
        answerer: FormAnswerPort,
        *,
        confidence_threshold: float,
        dry_run: bool,
    ) -> None:
        self._answerer = answerer
        self._threshold = confidence_threshold
        self._dry_run = dry_run

    async def next_action(
        self,
        *,
        observation: PageObservation,
        context: AgentContext,
    ) -> AgentAction:
        if observation.captcha_detected:
            return EscalateAction(
                reason="A CAPTCHA or identity challenge is blocking this form",
                fields=[],
            )

        upload = self._next_upload(observation, context)
        if upload is not None:
            return upload

        unfilled = [
            f
            for f in observation.fields
            if not f.is_filled and f.field_type not in _SUBMIT_TYPES | _CHOICE_TYPES
        ]

        deterministic = self._deterministic_fills(unfilled, context)
        if deterministic:
            return FillFieldsAction(fills=deterministic)

        written = [f for f in unfilled if f.required and f.field_type != "file"]
        residual = [f for f in written if not choice_needs_candidate(f.label, [])]
        open_choices = [
            f
            for f in observation.fields
            if f.field_type in _CHOICE_TYPES and f.required and not f.is_filled
        ]
        dropdowns = [f for f in open_choices if _is_choosable(f)]
        by_hand = [
            *(f for f in written if f not in residual),
            *(f for f in open_choices if f not in dropdowns),
        ]
        known = [
            answer
            for field in [*residual, *dropdowns]
            if (answer := _approved_answer(field, context)) is not None
        ]
        if known:
            return FillFieldsAction(fills=known)
        if residual or dropdowns:
            return await self._answer_residual([*residual, *dropdowns], by_hand, context)
        if by_hand:
            return EscalateAction(reason=_by_hand_reason(by_hand))

        return self._finish(observation, context)

    # --- steps -------------------------------------------------------------

    def _next_upload(
        self, observation: PageObservation, context: AgentContext
    ) -> UploadFileAction | None:
        for field in observation.fields:
            if field.is_filled:
                continue
            if context.needs_cv_upload and _is_cv_input(field):
                return UploadFileAction(selector=field.selector, artifact="cv")
            if context.needs_letter_upload and _is_letter_input(field):
                return UploadFileAction(selector=field.selector, artifact="cover_letter")
        return None

    def _deterministic_fills(
        self, unfilled: list[FormField], context: AgentContext
    ) -> list[FieldAnswer]:
        """Fill everything the label map recognises straight from the profile.

        These are copies of the candidate's own data, so they carry full
        confidence and are exempt from grounding: there is nothing generated
        here to hallucinate.
        """
        fills: list[FieldAnswer] = []
        for field in unfilled:
            if field.field_type == "file":
                continue
            key = match_canonical_key(field.label)
            if key is None or key not in context.prefill:
                continue
            # A yes/no answer does not fit every question that mentions its topic
            # ("...if you would relocate, type 'relocating'"), so it is not copied
            # blindly. A required field still reaches the answerer.
            if isinstance(context.prefill[key], bool):
                continue
            fills.append(
                FieldAnswer(
                    selector=field.selector,
                    canonical_key=key,
                    value=str(context.prefill[key]),
                    confidence=1.0,
                    source=AnswerSource.DETERMINISTIC_MAP,
                    rationale="matched the canonical profile field map",
                )
            )
        return fills

    async def _answer_residual(
        self, residual: list[FormField], by_hand: list[FormField], context: AgentContext
    ) -> AgentAction:
        answers = await self._answerer.answer(
            fields=residual,
            job_text=context.job_text,
            prefill=context.prefill,
            claim_texts=context.claim_texts,
            screening_answers=context.screening_answers,
            cv_text=context.cv_text,
        )
        answers = enforce_grounding(
            answers,
            prefill=context.prefill,
            claim_texts=context.claim_texts,
            job_text=context.job_text,
            cv_text=context.cv_text,
            screening_answers=context.screening_answers,
            choices={f.selector: f for f in residual if f.field_type in _DROPDOWN_TYPES},
        )

        by_selector = {a.selector: a for a in answers}
        unanswered = [
            f
            for f in residual
            if f.selector not in by_selector or by_selector[f.selector].confidence < self._threshold
        ]
        # A reply to these could not be saved for the retry, so do not ask for one.
        one_off = [
            f for f in unanswered if f.field_type in _DROPDOWN_TYPES and is_about_this_job(f.label)
        ]
        by_hand = [*one_off, *by_hand]
        weak = [f.selector for f in unanswered if f not in one_off]
        if by_hand and not weak:
            return EscalateAction(reason=_by_hand_reason(by_hand))
        if weak:
            reason = self._escalation_reason(residual, by_selector, weak)
            return EscalateAction(
                reason=f"{reason}. {_by_hand_reason(by_hand)}" if by_hand else reason,
                fields=weak,
                # Confidence 0 means unsupported, so that text is not worth keeping.
                drafts={
                    s: by_selector[s].value
                    for s in weak
                    if s in by_selector and by_selector[s].confidence > 0
                },
            )
        return FillFieldsAction(fills=[by_selector[f.selector] for f in residual])

    def _finish(self, observation: PageObservation, context: AgentContext) -> AgentAction:
        missing = [
            f
            for f in observation.fields
            if f.field_type == "file" and f.required and not f.is_filled
        ]
        if missing:
            labels = "; ".join(f.label or f.selector for f in missing)
            return EscalateAction(
                reason=f"A required file is not attached: {labels}",
                fields=[f.selector for f in missing],
            )

        submit = _find_submit(observation)
        if submit is not None:
            return SubmitAction(selector=submit.selector, dry_run=self._dry_run)

        # A page with no inputs at all is not a form the agent failed to fill.
        # A closed posting commonly 302s to the company careers index and lands
        # here. Saying "every field is filled" about a page with no fields sends
        # the reader hunting for a bug that does not exist -- but the cause is
        # not certain (the serializer may also have dropped every control), so
        # the wording reports the observation and offers the likely cause.
        if not any(f.field_type not in _SUBMIT_TYPES for f in observation.fields):
            return EscalateAction(
                reason=(
                    "No form fields were detected on this page - the posting may have "
                    f"closed or redirected ({observation.url})"
                ),
                fields=[],
            )
        return EscalateAction(
            reason="Every field is filled but no submit control was found on the page",
            fields=[],
        )

    @staticmethod
    def _escalation_reason(
        residual: list[FormField],
        by_selector: dict[str, FieldAnswer],
        weak: list[str],
    ) -> str:
        labels = {f.selector: f.label for f in residual}
        parts = []
        for selector in weak:
            answer = by_selector.get(selector)
            detail = answer.rationale if answer is not None and answer.rationale else "no answer"
            parts.append(f"{labels.get(selector, selector)} ({detail})")
        return "Needs a human answer: " + "; ".join(parts)
