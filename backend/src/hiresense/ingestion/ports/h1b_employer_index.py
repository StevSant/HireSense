from __future__ import annotations

from typing import Protocol


class H1bEmployerIndexPort(Protocol):
    """Public record of which employers have had new H-1B petitions approved."""

    def approvals_for(self, company: str) -> int | None:
        """New-employment approvals on record; None when the employer is not listed."""
        ...
