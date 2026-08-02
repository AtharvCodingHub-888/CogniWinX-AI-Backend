"""Query orchestration — full RAG pipeline."""

from __future__ import annotations

import time
from typing import Any

from src.config.logging_config import get_logger
from src.modules.citation.service import CitationEngine
from src.modules.confidence.service import ConfidenceEngine
from src.modules.generation.service import GenerationService
from src.modules.guard.service import HallucinationGuard
from src.modules.response.service import ResponseBuilder
from src.modules.retrieval.service import HybridRetriever
from src.types import QueryResponse

from src.repositories.query_logs import QueryLogsRepository

logger = get_logger(__name__)


class QueryService:
    def __init__(self) -> None:
        self._retriever = HybridRetriever()
        self._generator = GenerationService()
        self._guard = HallucinationGuard()
        self._citation = CitationEngine()
        self._confidence = ConfidenceEngine()
        self._response_builder = ResponseBuilder()
        self._query_logs = QueryLogsRepository()

    async def process_query(
        self,
        question: str,
        user_id: str,
        top_k: int = 10,
    ) -> QueryResponse:
        start = time.perf_counter()
        latency: dict[str, float] = {}

        t0 = time.perf_counter()
        chunks, graph_context = await self._retriever.retrieve(question, user_id, top_k)
        latency["retrieval_ms"] = (time.perf_counter() - t0) * 1000

        if not chunks:
            response = self._response_builder.build_low_confidence_response(
                reason="No relevant evidence retrieved above confidence threshold",
                chunks=chunks,
                graph_context=graph_context,
            )
            await self._query_logs.log_query(
                user_id=user_id,
                question=question,
                confidence_score=0.0,
                total_latency_ms=(time.perf_counter() - start) * 1000,
                status="low_confidence",
            )
            return response

        t1 = time.perf_counter()
        generation = await self._generator.generate_answer(question, chunks, graph_context)
        latency["generation_ms"] = (time.perf_counter() - t1) * 1000

        t2 = time.perf_counter()
        guard_result = await self._guard.validate(
            answer=generation["answer"],
            chunks=chunks,
            graph_context=graph_context,
            cited_source_indices=generation.get("cited_sources", []),
            llm_confidence=generation.get("confidence", 0.0),
        )
        latency["guard_ms"] = (time.perf_counter() - t2) * 1000

        citations = self._citation.build_citations(
            answer=generation["answer"],
            chunks=chunks,
            cited_source_indices=generation.get("cited_sources", []),
        )

        citation_coverage = len(citations) / max(len(chunks[:3]), 1)
        citation_coverage = min(1.0, citation_coverage)

        confidence = self._confidence.compute(
            chunks=chunks,
            graph_context=graph_context,
            llm_confidence=generation.get("confidence", 0.0),
            citations=citations,
            citation_coverage=citation_coverage,
        )

        latency["total_ms"] = (time.perf_counter() - start) * 1000

        if not guard_result["passed"]:
            response = self._response_builder.build_query_response(
                answer=generation["answer"],
                confidence=confidence,
                citations=citations,
                graph_context=graph_context,
                reasoning=generation.get("reasoning", []),
                status=guard_result["status"],
                rejection_reason=guard_result["reason"],
                metadata={"latency": latency, "guard_checks": guard_result["checks"]},
            )
        else:
            response = self._response_builder.build_query_response(
                answer=generation["answer"],
                confidence=confidence,
                citations=citations,
                graph_context=graph_context,
                reasoning=generation.get("reasoning", []),
                status="success",
                metadata={"latency": latency},
            )

        conf_score = getattr(confidence, "overall_score", 0.8)
        await self._query_logs.log_query(
            user_id=user_id,
            question=question,
            confidence_score=conf_score,
            total_latency_ms=latency["total_ms"],
            status=response.status,
        )
        return response
