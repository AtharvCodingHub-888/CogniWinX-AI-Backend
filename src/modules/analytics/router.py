"""Analytics and evaluation API routes."""

from __future__ import annotations

from typing import Annotated

from fastapi import APIRouter, Depends

from src.config.gemini import get_gemini_client
from src.middleware.require_auth import require_auth
from src.modules.embedding.qdrant_service import QdrantService
from src.modules.graph.service import GraphService
from src.repositories.documents import DocumentsRepository
from src.repositories.upload_jobs import UploadJobsRepository
from src.services.evaluation_service import EvaluationService
from src.types import ApiSuccessResponse, AuthUser, JobStatus

router = APIRouter(prefix="/api/v1", tags=["analytics"])


@router.get("/analytics/ingestion-stats", response_model=ApiSuccessResponse)
async def ingestion_stats(
    user: Annotated[AuthUser, Depends(require_auth)],
) -> ApiSuccessResponse:
    import asyncio

    from src.repositories.user_stats import UserStatsRepository
    stats_repo = UserStatsRepository()

    jobs = UploadJobsRepository()

    async def _safe(coro, default=0, timeout=5.0):
        try:
            return await asyncio.wait_for(coro, timeout=timeout)
        except Exception:
            return default

    import time
    from src.config.logging_config import get_logger
    logger = get_logger(__name__)
    
    t0 = time.perf_counter()
    
    # failed and pending jobs are fast queries, always calculate live
    failed_jobs, pending_jobs = await asyncio.gather(
        _safe(jobs.count_by_user(user.uid, JobStatus.FAILED.value), 0),
        _safe(jobs.count_by_user(user.uid, JobStatus.PENDING.value), 0),
    )
    t1 = time.perf_counter()

    stats = await stats_repo.get_stats(user.uid)
    t2 = time.perf_counter()
    
    if not stats or ("total_chunks" not in stats and "total_documents" not in stats):
        documents = DocumentsRepository()
        qdrant = QdrantService()
        graph = GraphService()
        
        (
            total_docs,
            completed,
            chunk_count,
            entity_count,
            relationship_count,
        ) = await asyncio.gather(
            _safe(documents.count_by_user(user.uid), 0),
            _safe(documents.count_by_user(user.uid, JobStatus.COMPLETED.value), 0),
            _safe(qdrant.count_by_user(user.uid), 0),
            _safe(graph.count_entities(user.uid), 0),
            _safe(graph.count_relationships(user.uid), 0),
        )
        stats = {
            "total_documents": total_docs,
            "completed_documents": completed,
            "total_chunks": chunk_count,
            "total_entities": entity_count,
            "total_relationships": relationship_count,
        }
        await stats_repo.increment_stats(user.uid, docs=total_docs, completed_docs=completed, chunks=chunk_count, entities=entity_count, relationships=relationship_count)
    t3 = time.perf_counter()

    logger.info("ingestion-stats timing",
                jobs_ms=(t1-t0)*1000,
                stats_get_ms=(t2-t1)*1000,
                stats_fallback_ms=(t3-t2)*1000,
                total_ms=(t3-t0)*1000)

    return ApiSuccessResponse(
        data={
            "total_documents": stats.get("total_documents", 0),
            "completed_documents": stats.get("completed_documents", 0),
            "failed_jobs": failed_jobs,
            "pending_jobs": pending_jobs,
            "total_chunks": stats.get("total_chunks", 0),
            "total_entities": stats.get("total_entities", 0),
            "total_relationships": stats.get("total_relationships", 0),
        }
    )


@router.get("/analytics/query-stats", response_model=ApiSuccessResponse)
async def query_stats(
    user: Annotated[AuthUser, Depends(require_auth)],
) -> ApiSuccessResponse:
    from src.repositories.query_logs import QueryLogsRepository

    query_logs_repo = QueryLogsRepository()
    user_query_stats = await query_logs_repo.get_stats_by_user(user.uid)

    try:
        gemini = get_gemini_client()
        gemini_stats = gemini.get_stats()
    except Exception:
        gemini_stats = {
            "gemini_calls": 0,
            "total_input_tokens": 0,
            "total_output_tokens": 0,
            "total_latency_ms": 0,
            "model": "gemini-2.0-flash",
        }

    combined_stats = {
        **user_query_stats,
        **gemini_stats,
    }
    return ApiSuccessResponse(data=combined_stats)


@router.post("/evaluation/run", response_model=ApiSuccessResponse)
async def run_evaluation(
    user: Annotated[AuthUser, Depends(require_auth)],
) -> ApiSuccessResponse:
    service = EvaluationService()
    result = await service.run_evaluation(user.uid)
    return ApiSuccessResponse(data=result)
