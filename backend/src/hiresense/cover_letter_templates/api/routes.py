from __future__ import annotations

import asyncio
import uuid
from pathlib import Path

from fastapi import APIRouter, Depends, HTTPException, Request, UploadFile, status

from hiresense.cover_letter_templates.api.dependencies import get_template_service
from hiresense.cover_letter_templates.api.schemas import (
    CreateCoverLetterTemplateRequest,
    UpdateCoverLetterTemplateRequest,
)
from hiresense.cover_letter_templates.domain.letter_importer import LetterImporter
from hiresense.cover_letter_templates.domain.models import CoverLetterTemplate
from hiresense.cover_letter_templates.domain.services import CoverLetterTemplateService
from hiresense.identity.api.dependencies import require_auth
from hiresense.shared.kernel import LetterParts, Page, PageParams, get_wide_page_params

router = APIRouter(
    prefix="/cover-letter-templates",
    tags=["cover-letter-templates"],
    dependencies=[Depends(require_auth)],
)


@router.get("", response_model=Page[CoverLetterTemplate])
def list_templates(
    page: PageParams = Depends(get_wide_page_params),
    service: CoverLetterTemplateService = Depends(get_template_service),
) -> Page[CoverLetterTemplate]:
    rows = service.list(limit=page.limit, offset=page.offset)
    return Page[CoverLetterTemplate].of(rows, total=service.count(), params=page)


@router.post("", response_model=CoverLetterTemplate, status_code=201)
def create_template(
    body: CreateCoverLetterTemplateRequest,
    service: CoverLetterTemplateService = Depends(get_template_service),
) -> CoverLetterTemplate:
    try:
        return service.create(**body.model_dump())
    except ValueError as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc


@router.post("/import", response_model=LetterParts)
async def import_letter(request: Request, file: UploadFile) -> LetterParts:
    """Read a letter file into template parts for review. Saves nothing."""
    max_bytes = request.app.state.settings.max_upload_bytes
    content = await file.read(max_bytes + 1)
    if len(content) > max_bytes:
        raise HTTPException(
            status_code=413,
            detail=f"File too large. Maximum size: {max_bytes // (1024 * 1024)} MB",
        )
    extension = Path(file.filename or "").suffix.lower()
    try:
        return await asyncio.to_thread(LetterImporter().parse, content, extension)
    except ValueError as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc


@router.patch("/{template_id}", response_model=CoverLetterTemplate)
def update_template(
    template_id: uuid.UUID,
    body: UpdateCoverLetterTemplateRequest,
    service: CoverLetterTemplateService = Depends(get_template_service),
) -> CoverLetterTemplate:
    try:
        updated = service.update(template_id, body.model_dump(exclude_unset=True))
    except ValueError as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc
    if updated is None:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Template not found")
    return updated


@router.delete("/{template_id}", status_code=204)
def delete_template(
    template_id: uuid.UUID,
    service: CoverLetterTemplateService = Depends(get_template_service),
) -> None:
    if not service.delete(template_id):
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Template not found")
