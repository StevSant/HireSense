from __future__ import annotations

from pydantic import BaseModel, ConfigDict, Field


class PageParams(BaseModel):
    """The resolved ``limit``/``offset`` window a list endpoint should serve.

    Built by the ``make_page_params`` FastAPI dependency, so by the time a route
    sees one the limit is already defaulted and clamped and the offset validated.
    """

    model_config = ConfigDict(frozen=True)

    limit: int = Field(ge=1)
    offset: int = Field(default=0, ge=0)
