"""Response builder — final JSON assembly."""

from __future__ import annotations

from typing import Any

from src.config.env import settings
from src.config.logging_config import get_logger
from src.types import (
    Citation,
    ConfidenceBreakdown,
    GraphContext,
    QueryResponse,
    RetrievedChunk,
)

logger = get_logger(__name__)


class ResponseBuilder:
    def build_query_response(
        self,
        answer: str,
        confidence: ConfidenceBreakdown,
        citations: list[Citation],
        graph_context: GraphContext,
        reasoning: list[str],
        status: str = "success",
        rejection_reason: str | None = None,
        metadata: dict[str, Any] | None = None,
    ) -> QueryResponse:
        response = QueryResponse(
            answer=answer,
            confidence=confidence,
            sources=citations,
            knowledge_graph_context=graph_context,
            reasoning_trace=reasoning,
            metadata=metadata or {},
            status=status,  # type: ignore[arg-type]
            rejection_reason=rejection_reason,
        )
        logger.info("response.built", status=status, confidence=confidence.overall)
        return response

    def build_low_confidence_response(
        self,
        reason: str,
        chunks: list[RetrievedChunk],
        graph_context: GraphContext,
        partial_answer: str = "",
    ) -> QueryResponse:
        return QueryResponse(
            answer=partial_answer or "insufficient evidence to answer",
            confidence=ConfidenceBreakdown(overall=0.0),
            sources=[],
            knowledge_graph_context=graph_context,
            reasoning_trace=[reason],
            status="low_confidence",
            rejection_reason=reason,
            metadata={"retrieved_chunk_count": len(chunks)},
        )

    def to_api_dict(self, response: QueryResponse) -> dict[str, Any]:
        return {
            "answer": response.answer,
            "confidence": response.confidence.model_dump(),
            "sources": [s.model_dump() for s in response.sources],
            "knowledge_graph_context": response.knowledge_graph_context.model_dump(),
            "reasoning_trace": response.reasoning_trace,
            "metadata": response.metadata,
            "status": response.status,
            "rejection_reason": response.rejection_reason,
        }
