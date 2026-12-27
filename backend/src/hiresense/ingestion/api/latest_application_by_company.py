from __future__ import annotations

from collections.abc import Iterable
from datetime import datetime, timezone

from hiresense.ingestion.domain.prior_application import PriorApplication
from hiresense.network.domain import normalize_company
from hiresense.shared.kernel import as_utc
from hiresense.tracking.domain.models import ApplicationStatus, TrackedApplication

# Statuses only an application that was sent can have. A job can be marked
# rejected straight from saved, so that one also needs an applied date.
_SENT_STATUSES = frozenset(
    {
        ApplicationStatus.APPLIED.value,
        ApplicationStatus.INTERVIEWING.value,
        ApplicationStatus.OFFERED.value,
        ApplicationStatus.ACCEPTED.value,
    }
)
_UNDATED = datetime.min.replace(tzinfo=timezone.utc)


def latest_application_by_company(
    applications: Iterable[TrackedApplication],
) -> dict[str, PriorApplication]:
    """The newest submitted application per normalized company name.

    Jobs saved or dropped without applying do not count. An application with no
    date loses to any dated one.
    """
    submitted = [a for a in applications if a.applied_at is not None or a.status in _SENT_STATUSES]
    oldest_first = sorted(submitted, key=lambda a: as_utc(a.applied_at) or _UNDATED)
    latest = {
        normalize_company(a.company): PriorApplication(
            title=a.title, status=a.status, applied_at=as_utc(a.applied_at)
        )
        for a in oldest_first
    }
    return {company: prior for company, prior in latest.items() if company}
