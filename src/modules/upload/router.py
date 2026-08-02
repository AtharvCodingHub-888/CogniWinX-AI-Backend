"""Document and upload API routes."""

from __future__ import annotations

from typing import Annotated

from fastapi import APIRouter, Depends, File, Form, Request, UploadFile, status
from pydantic import BaseModel

from src.middleware.exceptions import NotFoundError
from src.middleware.rate_limit import limiter
from src.middleware.require_auth import require_auth
from src.modules.embedding.qdrant_service import QdrantService
from src.modules.graph.service import GraphService
from src.modules.upload.service import UploadService
from src.repositories.documents import DocumentsRepository
from src.types import ApiSuccessResponse, AuthUser, PaginationMeta
from src.utils.ownership_check import assert_ownership

router = APIRouter(prefix="/api/v1/documents", tags=["documents"])


class JobStatusResponse(BaseModel):
    job_id: str
    status: str
    stage: str
    progress: float
    document_id: str | None = None
    error_message: str | None = None


def get_upload_service() -> UploadService:
    return UploadService()


def get_documents_repository() -> DocumentsRepository:
    return DocumentsRepository()


@router.post("/upload", status_code=status.HTTP_202_ACCEPTED, response_model=ApiSuccessResponse)
@limiter.limit("10/minute")
async def upload_document(
    request: Request,
    file: Annotated[UploadFile, File()],
    user: Annotated[AuthUser, Depends(require_auth)],
    source_system: Annotated[str | None, Form()] = None,
    upload_service: UploadService = Depends(get_upload_service),
) -> ApiSuccessResponse:
    content = await file.read()
    job = await upload_service.create_upload_job(
        user_id=user.uid,
        filename=file.filename or "unknown",
        content=content,
        content_type=file.content_type,
        source_system=source_system,
    )
    return ApiSuccessResponse(
        data={
            "job_id": job.job_id,
            "status": job.status.value,
            "message": "Upload accepted for processing",
        }
    )


@router.get("/jobs/{job_id}", response_model=ApiSuccessResponse)
async def get_job_status(
    job_id: str,
    user: Annotated[AuthUser, Depends(require_auth)],
    upload_service: UploadService = Depends(get_upload_service),
) -> ApiSuccessResponse:
    job = await upload_service.get_job(job_id, user.uid)
    if job is None:
        raise NotFoundError("Job not found")
    return ApiSuccessResponse(
        data=JobStatusResponse(
            job_id=job.job_id,
            status=job.status.value,
            stage=job.stage,
            progress=job.progress,
            document_id=job.document_id,
            error_message=job.error_message,
        ).model_dump()
    )


@router.get("", response_model=ApiSuccessResponse)
async def list_documents(
    user: Annotated[AuthUser, Depends(require_auth)],
    page: int = 1,
    limit: int = 20,
    documents: DocumentsRepository = Depends(get_documents_repository),
) -> ApiSuccessResponse:
    skip = (page - 1) * limit
    docs, total = await documents.list_by_user(user.uid, skip, limit)
    return ApiSuccessResponse(
        data=docs,
        pagination=PaginationMeta(
            total=total,
            page=page,
            limit=limit,
            total_pages=(total + limit - 1) // limit if limit > 0 else 0,
        ),
    )


@router.get("/{document_id}", response_model=ApiSuccessResponse)
async def get_document(
    document_id: str,
    user: Annotated[AuthUser, Depends(require_auth)],
    documents: DocumentsRepository = Depends(get_documents_repository),
) -> ApiSuccessResponse:
    doc = await documents.get_by_id(document_id, user.uid)
    assert_ownership(doc, user.uid)
    return ApiSuccessResponse(data=doc)


@router.delete("/{document_id}", response_model=ApiSuccessResponse)
async def delete_document(
    document_id: str,
    user: Annotated[AuthUser, Depends(require_auth)],
    documents: DocumentsRepository = Depends(get_documents_repository),
) -> ApiSuccessResponse:
    doc = await documents.get_by_id(document_id, user.uid)
    assert_ownership(doc, user.uid)

    await QdrantService().delete_by_document(document_id, user.uid)
    await GraphService().delete_by_document(document_id, user.uid)
    await documents.delete(document_id, user.uid)

    return ApiSuccessResponse(data={"message": "Document deleted", "document_id": document_id})


upload_alias_router = APIRouter(prefix="/api/v1", tags=["upload"])


@upload_alias_router.post("/upload", status_code=status.HTTP_202_ACCEPTED, response_model=ApiSuccessResponse)
@limiter.limit("10/minute")
async def upload_document_alias(
    request: Request,
    file: Annotated[UploadFile, File()],
    user: Annotated[AuthUser, Depends(require_auth)],
    source_system: Annotated[str | None, Form()] = None,
    upload_service: UploadService = Depends(get_upload_service),
) -> ApiSuccessResponse:
    return await upload_document(request, file, user, source_system, upload_service)


@upload_alias_router.get("/upload/{job_id}", response_model=ApiSuccessResponse)
@upload_alias_router.get("/upload/jobs/{job_id}", response_model=ApiSuccessResponse)
async def get_job_status_alias(
    job_id: str,
    user: Annotated[AuthUser, Depends(require_auth)],
    upload_service: UploadService = Depends(get_upload_service),
) -> ApiSuccessResponse:
    return await get_job_status(job_id, user, upload_service)
