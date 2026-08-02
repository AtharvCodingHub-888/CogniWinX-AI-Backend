"""Confidence scoring engine.

Weighting (design decision documented per PRD Section 6.19):
- Retrieval score: 30%
- Embedding similarity: 25%
- Graph score: 15%
- LLM self-reported confidence: 15%
- Citation coverage: 15%
"""

from __future__ import annotations

from src.config.logging_config import get_logger
from src.types import Citation, ConfidenceBreakdown, GraphContext, RetrievedChunk

logger = get_logger(__name__)

RETRIEVAL_WEIGHT = 0.30
EMBEDDING_WEIGHT = 0.25
GRAPH_WEIGHT = 0.15
LLM_WEIGHT = 0.15
CITATION_WEIGHT = 0.15


class ConfidenceEngine:
    def compute(
        self,
        chunks: list[RetrievedChunk],
        graph_context: GraphContext,
        llm_confidence: float,
        citations: list[Citation],
        citation_coverage: float,
    ) -> ConfidenceBreakdown:
        retrieval_score = self._avg_retrieval_score(chunks)
        embedding_similarity = self._avg_embedding_score(chunks)
        graph_score = graph_context.graph_score

        overall = (
            RETRIEVAL_WEIGHT * retrieval_score
            + EMBEDDING_WEIGHT * embedding_similarity
            + GRAPH_WEIGHT * graph_score
            + LLM_WEIGHT * llm_confidence
            + CITATION_WEIGHT * citation_coverage
        )

        breakdown = ConfidenceBreakdown(
            retrieval_score=retrieval_score,
            embedding_similarity=embedding_similarity,
            graph_score=graph_score,
            llm_confidence=llm_confidence,
            citation_coverage=citation_coverage,
            overall=min(1.0, max(0.0, overall)),
        )

        logger.info("confidence.computed", overall=breakdown.overall)
        return breakdown

    def _avg_retrieval_score(self, chunks: list[RetrievedChunk]) -> float:
        if not chunks:
            return 0.0
        return sum(c.combined_score for c in chunks) / len(chunks)

    def _avg_embedding_score(self, chunks: list[RetrievedChunk]) -> float:
        if not chunks:
            return 0.0
        return sum(c.vector_score for c in chunks) / len(chunks)
