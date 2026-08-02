"""Query API routes."""

from __future__ import annotations

from typing import Annotated

from fastapi import APIRouter, Depends
from pydantic import BaseModel, Field

from src.config.env import settings
from src.config.logging_config import get_logger
from src.middleware.require_auth import require_auth
from src.modules.query.service import QueryService
from src.modules.response.service import ResponseBuilder
from src.types import ApiSuccessResponse, AuthUser

logger = get_logger(__name__)
router = APIRouter(prefix="/api/v1", tags=["query"])


class QueryRequest(BaseModel):
    question: str = Field(..., min_length=3, max_length=2000)
    top_k: int = Field(default=settings.VECTOR_TOP_K, ge=1, le=50)


def get_query_service() -> QueryService:
    return QueryService()


@router.post("/query", response_model=ApiSuccessResponse)
async def query(
    body: QueryRequest,
    user: Annotated[AuthUser, Depends(require_auth)],
    query_service: QueryService = Depends(get_query_service),
) -> ApiSuccessResponse:
    logger.info("api.query", user_id=user.uid, question_length=len(body.question))
    response = await query_service.process_query(
        question=body.question,
        user_id=user.uid,
        top_k=body.top_k,
    )
    builder = ResponseBuilder()
    return ApiSuccessResponse(data=builder.to_api_dict(response))
