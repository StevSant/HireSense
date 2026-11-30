from __future__ import annotations

import math
from collections.abc import Sequence
from typing import Generic, TypeVar

from pydantic import BaseModel, Field, computed_field

from hiresense.shared.kernel.pagination.page_params import PageParams

T = TypeVar("T")


class Page(BaseModel, Generic[T]):
    """Uniform response envelope for every paginated list endpoint.

    ``total`` is the number of rows that match on the server, independent of
    how many are in ``items`` (bounded by ``limit``). ``total_pages`` is derived
    so clients never recompute it from the other fields.
    """

    items: list[T]
    total: int = Field(ge=0)
    limit: int = Field(ge=1)
    offset: int = Field(ge=0)

    @computed_field
    @property
    def total_pages(self) -> int:
        return math.ceil(self.total / self.limit) if self.total > 0 else 0

    @classmethod
    def of(cls, items: Sequence[T], *, total: int, params: PageParams) -> Page[T]:
        """Build a page from the rows served for ``params`` and the server total."""
        return cls(items=list(items), total=total, limit=params.limit, offset=params.offset)
