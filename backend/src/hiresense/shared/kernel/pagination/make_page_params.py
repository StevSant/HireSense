from __future__ import annotations

from collections.abc import Callable

from fastapi import Query, Request

from hiresense.shared.kernel.pagination.page_params import PageParams
from hiresense.shared.kernel.pagination.resolve_page_limit import resolve_page_limit


def make_page_params(
    *,
    default_setting: str | None = "default_page_size",
    maximum_setting: str | None = "max_page_size",
    fallback_default: int = 100,
    fallback_maximum: int = 500,
) -> Callable[..., PageParams]:
    """Build a FastAPI dependency that resolves ``?limit``/``?offset`` into a
    :class:`PageParams`.

    The page size defaults to ``settings.<default_setting>`` and is clamped to
    ``settings.<maximum_setting>``, both read from ``app.state.settings`` at
    request time. The fallbacks apply when a setting name is ``None`` or the
    router is mounted on a bare app without settings (unit tests); the stock
    values match the ``DEFAULT_PAGE_SIZE``/``MAX_PAGE_SIZE`` config defaults.
    """

    def _setting(request: Request, name: str | None, fallback: int) -> int:
        settings = getattr(request.app.state, "settings", None)
        if name is None or settings is None:
            return fallback
        return int(getattr(settings, name, fallback))

    def page_params(
        request: Request,
        limit: int | None = Query(None, ge=1, description="Page size; clamped to the maximum."),
        offset: int = Query(0, ge=0, description="Number of rows to skip."),
    ) -> PageParams:
        resolved = resolve_page_limit(
            limit,
            default=_setting(request, default_setting, fallback_default),
            maximum=_setting(request, maximum_setting, fallback_maximum),
        )
        return PageParams(limit=resolved, offset=offset)

    return page_params
