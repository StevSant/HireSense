from __future__ import annotations

import uuid as uuid_mod

from fastapi import APIRouter, Depends, HTTPException, Query, Response
from fastapi.responses import JSONResponse, StreamingResponse

from hiresense.applications.api.dependencies import (
    get_application_service,
    get_apply_service,
    get_artifact_service,
    get_keyword_report_service,
    get_link_import_service,
    get_packet_service,
)
from hiresense.applications.api.schemas import (
    ApplicationListItemResponse,
    CoverLetterLibraryItem,
    CreateApplicationRequest,
    GenerateCoverLetterRequest,
    GenerateMatchRequest,
    GenerateOptimizationRequest,
    ImportUrlRequest,
    UpdateJobSnapshotRequest,
)
from hiresense.applications.domain.aggregate import (
    ApplicationAggregate,
    CoverLetterView,
    CvOptimizationView,
    InterviewPrepView,
    MatchView,
)
from hiresense.applications.domain.application_packet import (
    ApplicationPacket,
    ApplicationPacketNotReadyError,
    ApplicationPacketService,
)
from hiresense.applications.domain.application_service import ApplicationService
from hiresense.applications.domain.apply_service import ApplyService
from hiresense.applications.domain.artifact_service import ArtifactService
from hiresense.applications.domain.autofill_plan_view import AutofillPlanView
from hiresense.applications.domain.keyword_report import KeywordReport
from hiresense.applications.domain.keyword_report_service import KeywordReportService
from hiresense.applications.domain.link_import_service import LinkImportService
from hiresense.applications.domain.pdf_quality import PdfInspection, inspect_pdf
from hiresense.applications.domain.posting_draft import PostingDraft
from hiresense.identity.api.dependencies import enforce_expensive_rate_limit, require_auth
from hiresense.ingestion.api.dependencies import get_job_query
from hiresense.ingestion.domain.job_query_service import JobQueryService
from hiresense.ingestion.domain.models import NormalizedJob
from hiresense.shared.kernel import Page, PageParams, get_page_params
from hiresense.shared.ports import LatexCompileError
from hiresense.tracking.domain import InvalidStatusTransitionError

router = APIRouter(
    prefix="/applications",
    tags=["applications"],
    dependencies=[Depends(require_auth)],
)

# -------- application CRUD --------------------------------------------


@router.get("/cover-letters", response_model=Page[CoverLetterLibraryItem])
def list_all_cover_letters(
    page: PageParams = Depends(get_page_params),
    service: ApplicationService = Depends(get_application_service),
) -> Page[CoverLetterLibraryItem]:
    """Cross-application cover letter library — one row per generated letter."""
    rows = service.list_all_cover_letters(limit=page.limit, offset=page.offset)
    return Page[CoverLetterLibraryItem].of(
        [CoverLetterLibraryItem(**row) for row in rows],
        total=service.count_all_cover_letters(),
        params=page,
    )


@router.post(
    "/import-url",
    response_model=PostingDraft,
    dependencies=[Depends(enforce_expensive_rate_limit)],
)
async def import_from_url(
    request: ImportUrlRequest,
    service: LinkImportService = Depends(get_link_import_service),
) -> PostingDraft:
    """Read a public posting into a draft for review. Creates nothing."""
    return await service.draft_from_url(request.url)


@router.post("", response_model=ApplicationAggregate, status_code=201)
async def create_application(
    request: CreateApplicationRequest,
    service: ApplicationService = Depends(get_application_service),
) -> ApplicationAggregate:
    if request.job_id is not None:
        return await service.create_from_ingested(str(request.job_id))
    return await service.create_from_manual(
        title=request.title or "",
        company=request.company or "",
        description=request.description or "",
        url=request.url,
        notes=request.notes,
        location=request.location,
        remote_modality=request.remote_modality.value if request.remote_modality else None,
        salary_range=request.salary_range,
        source=request.source,
        posted_date=request.posted_date,
    )


@router.get("", response_model=Page[ApplicationListItemResponse])
def list_applications(
    page: PageParams = Depends(get_page_params),
    service: ApplicationService = Depends(get_application_service),
    job_query: JobQueryService = Depends(get_job_query),
) -> Page[ApplicationListItemResponse]:
    aggregates = service.list(limit=page.limit, offset=page.offset)
    job_ids = [str(a.job_id) for a in aggregates if a.job_id is not None]
    jobs_by_id = job_query.get_jobs_by_ids(job_ids) if job_ids else {}
    return Page[ApplicationListItemResponse].of(
        [_to_list_item(a, jobs_by_id) for a in aggregates],
        total=service.count(),
        params=page,
    )


def _to_list_item(
    a: ApplicationAggregate,
    jobs_by_id: dict[str, NormalizedJob],
) -> ApplicationListItemResponse:
    """Shape an aggregate into the list row, enriching pipeline fields
    (location/salary/source/posted) from the linked ingested job when present.
    The job map is resolved once per list request (batched), not per row."""
    job = jobs_by_id.get(str(a.job_id)) if a.job_id is not None else None
    metadata = _effective_listing_metadata(a, job)
    return ApplicationListItemResponse(
        id=a.id,
        title=a.title,
        company=a.company,
        status=a.status,
        url=a.url,
        created_at=a.created_at,
        has_match=a.match_count > 0,
        has_optimization=a.optimization_count > 0,
        has_prep=a.interview_prep_count > 0,
        latest_match_score=a.latest_match.overall_score if a.latest_match else None,
        job_id=a.job_id,
        notes=a.notes,
        applied_at=a.applied_at,
        **metadata,
    )


def _effective_listing_metadata(
    application: ApplicationAggregate,
    job: NormalizedJob | None,
) -> dict[str, object | None]:
    persisted = {
        "location": application.location,
        "remote_modality": application.remote_modality,
        "salary_range": application.salary_range,
        "source": application.source,
        "posted_date": application.posted_date,
    }
    if job is None:
        return persisted
    return {
        "location": job.location or persisted["location"],
        "remote_modality": job.remote_modality or persisted["remote_modality"],
        "salary_range": job.salary_range or persisted["salary_range"],
        "source": job.source or persisted["source"],
        "posted_date": job.posted_date or persisted["posted_date"],
    }


@router.get("/{application_id}", response_model=ApplicationAggregate)
def get_application(
    application_id: uuid_mod.UUID,
    service: ApplicationService = Depends(get_application_service),
    job_query: JobQueryService = Depends(get_job_query),
) -> ApplicationAggregate:
    try:
        application = service.get(application_id)
    except ValueError as exc:
        raise HTTPException(status_code=404, detail=str(exc)) from exc
    job = (
        job_query.get_job_by_id(str(application.job_id)) if application.job_id is not None else None
    )
    updates = _effective_listing_metadata(application, job)
    updates["job_status"] = getattr(job, "status", None) if job is not None else None
    return application.model_copy(update=updates)


@router.post("/{application_id}/packet", response_model=ApplicationPacket, status_code=201)
def create_application_packet(
    application_id: uuid_mod.UUID,
    service: ApplicationPacketService = Depends(get_packet_service),
) -> ApplicationPacket:
    """Freeze the current job/profile/artifact inputs for review."""
    try:
        return service.create(application_id)
    except ValueError as exc:
        raise HTTPException(status_code=404, detail=str(exc)) from exc


@router.get("/{application_id}/packet", response_model=ApplicationPacket | None)
def get_application_packet(
    application_id: uuid_mod.UUID,
    service: ApplicationPacketService = Depends(get_packet_service),
) -> ApplicationPacket | None:
    return service.latest(application_id)


@router.post("/{application_id}/packet/{packet_id}/approve", response_model=ApplicationPacket)
def approve_application_packet(
    application_id: uuid_mod.UUID,
    packet_id: uuid_mod.UUID,
    service: ApplicationPacketService = Depends(get_packet_service),
) -> ApplicationPacket:
    packet = service.latest(application_id)
    if packet is None or packet.id != packet_id:
        raise HTTPException(status_code=404, detail="Application packet not found")
    try:
        return service.approve(packet_id)
    except ApplicationPacketNotReadyError as exc:
        raise HTTPException(status_code=409, detail=str(exc)) from exc
    except ValueError as exc:
        raise HTTPException(status_code=404, detail=str(exc)) from exc


@router.post("/{application_id}/packet/{packet_id}/revoke", response_model=ApplicationPacket)
def revoke_application_packet(
    application_id: uuid_mod.UUID,
    packet_id: uuid_mod.UUID,
    service: ApplicationPacketService = Depends(get_packet_service),
) -> ApplicationPacket:
    packet = service.latest(application_id)
    if packet is None or packet.id != packet_id:
        raise HTTPException(status_code=404, detail="Application packet not found")
    try:
        return service.revoke(packet_id)
    except ValueError as exc:
        raise HTTPException(status_code=409, detail=str(exc)) from exc


@router.get("/{application_id}/packet/export")
def export_application_packet(
    application_id: uuid_mod.UUID,
    service: ApplicationPacketService = Depends(get_packet_service),
) -> JSONResponse:
    try:
        payload = service.export_packet(application_id)
    except ValueError as exc:
        raise HTTPException(status_code=404, detail=str(exc)) from exc
    return JSONResponse(
        content=payload,
        headers={
            "Content-Disposition": f'attachment; filename="application_packet_{application_id}.json"'
        },
    )


@router.post("/{application_id}/packet/restore", response_model=ApplicationPacket, status_code=201)
def restore_application_packet(
    application_id: uuid_mod.UUID,
    payload: dict,
    service: ApplicationPacketService = Depends(get_packet_service),
) -> ApplicationPacket:
    try:
        return service.restore_packet(application_id, payload)
    except ValueError as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc


@router.delete("/{application_id}", status_code=204)
def delete_application(
    application_id: uuid_mod.UUID,
    confirm: bool = Query(False),
    service: ApplicationService = Depends(get_application_service),
) -> Response:
    if not confirm:
        raise HTTPException(
            status_code=409,
            detail="Deletion requires explicit confirmation (?confirm=true)",
        )
    try:
        service.remove(application_id)
    except ValueError as exc:
        raise HTTPException(status_code=404, detail=str(exc)) from exc
    return Response(status_code=204)


# -------- job snapshot edits ------------------------------------------


@router.put("/{application_id}/job-snapshot", response_model=ApplicationAggregate)
def update_snapshot(
    application_id: uuid_mod.UUID,
    request: UpdateJobSnapshotRequest,
    service: ApplicationService = Depends(get_application_service),
) -> ApplicationAggregate:
    try:
        return service.update_snapshot(
            application_id,
            description=request.description,
            required_skills=request.required_skills,
        )
    except ValueError as exc:
        raise HTTPException(status_code=404, detail=str(exc)) from exc


@router.post(
    "/{application_id}/job-snapshot/regenerate-skills",
    response_model=ApplicationAggregate,
)
async def regenerate_skills(
    application_id: uuid_mod.UUID,
    service: ApplicationService = Depends(get_application_service),
) -> ApplicationAggregate:
    try:
        return await service.regenerate_skills(application_id)
    except ValueError as exc:
        raise HTTPException(status_code=404, detail=str(exc)) from exc


# -------- artifact generation -----------------------------------------


@router.post(
    "/{application_id}/match",
    response_model=MatchView,
    status_code=201,
    dependencies=[Depends(enforce_expensive_rate_limit)],
)
async def generate_match(
    application_id: uuid_mod.UUID,
    request: GenerateMatchRequest,
    service: ArtifactService = Depends(get_artifact_service),
) -> MatchView:
    return await service.generate_match(application_id, cv_language=request.cv_language)


@router.post(
    "/{application_id}/optimize",
    response_model=CvOptimizationView,
    status_code=201,
    dependencies=[Depends(enforce_expensive_rate_limit)],
)
async def generate_optimization(
    application_id: uuid_mod.UUID,
    request: GenerateOptimizationRequest,
    service: ArtifactService = Depends(get_artifact_service),
) -> CvOptimizationView:
    return await service.generate_optimization(
        application_id,
        cv_language=request.cv_language,
        match_id=request.match_id,
    )


@router.post(
    "/{application_id}/interview-prep",
    response_model=InterviewPrepView,
    status_code=201,
    dependencies=[Depends(enforce_expensive_rate_limit)],
)
async def generate_interview_prep(
    application_id: uuid_mod.UUID,
    service: ArtifactService = Depends(get_artifact_service),
) -> InterviewPrepView:
    try:
        return await service.generate_interview_prep(application_id)
    except ValueError as exc:
        raise HTTPException(status_code=404, detail=str(exc)) from exc


# -------- apply (cover letter + PDFs + bundle + mark-applied) ----------


@router.post(
    "/{application_id}/cover-letter",
    response_model=CoverLetterView,
    status_code=201,
    dependencies=[Depends(enforce_expensive_rate_limit)],
)
async def generate_cover_letter(
    application_id: uuid_mod.UUID,
    request: GenerateCoverLetterRequest,
    service: ApplyService = Depends(get_apply_service),
) -> CoverLetterView:
    try:
        return await service.generate_cover_letter(
            application_id,
            cv_language=request.cv_language,
            tone=request.tone,
            template_id=request.template_id,
            use_template=request.use_template,
        )
    except RuntimeError as exc:
        # LLM not configured
        raise HTTPException(status_code=503, detail=str(exc)) from exc


@router.get("/{application_id}/autofill-plan", response_model=AutofillPlanView)
async def autofill_plan(
    application_id: uuid_mod.UUID,
    service: ApplyService = Depends(get_apply_service),
) -> AutofillPlanView:
    try:
        return await service.autofill_plan(application_id)
    except ValueError as exc:
        raise HTTPException(status_code=404, detail=str(exc)) from exc


@router.get("/{application_id}/keyword-report", response_model=KeywordReport)
def keyword_report(
    application_id: uuid_mod.UUID,
    language: str = "en",
    service: KeywordReportService = Depends(get_keyword_report_service),
) -> KeywordReport:
    """Which of the posting's keywords the CV contains. No LLM involved."""
    return service.build(application_id, language=language)


@router.get("/{application_id}/cv.pdf")
async def download_cv_pdf(
    application_id: uuid_mod.UUID,
    optimization_id: uuid_mod.UUID | None = None,
    original: bool = False,
    language: str = "en",
    service: ApplyService = Depends(get_apply_service),
) -> StreamingResponse:
    """Compile a CV PDF for this application.

    Default behaviour returns the latest *optimized* CV. Pass `?original=true`
    to compile the untouched profile CV (in `language`, default `en`), which
    is useful before any optimization has been run.
    """
    try:
        pdf = await service.compile_cv_pdf(
            application_id,
            optimization_id=optimization_id,
            original=original,
            language=language,
        )
    except ValueError as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc
    except LatexCompileError as exc:
        raise HTTPException(status_code=500, detail=f"LaTeX compile failed: {exc}") from exc
    suffix = "original" if original else "tailored"
    return StreamingResponse(
        iter([pdf]),
        media_type="application/pdf",
        headers={
            "Content-Disposition": f'attachment; filename="cv_{suffix}_{application_id}.pdf"',
        },
    )


@router.get("/{application_id}/quality")
async def inspect_application_quality(
    application_id: uuid_mod.UUID,
    apply_service: ApplyService = Depends(get_apply_service),
    packet_service: ApplicationPacketService = Depends(get_packet_service),
) -> dict[str, object]:
    """Compile and inspect both application PDFs before external submission."""
    packet = packet_service.latest(application_id)
    if packet is None:
        raise HTTPException(status_code=409, detail="Create a review packet first")
    try:
        cv_pdf = await apply_service.compile_cv_pdf(application_id)
        letter_pdf = await apply_service.compile_cover_letter_pdf(application_id)
    except ValueError as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc
    cv = inspect_pdf(cv_pdf)
    letter = inspect_pdf(letter_pdf)
    return {
        "packet_id": packet.id,
        "packet_state": packet.state,
        "quality_report": packet.quality_report,
        "cv_pdf": PdfInspection.model_validate(cv).model_dump(mode="json"),
        "cover_letter_pdf": PdfInspection.model_validate(letter).model_dump(mode="json"),
        "ready": packet.quality_report.ready
        and cv.valid
        and letter.valid
        and cv.has_text_layer
        and letter.has_text_layer,
    }


@router.get("/{application_id}/cover-letter.pdf")
async def download_cover_letter_pdf(
    application_id: uuid_mod.UUID,
    cover_letter_id: uuid_mod.UUID | None = None,
    service: ApplyService = Depends(get_apply_service),
) -> StreamingResponse:
    try:
        pdf = await service.compile_cover_letter_pdf(
            application_id, cover_letter_id=cover_letter_id
        )
    except ValueError as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc
    except LatexCompileError as exc:
        raise HTTPException(status_code=500, detail=f"LaTeX compile failed: {exc}") from exc
    return StreamingResponse(
        iter([pdf]),
        media_type="application/pdf",
        headers={
            "Content-Disposition": f'attachment; filename="cover_letter_{application_id}.pdf"'
        },
    )


@router.get("/{application_id}/bundle.zip")
async def download_bundle(
    application_id: uuid_mod.UUID,
    service: ApplyService = Depends(get_apply_service),
) -> StreamingResponse:
    try:
        zip_bytes = await service.build_bundle(application_id)
    except ValueError as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc
    except LatexCompileError as exc:
        raise HTTPException(status_code=500, detail=f"LaTeX compile failed: {exc}") from exc
    return StreamingResponse(
        iter([zip_bytes]),
        media_type="application/zip",
        headers={"Content-Disposition": f'attachment; filename="application_{application_id}.zip"'},
    )


@router.post("/{application_id}/mark-applied", response_model=ApplicationAggregate)
async def mark_applied(
    application_id: uuid_mod.UUID,
    apply_service: ApplyService = Depends(get_apply_service),
    app_service: ApplicationService = Depends(get_application_service),
) -> ApplicationAggregate:
    try:
        await apply_service.mark_applied(application_id)
        return app_service.get(application_id)
    except InvalidStatusTransitionError as exc:
        # e.g. the tracked application is already terminal (accepted/rejected):
        # a conflict with its current state, not a missing resource.
        raise HTTPException(status_code=409, detail=str(exc)) from exc
    except ApplicationPacketNotReadyError as exc:
        raise HTTPException(status_code=409, detail=str(exc)) from exc
    except ValueError as exc:
        raise HTTPException(status_code=404, detail=str(exc)) from exc
