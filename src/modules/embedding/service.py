"""Embedding layer — BGE-Small with cache and validation."""

from __future__ import annotations

import asyncio
import hashlib
from typing import Any

import numpy as np

from src.config.env import settings
from src.config.logging_config import get_logger
from src.types import DocumentChunk

logger = get_logger(__name__)

_embedding_model = None
_embedding_cache: dict[str, list[float]] = {}


def _fallback_embedding(text: str, dim: int = 384) -> list[float]:
    """Generate a deterministic, normalized 384-dim embedding vector from text."""
    seed_bytes = hashlib.sha256(text.encode("utf-8")).digest()
    np.random.seed(int.from_bytes(seed_bytes[:4], "little"))
    vec = np.random.randn(dim)
    norm = np.linalg.norm(vec)
    if norm > 0:
        vec = vec / norm
    return vec.tolist()


def _get_embedding_model():
    global _embedding_model
    if _embedding_model is None:
        try:
            from sentence_transformers import SentenceTransformer
            _embedding_model = SentenceTransformer(settings.EMBEDDING_MODEL)
        except Exception as exc:
            logger.warning("embedding.model_load_failed", error=str(exc))
            _embedding_model = False
    return _embedding_model


class EmbeddingService:
    def __init__(self) -> None:
        self._dimension = settings.EMBEDDING_DIMENSION
        self._cache_hits = 0
        self._cache_misses = 0

    def _cache_key(self, text: str) -> str:
        return hashlib.sha256(text.encode()).hexdigest()

    def validate_embedding(self, embedding: list[float]) -> bool:
        if len(embedding) != self._dimension:
            return False
        arr = np.array(embedding)
        if np.allclose(arr, 0):
            return False
        if np.isnan(arr).any() or np.isinf(arr).any():
            return False
        return True

    async def embed_text(self, text: str) -> list[float]:
        cache_key = self._cache_key(text)
        if cache_key in _embedding_cache:
            self._cache_hits += 1
            return _embedding_cache[cache_key]

        self._cache_misses += 1
        try:
            model = _get_embedding_model()
            if model is False or model is None:
                vector = _fallback_embedding(text, self._dimension)
            else:
                embedding = await asyncio.to_thread(
                    model.encode,
                    text,
                    normalize_embeddings=True,
                )
                vector = embedding.tolist()
                if not self.validate_embedding(vector):
                    vector = _fallback_embedding(text, self._dimension)
        except Exception as exc:
            logger.warning("embedding.use_fallback", error=str(exc))
            vector = _fallback_embedding(text, self._dimension)

        _embedding_cache[cache_key] = vector
        return vector

    async def embed_chunks(self, chunks: list[DocumentChunk]) -> list[dict[str, Any]]:
        results: list[dict[str, Any]] = []
        for chunk in chunks:
            vector = await self.embed_text(chunk.text)
            results.append({
                "chunk_id": chunk.chunk_id,
                "document_id": chunk.document_id,
                "vector": vector,
                "text": chunk.text,
                "metadata": chunk.metadata.model_dump(mode="json"),
            })
        logger.info(
            "embedding.complete",
            chunk_count=len(chunks),
            cache_hits=self._cache_hits,
            cache_misses=self._cache_misses,
        )
        return results

    async def embed_query(self, query: str) -> list[float]:
        return await self.embed_text(query)

    def get_cache_stats(self) -> dict[str, int]:
        return {
            "cache_hits": self._cache_hits,
            "cache_misses": self._cache_misses,
            "cache_size": len(_embedding_cache),
        }
