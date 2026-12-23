from __future__ import annotations

from fastapi import HTTPException, Request, status

# Query params GET /opportunities accepted before it moved onto the shared
# Page[T] envelope (#267). FastAPI ignores unknown params, so without this
# check a caller still sending ?page=2 would silently get the first page.
_LEGACY_PARAMS = ("page", "page_size")


def reject_legacy_page_params(request: Request) -> None:
    """Fail with 422 when a request still uses the removed page/page_size params."""
    stale = [name for name in _LEGACY_PARAMS if name in request.query_params]
    if stale:
        raise HTTPException(
            status_code=status.HTTP_422_UNPROCESSABLE_CONTENT,
            detail=(
                f"Unsupported pagination parameter(s): {', '.join(stale)}. "
                "Use limit (page size) and offset (rows to skip) instead."
            ),
        )
