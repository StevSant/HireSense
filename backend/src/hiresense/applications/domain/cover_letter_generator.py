from __future__ import annotations

import logging
from typing import Any

from hiresense.shared.kernel import split_letter
from hiresense.shared.kernel.prompt_boundary import PromptBoundary

logger = logging.getLogger(__name__)

SYSTEM_PROMPT = (
    "You write concise, professional cover letters tailored to a specific job. "
    "Match the candidate's strengths to the role's requirements. No fluff. "
    f"{PromptBoundary.untrusted_content_instruction()}"
)

USER_PROMPT_TEMPLATE = (
    "Write a cover letter for the following job application.\n\n"
    "Job Title: {title}\n"
    "Company: {company}\n"
    "Job Description:\n{description}\n\n"
    "Candidate Summary:\n{candidate_summary}\n\n"
    "Candidate Skills: {candidate_skills}\n"
    "Required Skills: {required_skills}\n"
    "Strengths to emphasize (from match analysis): {pros}\n"
    "Gaps the candidate has (acknowledge briefly, do not dwell): {missing_skills}\n\n"
    "Constraints:\n"
    "- Tone: {tone}\n"
    "- 3-4 paragraphs, total 200-350 words\n"
    "- Open with a specific reason for applying to {company}\n"
    "- Middle paragraphs: tie 2-3 concrete strengths to job needs\n"
    "- Close with a clear call to action\n"
    "- Plain text, no markdown, no headers, no salutation placeholders like [Name]\n\n"
    "Return only the cover letter body."
)

BASE_LETTER_PROMPT_TEMPLATE = (
    "Personalize the candidate's own cover letter for the following job application.\n\n"
    "Job Title: {title}\n"
    "Company: {company}\n"
    "Job Description:\n{description}\n\n"
    "Candidate CV:\n{candidate_summary}\n\n"
    "Candidate Skills: {candidate_skills}\n"
    "Required Skills: {required_skills}\n"
    "Strengths to emphasize (from match analysis): {pros}\n"
    "Skills the candidate lacks (never claim them): {missing_skills}\n\n"
    "<base_letter>\n{base_letter}\n</base_letter>\n\n"
    "Constraints:\n"
    "- Tone: {tone}\n"
    "- Keep the candidate's voice, and keep most paragraphs with only light edits\n"
    "- Rewrite the opening paragraph around a specific reason for applying to {company}\n"
    "- Add one paragraph tying 1-2 concrete experiences from the CV to what this job needs\n"
    "- Shorten or drop base paragraphs that repeat each other; 200-350 words in total\n"
    "- State only facts found in the base letter or the CV; never invent experience, numbers "
    "or knowledge of the company\n"
    "- Write in the language of the base letter\n"
    "- Plain text, no markdown, no headers, no greeting and no sign-off (both are added later)\n\n"
    "Return only the cover letter body."
)

_PORTFOLIO_WEAVE_INSTRUCTION = (
    "Weave at most two of these projects into the middle paragraphs only where they "
    "genuinely match the job's needs; if a portfolio link is given above, include it "
    "verbatim exactly once."
)


class CoverLetterGenerator:
    def __init__(self, llm: Any | None) -> None:
        self._llm = llm

    async def generate(
        self,
        *,
        title: str,
        company: str,
        description: str,
        candidate_summary: str,
        candidate_skills: list[str],
        required_skills: list[str],
        pros: list[str],
        missing_skills: list[str],
        tone: str = "professional",
        portfolio_section: str | None = None,
        base_letter: str | None = None,
    ) -> str:
        if self._llm is None:
            raise RuntimeError("LLM not configured — cover letter generation unavailable")

        letter_fields = {}
        if base_letter:
            letter_fields["base_letter"] = base_letter.replace("{company}", company).replace(
                "{title}", title
            )
        template = BASE_LETTER_PROMPT_TEMPLATE if base_letter else USER_PROMPT_TEMPLATE
        prompt = template.format(
            title=title,
            company=company,
            description=PromptBoundary.untrusted_job_content(description, max_chars=12000),
            candidate_summary=candidate_summary,
            candidate_skills=", ".join(candidate_skills) or "(none provided)",
            required_skills=", ".join(required_skills) or "(none provided)",
            pros=", ".join(pros) or "(none)",
            missing_skills=", ".join(missing_skills) or "(none)",
            tone=tone,
            **letter_fields,
        )

        if portfolio_section:
            # Insert the portfolio block + weave instruction immediately before
            # the "Constraints:" section so the LLM sees them as context before
            # the structural instructions. Anchor on the LAST occurrence: the
            # formatted {description} is external job-board data and may itself
            # contain "Constraints:\n", which must not hijack the splice point.
            portfolio_block = f"{portfolio_section}\n{_PORTFOLIO_WEAVE_INSTRUCTION}\n\n"
            marker = "Constraints:\n"
            idx = prompt.rfind(marker)
            if idx != -1:
                prompt = prompt[:idx] + portfolio_block + prompt[idx:]
            else:
                prompt += "\n" + portfolio_block

        try:
            response = await self._llm.complete(prompt, system=SYSTEM_PROMPT)
        except Exception:
            logger.exception("Cover letter LLM call failed")
            raise
        # The PDF adds its own greeting and sign-off, so never store the model's.
        return split_letter(response).body or response.strip()
