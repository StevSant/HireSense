from __future__ import annotations

from hiresense.interview.domain import InterviewPrepService, PitchCoachService, StoryService


class InterviewProvider:
    def __init__(
        self,
        story_service: StoryService,
        interview_prep_service: InterviewPrepService,
        pitch_coach_service: PitchCoachService,
    ) -> None:
        self._story_service = story_service
        self._interview_prep_service = interview_prep_service
        self._pitch_coach_service = pitch_coach_service

    def get_story_service(self) -> StoryService:
        return self._story_service

    def get_interview_prep_service(self) -> InterviewPrepService:
        return self._interview_prep_service

    def get_pitch_coach_service(self) -> PitchCoachService:
        return self._pitch_coach_service
