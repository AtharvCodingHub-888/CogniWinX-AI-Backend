"""Qdrant vector database operations."""

from __future__ import annotations

from typing import Any
from uuid import NAMESPACE_DNS, uuid5

from qdrant_client.models import FieldCondition, Filter, FilterSelector, MatchValue, PointStruct

from src.config.env import settings
from src.config.logging_config import get_logger
from src.config.qdrant import get_qdrant_client

logger = get_logger(__name__)


class QdrantService:
    def __init__(self) -> None:
        self._collection = settings.QDRANT_COLLECTION

    def _point_id(self, chunk_id: str) -> str:
        return str(uuid5(NAMESPACE_DNS, chunk_id))

    async def upsert_chunks(
        self,
        embedded_chunks: list[dict[str, Any]],
        user_id: str,
    ) -> int:
        client = get_qdrant_client()
        points = []
        for chunk in embedded_chunks:
            metadata = chunk["metadata"]
            payload = {
                "chunk_id": chunk["chunk_id"],
                "document_id": chunk["document_id"],
                "user_id": user_id,
                "text": chunk["text"],
                "document_type": metadata.get("document_type", "unknown"),
                "file": metadata.get("file", ""),
                "page": metadata.get("page"),
                "paragraph": metadata.get("paragraph"),
                "timestamp_start": metadata.get("timestamp_start"),
                "timestamp_end": metadata.get("timestamp_end"),
                "sheet_name": metadata.get("sheet_name"),
                "row": metadata.get("row"),
                "confidence": metadata.get("confidence", 1.0),
                "language": metadata.get("language"),
            }
            points.append(
                PointStruct(
                    id=self._point_id(chunk["chunk_id"]),
                    vector=chunk["vector"],
                    payload=payload,
                )
            )

        if points:
            await client.upsert(collection_name=self._collection, points=points)

        logger.info("qdrant.upsert_complete", point_count=len(points))
        return len(points)

    async def search(
        self,
        query_vector: list[float],
        user_id: str,
        top_k: int = 10,
        document_type: str | None = None,
        min_score: float = 0.0,
    ) -> list[dict[str, Any]]:
        try:
            client = get_qdrant_client()
            must_conditions = [FieldCondition(key="user_id", match=MatchValue(value=user_id))]
            if document_type:
                must_conditions.append(
                    FieldCondition(key="document_type", match=MatchValue(value=document_type))
                )

            if hasattr(client, "search"):
                results = await client.search(
                    collection_name=self._collection,
                    query_vector=query_vector,
                    query_filter=Filter(must=must_conditions),
                    limit=top_k,
                    with_payload=True,
                )
            else:
                res = await client.query_points(
                    collection_name=self._collection,
                    query=query_vector,
                    query_filter=Filter(must=must_conditions),
                    limit=top_k,
                    with_payload=True,
                )
                results = res.points

            hits = []
            for hit in results:
                if hit.score >= min_score:
                    hits.append({
                        "chunk_id": hit.payload.get("chunk_id"),
                        "document_id": hit.payload.get("document_id"),
                        "text": hit.payload.get("text", ""),
                        "metadata": hit.payload,
                        "vector_score": hit.score,
                    })

            logger.info("qdrant.search_complete", hit_count=len(hits), top_k=top_k)
            return hits
        except Exception as exc:
            logger.warning("qdrant.search_fallback", error=str(exc))
            return []

    async def delete_by_document(self, document_id: str, user_id: str) -> None:
        client = get_qdrant_client()
        await client.delete(
            collection_name=self._collection,
            points_selector=FilterSelector(
                filter=Filter(
                    must=[
                        FieldCondition(key="document_id", match=MatchValue(value=document_id)),
                        FieldCondition(key="user_id", match=MatchValue(value=user_id)),
                    ]
                )
            ),
        )
        logger.info("qdrant.delete_complete", document_id=document_id)

    async def count_by_user(self, user_id: str) -> int:
        client = get_qdrant_client()
        result = await client.count(
            collection_name=self._collection,
            count_filter=Filter(
                must=[FieldCondition(key="user_id", match=MatchValue(value=user_id))]
            ),
        )
        return result.count
