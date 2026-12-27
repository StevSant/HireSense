from __future__ import annotations

from typing import Annotated

from fastapi import APIRouter, Depends

from hiresense.identity.api.dependencies import enforce_expensive_rate_limit, require_auth
from hiresense.interview.api.dependencies import get_pitch_coach_service
from hiresense.interview.api.pitch_schemas import PitchAnswerRequest, PitchReviewRequest
from hiresense.interview.domain import PitchAnswerFeedback, PitchCoachService, PitchReview

pitch_router = APIRouter(
    prefix="/interview/pitch",
    tags=["interview"],
    dependencies=[Depends(require_auth), Depends(enforce_expensive_rate_limit)],
)


@pitch_router.post("/review", response_model=PitchReview)
async def review_pitch(
    request: PitchReviewRequest,
    service: Annotated[PitchCoachService, Depends(get_pitch_coach_service)],
) -> PitchReview:
    return await service.review(**request.model_dump())


@pitch_router.post("/answer", response_model=PitchAnswerFeedback)
async def review_pitch_answer(
    request: PitchAnswerRequest,
    service: Annotated[PitchCoachService, Depends(get_pitch_coach_service)],
) -> PitchAnswerFeedback:
    return await service.review_answer(**request.model_dump())
