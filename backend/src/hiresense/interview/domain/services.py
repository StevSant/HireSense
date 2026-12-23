from __future__ import annotations

import logging
import uuid as uuid_mod

from pydantic import BaseModel

from hiresense.interview.domain.errors import InterviewPrepError
from hiresense.interview.domain.models import Competency, Story
from hiresense.interview.ports import StoryRepositoryPort
from hiresense.shared.kernel import extract_json
from hiresense.shared.kernel.prompt_boundary import PromptBoundary
from hiresense.shared.ports.llm import LLMTimeoutError

logger = logging.getLogger(__name__)


class StoryMatch(BaseModel):
    story_id: uuid_mod.UUID
    story_title: str
    relevance: str


class InterviewPrep(BaseModel):
    job_title: str
    company: str
    interview_stage: str | None
    matched_stories: list[StoryMatch]
    competencies_to_probe: list[str]
    technical_topics: list[str]
    negotiation_points: list[str]


class StoryService:
    def __init__(self, repository: StoryRepositoryPort) -> None:
        self._repo = repository

    def add_story(
        self,
        title: str,
        competency: Competency,
        situation: str,
        task: str,
        action: str,
        result: str,
        reflection: str | None = None,
        tags: str | None = None,
    ) -> Story:
        story = Story(
            title=title,
            competency=competency.value,
            situation=situation,
            task=task,
            action=action,
            result=result,
            reflection=reflection,
            tags=tags,
        )
        return self._repo.create(story)

    def get(self, id: uuid_mod.UUID) -> Story:
        story = self._repo.get_by_id(id)
        if story is None:
            raise ValueError(f"Story {id} not found")
        return story

    def list(
        self, competency: Competency | None = None, *, limit: int | None = None, offset: int = 0
    ) -> list[Story]:
        return self._repo.list_all(competency=competency, limit=limit, offset=offset)

    def count(self, competency: Competency | None = None) -> int:
        return self._repo.count(competency=competency)

    def update(self, id: uuid_mod.UUID, **fields) -> Story:
        story = self.get(id)
        for key, value in fields.items():
            setattr(story, key, value)
        return self._repo.save(story)

    def remove(self, id: uuid_mod.UUID) -> None:
        deleted = self._repo.delete(id)
        if not deleted:
            raise ValueError(f"Story {id} not found")


class InterviewPrepService:
    def __init__(self, llm, story_repo) -> None:
        self._llm = llm
        self._story_repo = story_repo

    async def prepare(self, job: dict) -> InterviewPrep:
        title = job.get("title", "")
        company = job.get("company", "")
        description = job.get("description", "")
        interview_stage = (job.get("interview_stage") or "").strip()

        if self._llm is None:
            return InterviewPrep(
                job_title=title,
                company=company,
                interview_stage=interview_stage or None,
                matched_stories=[],
                competencies_to_probe=[],
                technical_topics=[],
                negotiation_points=["LLM not configured"],
            )

        stories = self._story_repo.list_all()
        valid_story_ids = {str(s.id) for s in stories}
        story_summaries = ""
        for i, s in enumerate(stories, 1):
            story_summaries += f'{i}. [{s.id}] "{s.title}" ({s.competency}) - {s.situation[:100]}\n'

        interview_stage_context = (
            f"Interview stage: {interview_stage}\n\n" if interview_stage else ""
        )
        prompt = (
            "You are an interview preparation coach.\n\n"
            f"Job: {title} at {company}\nDescription: "
            f"{PromptBoundary.untrusted_job_content(description, max_chars=2000)}\n\n"
            f"{interview_stage_context}"
            f"Candidate's Story Bank:\n{story_summaries or 'No stories yet.'}\n\n"
            "Return JSON with:\n"
            "- matched_stories: [{story_id, story_title, relevance}] (only stories relevant to this job)\n"
            "- competencies_to_probe: [strings] (competencies likely tested in interview)\n"
            "- technical_topics: [strings] (topics to review)\n"
            "- negotiation_points: [strings] (salary/benefits talking points)\n\n"
            'Return valid JSON only: {"matched_stories": [...], "competencies_to_probe": [...], "technical_topics": [...], "negotiation_points": [...]}'
        )

        try:
            response = await self._llm.complete(
                prompt,
                system=(
                    "You are an interview coach. "
                    f"{PromptBoundary.untrusted_content_instruction()} "
                    "Return only valid JSON."
                ),
            )
            data = extract_json(response)
            if not isinstance(data, dict):
                raise ValueError("Could not parse LLM response")

            matched = [
                StoryMatch(
                    story_id=m["story_id"], story_title=m["story_title"], relevance=m["relevance"]
                )
                for m in data.get("matched_stories", [])
                if str(m.get("story_id", "")) in valid_story_ids
            ]
            return InterviewPrep(
                job_title=title,
                company=company,
                interview_stage=interview_stage or None,
                matched_stories=matched,
                competencies_to_probe=data.get("competencies_to_probe", []),
                technical_topics=data.get("technical_topics", []),
                negotiation_points=data.get("negotiation_points", []),
            )
        except LLMTimeoutError:
            # Let the timeout surface as a 504 (issue #139) rather than a generic
            # prep failure.
            raise
        except Exception as exc:
            # Do NOT return a benign placeholder — it gets persisted as real prep
            # and hides genuine bugs/outages (issue #147). Log with context and
            # raise so the API returns a 503.
            logger.exception("Interview prep generation failed for %r at %r", title, company)
            raise InterviewPrepError("interview prep generation failed") from exc
