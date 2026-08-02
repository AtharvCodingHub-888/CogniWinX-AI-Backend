"""Hybrid retrieval — vector search + graph traversal + merge + rank."""

from __future__ import annotations

import re
from typing import Any

from src.config.env import settings
from src.config.gemini import get_gemini_client
from src.config.logging_config import get_logger
from src.modules.embedding.qdrant_service import QdrantService
from src.modules.embedding.service import EmbeddingService
from src.modules.graph.service import GraphService
from src.types import ChunkMetadata, GraphContext, RetrievedChunk

logger = get_logger(__name__)

VECTOR_WEIGHT = 0.45
GRAPH_WEIGHT = 0.25
RECENCY_WEIGHT = 0.10
SOURCE_CONFIDENCE_WEIGHT = 0.20


class HybridRetriever:
    def __init__(self) -> None:
        self._embedding = EmbeddingService()
        self._qdrant = QdrantService()
        self._graph = GraphService()

    async def retrieve(
        self,
        question: str,
        user_id: str,
        top_k: int = 10,
    ) -> tuple[list[RetrievedChunk], GraphContext]:
        query_vector = await self._embedding.embed_query(question)
        vector_hits = await self._qdrant.search(
            query_vector=query_vector,
            user_id=user_id,
            top_k=top_k,
            min_score=0.0,
        )

        entity_names = self._extract_entity_candidates(question)
        graph_data = await self._graph.graph_search_from_entities(entity_names, user_id)
        graph_context = GraphContext(
            entities=graph_data.get("entities", []),
            relationships=graph_data.get("relationships", []),
            graph_score=self._compute_graph_score(graph_data),
        )

        graph_boost = self._build_graph_boost_map(graph_data)
        retrieved: list[RetrievedChunk] = []

        for hit in vector_hits:
            metadata_raw = hit.get("metadata", {})
            metadata = ChunkMetadata(
                file=metadata_raw.get("file", ""),
                page=metadata_raw.get("page"),
                paragraph=metadata_raw.get("paragraph"),
                timestamp_start=metadata_raw.get("timestamp_start"),
                timestamp_end=metadata_raw.get("timestamp_end"),
                sheet_name=metadata_raw.get("sheet_name"),
                row=metadata_raw.get("row"),
                confidence=metadata_raw.get("confidence", 1.0),
                language=metadata_raw.get("language"),
            )
            chunk_id = hit["chunk_id"]
            graph_score = graph_boost.get(chunk_id, 0.0)
            vector_score = hit.get("vector_score", 0.0)
            source_confidence = metadata.confidence
            recency_score = 0.5

            combined = (
                VECTOR_WEIGHT * vector_score
                + GRAPH_WEIGHT * graph_score
                + RECENCY_WEIGHT * recency_score
                + SOURCE_CONFIDENCE_WEIGHT * source_confidence
            )

            retrieved.append(
                RetrievedChunk(
                    chunk_id=chunk_id,
                    document_id=hit["document_id"],
                    text=hit["text"],
                    metadata=metadata,
                    vector_score=vector_score,
                    graph_score=graph_score,
                    recency_score=recency_score,
                    source_confidence=source_confidence,
                    combined_score=combined,
                )
            )

        retrieved.sort(key=lambda c: c.combined_score, reverse=True)
        filtered = [
            c for c in retrieved
            if c.combined_score >= settings.MIN_RETRIEVAL_CONFIDENCE
        ]

        logger.info(
            "retrieval.complete",
            question_length=len(question),
            vector_hits=len(vector_hits),
            filtered_count=len(filtered),
            graph_entities=len(graph_context.entities),
        )
        return filtered, graph_context

    def _extract_entity_candidates(self, question: str) -> list[str]:
        words = re.findall(r"\b[A-Z][a-zA-Z0-9_-]+\b", question)
        quoted = re.findall(r'"([^"]+)"', question)
        return list(set(words + quoted))

    def _compute_graph_score(self, graph_data: dict[str, Any]) -> float:
        entity_count = len(graph_data.get("entities", []))
        rel_count = len(graph_data.get("relationships", []))
        if entity_count == 0:
            return 0.0
        return min(1.0, (entity_count * 0.1 + rel_count * 0.15))

    def _build_graph_boost_map(self, graph_data: dict[str, Any]) -> dict[str, float]:
        boost: dict[str, float] = {}
        for entity in graph_data.get("entities", []):
            name = entity.get("name", "").lower()
            if name:
                boost[name] = 0.8
        return boost
