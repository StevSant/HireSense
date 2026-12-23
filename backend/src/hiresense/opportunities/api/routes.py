from __future__ import annotations

import uuid
from datetime import date
from typing import Annotated

from fastapi import APIRouter, Depends, HTTPException, Query

from hiresense.identity.api.dependencies import require_auth
from hiresense.opportunities.api.dependencies import get_opportunities_service
from hiresense.opportunities.api.reject_legacy_page_params import reject_legacy_page_params
from hiresense.opportunities.api.schemas import (
    FetchOpportunitiesResponse,
    OpportunityResponse,
)
from hiresense.opportunities.domain.models import OpportunityKind
from hiresense.opportunities.domain.services import OpportunityIngestionService
from hiresense.profile.api.dependencies import get_profile_service
from hiresense.profile.domain.services import ProfileService
from hiresense.shared.kernel import Page, PageParams, make_page_params

router = APIRouter(
    prefix="/opportunities",
    tags=["opportunities"],
    dependencies=[Depends(require_auth)],
)

# Every row carries a match score, so this list pages smaller than the stock
# DEFAULT_PAGE_SIZE/MAX_PAGE_SIZE. Fallbacks match config/groups/opportunities.py.
_opportunity_page_params = make_page_params(
    default_setting="opportunities_default_page_size",
    maximum_setting="opportunities_max_page_size",
    fallback_default=50,
    fallback_maximum=100,
)


async def _candidate_skills(profile_service: ProfileService) -> list[str]:
    skills: list[str] = []
    for profile in await profile_service.list_profiles():
        skills.extend(profile.skills or [])
    return skills


@router.get(
    "",
    response_model=Page[OpportunityResponse],
    dependencies=[Depends(reject_legacy_page_params)],
)
async def list_opportunities(
    kind: OpportunityKind | None = None,
    topic: str | None = None,
    topics: Annotated[list[str] | None, Query()] = None,
    exclude_topics: Annotated[list[str] | None, Query()] = None,
    country: str | None = None,
    q: str | None = None,
    funded_only: bool = False,
    deadline_before: date | None = None,
    deadline_after: date | None = None,
    hide_stale: bool = True,
    matched_only: bool = True,
    status: str = "open",
    sort: str = "match_desc",
    page: PageParams = Depends(_opportunity_page_params),
    service: OpportunityIngestionService = Depends(get_opportunities_service),
    profile_service: ProfileService = Depends(get_profile_service),
) -> Page[OpportunityResponse]:
    skills = await _candidate_skills(profile_service)
    # Without a profile, matched_only would hide almost nothing useful — keep feed browsable.
    effective_matched = matched_only and bool(skills)
    scored = service.list(
        kind=kind,
        topic=topic,
        topics=topics,
        exclude_topics=exclude_topics,
        country=country,
        q=q,
        funded_only=funded_only,
        deadline_before=deadline_before,
        deadline_after=deadline_after,
        hide_stale=hide_stale,
        status=status,
        sort=sort,
        matched_only=effective_matched,
        candidate_skills=skills,
        limit=page.limit,
        offset=page.offset,
    )
    total = service.count(
        kind=kind,
        topic=topic,
        topics=topics,
        exclude_topics=exclude_topics,
        country=country,
        q=q,
        funded_only=funded_only,
        deadline_before=deadline_before,
        deadline_after=deadline_after,
        hide_stale=hide_stale,
        status=status,
        matched_only=effective_matched,
        candidate_skills=skills,
    )
    items = [
        OpportunityResponse.model_validate(
            {
                **opp.model_dump(),
                "relevance_score": score,
            }
        )
        for opp, score in scored
    ]
    return Page[OpportunityResponse].of(items, total=total, params=page)


@router.get("/{opportunity_id}", response_model=OpportunityResponse)
def get_opportunity(
    opportunity_id: uuid.UUID,
    service: OpportunityIngestionService = Depends(get_opportunities_service),
) -> OpportunityResponse:
    opp = service.get(opportunity_id)
    if opp is None:
        raise HTTPException(status_code=404, detail="Opportunity not found")
    return OpportunityResponse.model_validate(opp)


@router.post("/fetch", response_model=FetchOpportunitiesResponse)
async def fetch_opportunities(
    service: OpportunityIngestionService = Depends(get_opportunities_service),
) -> FetchOpportunitiesResponse:
    summary = await service.run()
    return FetchOpportunitiesResponse.model_validate(summary)
