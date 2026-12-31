from __future__ import annotations

import uuid as uuid_mod
from datetime import datetime, timezone
from typing import TYPE_CHECKING, Any

from hiresense.shared.kernel.events import TrackingStatusChangedEvent
from hiresense.shared.kernel.exceptions import ConflictError, NotFoundError
from hiresense.tracking.domain.models import ApplicationStatus, TrackedApplication
from hiresense.tracking.domain.status_transition_policy import ensure_valid_transition

if TYPE_CHECKING:
    from hiresense.tracking.ports import TrackingRepositoryPort


_EDITABLE_DETAIL_FIELDS = {
    "title",
    "company",
    "url",
    "notes",
    "location",
    "remote_modality",
    "salary_range",
    "source",
    "posted_date",
}


class TrackingService:
    def __init__(self, repository: TrackingRepositoryPort, job_query: Any, event_bus: Any) -> None:
        self._repo = repository
        self._job_query = job_query
        self._event_bus = event_bus

    def track_job(
        self,
        title: str,
        company: str,
        url: str | None = None,
        notes: str | None = None,
        location: str | None = None,
        remote_modality: str | None = None,
        salary_range: str | None = None,
        source: str | None = None,
        posted_date: datetime | None = None,
        applied_at: datetime | None = None,
    ) -> TrackedApplication:
        """Track a job by hand; with ``applied_at`` it was already applied to."""
        status = ApplicationStatus.SAVED if applied_at is None else ApplicationStatus.APPLIED
        app = TrackedApplication(
            title=title,
            company=company,
            url=url,
            notes=notes,
            location=location,
            remote_modality=remote_modality,
            salary_range=salary_range,
            source=source,
            posted_date=posted_date,
            applied_at=applied_at,
            status=status.value,
        )
        return self._repo.create(app)

    def track_from_ingestion(self, job_id: str) -> TrackedApplication:
        job = self._job_query.get_job_by_id(job_id)
        if job is None:
            raise NotFoundError(f"Job {job_id} not found")
        job_uuid = uuid_mod.UUID(job_id)
        existing = self._repo.get_by_job_id(job_uuid)
        if existing is not None:
            raise ConflictError("This job is already tracked")
        app = TrackedApplication(
            job_id=job_uuid,
            title=job.title,
            company=job.company,
            url=getattr(job, "url", None),
            status=ApplicationStatus.SAVED.value,
        )
        return self._repo.create(app)

    def get(self, id: uuid_mod.UUID) -> TrackedApplication:
        app = self._repo.get_by_id(id)
        if app is None:
            raise NotFoundError(f"Application {id} not found")
        return app

    def list(
        self,
        status: ApplicationStatus | None = None,
        *,
        limit: int | None = None,
        offset: int | None = None,
    ) -> list[TrackedApplication]:
        return self._repo.list_all(status=status, limit=limit, offset=offset)

    def count(self, status: ApplicationStatus | None = None) -> int:
        return self._repo.count_all(status=status)

    async def update_status(
        self,
        id: uuid_mod.UUID,
        status: ApplicationStatus,
        notes: str | None = None,
    ) -> TrackedApplication:
        changes = {"notes": notes} if notes is not None else None
        return await self.update_application(id, status=status, changes=changes)

    async def update_application(
        self,
        id: uuid_mod.UUID,
        *,
        status: ApplicationStatus | None = None,
        changes: dict[str, object | None] | None = None,
    ) -> TrackedApplication:
        detail_changes = changes or {}
        unknown = set(detail_changes) - _EDITABLE_DETAIL_FIELDS
        if unknown:
            raise ValueError(f"Unsupported application fields: {', '.join(sorted(unknown))}")

        app = self.get(id).model_copy(deep=True)
        previous = app.status
        if status is not None:
            ensure_valid_transition(previous, status.value)
            app.status = status.value
            if status == ApplicationStatus.APPLIED and app.applied_at is None:
                app.applied_at = datetime.now(timezone.utc)
        for field, value in detail_changes.items():
            setattr(app, field, value)

        status_changed = previous != app.status
        if status_changed:
            saved = self._repo.save_with_history(app, from_status=previous, to_status=app.status)
        else:
            saved = self._repo.save(app)
        if status_changed and saved.job_id is not None:
            await self._event_bus.publish(
                TrackingStatusChangedEvent(job_id=str(saved.job_id), status=saved.status)
            )
        return saved

    def update_notes(self, id: uuid_mod.UUID, notes: str) -> TrackedApplication:
        app = self.get(id)
        app.notes = notes
        return self._repo.save(app)

    def update_details(
        self, id: uuid_mod.UUID, changes: dict[str, object | None]
    ) -> TrackedApplication:
        unknown = set(changes) - _EDITABLE_DETAIL_FIELDS
        if unknown:
            raise ValueError(f"Unsupported application fields: {', '.join(sorted(unknown))}")
        app = self.get(id)
        for field, value in changes.items():
            setattr(app, field, value)
        return self._repo.save(app)

    def remove(self, id: uuid_mod.UUID) -> None:
        deleted = self._repo.delete(id)
        if not deleted:
            raise NotFoundError(f"Application {id} not found")
