"""Graph API routes."""

from __future__ import annotations

from typing import Annotated

from fastapi import APIRouter, Depends, Query

from src.config.logging_config import get_logger
from src.middleware.exceptions import NotFoundError
from src.middleware.require_auth import require_auth
from src.modules.graph.service import GraphService
from src.types import ApiSuccessResponse, AuthUser

logger = get_logger(__name__)
router = APIRouter(prefix="/api/v1/graph", tags=["graph"])


def get_graph_service() -> GraphService:
    return GraphService()


@router.get("/entity/{entity_id}", response_model=ApiSuccessResponse)
async def get_entity(
    entity_id: str,
    user: Annotated[AuthUser, Depends(require_auth)],
    graph_service: GraphService = Depends(get_graph_service),
) -> ApiSuccessResponse:
    entity = await graph_service.get_entity_by_id(entity_id, user.uid)
    if entity is None:
        raise NotFoundError("Entity not found")
    return ApiSuccessResponse(data=entity)


@router.get("/search", response_model=ApiSuccessResponse)
async def search_graph(
    user: Annotated[AuthUser, Depends(require_auth)],
    q: str = Query(default="", min_length=0),
    limit: int = Query(default=20, ge=1, le=100),
    graph_service: GraphService = Depends(get_graph_service),
) -> ApiSuccessResponse:
    entities = await graph_service.search_entities(q, user.uid, limit)
    return ApiSuccessResponse(data=entities)


@router.get("/relationships", response_model=ApiSuccessResponse)
async def get_relationships(
    user: Annotated[AuthUser, Depends(require_auth)],
    entity_id: str | None = None,
    limit: int = Query(default=50, ge=1, le=200),
    graph_service: GraphService = Depends(get_graph_service),
) -> ApiSuccessResponse:
    relationships = await graph_service.get_relationships(entity_id, user.uid, limit)
    return ApiSuccessResponse(data=relationships)


@router.get("/data", response_model=ApiSuccessResponse)
async def get_graph_data(
    user: Annotated[AuthUser, Depends(require_auth)],
    limit: int = Query(default=100, ge=1, le=500),
    graph_service: GraphService = Depends(get_graph_service),
) -> ApiSuccessResponse:
    data = await graph_service.get_full_graph_data(user.uid, limit)
    return ApiSuccessResponse(data=data)
