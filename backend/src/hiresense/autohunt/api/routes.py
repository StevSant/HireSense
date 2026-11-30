from __future__ import annotations

from fastapi import APIRouter, Depends, Response

from hiresense.autohunt.api.dependencies import get_autohunt_service
from hiresense.autohunt.domain import AutoHuntService, Digest
from hiresense.identity.api.dependencies import enforce_expensive_rate_limit, require_auth
from hiresense.shared.kernel import Page, PageParams, make_page_params

router = APIRouter(prefix="/autohunt", tags=["autohunt"], dependencies=[Depends(require_auth)])

# Digests are a short recent-history feed: keep the historical 20-row default
# and 100-row ceiling rather than the stock list page size.
_digest_page_params = make_page_params(
    default_setting=None, maximum_setting=None, fallback_default=20, fallback_maximum=100
)


@router.post("/run", response_model=Digest, dependencies=[Depends(enforce_expensive_rate_limit)])
async def run(service: AutoHuntService = Depends(get_autohunt_service)) -> Digest:
    return await service.run()


@router.get("/digests", response_model=Page[Digest])
def list_digests(
    page: PageParams = Depends(_digest_page_params),
    sort: str | None = None,
    service: AutoHuntService = Depends(get_autohunt_service),
) -> Page[Digest]:
    rows = service.list_recent(page.limit, sort, page.offset)
    return Page[Digest].of(rows, total=service.count(), params=page)


@router.get("/digests/latest", response_model=None)
def latest_digest(
    service: AutoHuntService = Depends(get_autohunt_service),
) -> Digest | Response:
    digest = service.latest()
    if digest is None:
        return Response(status_code=204)
    return digest
