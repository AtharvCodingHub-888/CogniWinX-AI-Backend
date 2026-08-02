"""Firestore repository for user ingestion stats with in-memory fallback."""

from __future__ import annotations

from typing import Any

from src.config.firestore import get_firestore, is_firestore_available, run_firestore
from src.config.logging_config import get_logger

logger = get_logger(__name__)

_memory_stats: dict[str, dict[str, int]] = {}


class UserStatsRepository:
    COLLECTION = "user_stats"

    async def get_stats(self, uid: str) -> dict[str, int]:
        if is_firestore_available():
            try:
                db = get_firestore()

                def _get() -> dict[str, int] | None:
                    doc = db.collection(self.COLLECTION).document(uid).get()
                    return doc.to_dict() if doc.exists else None

                res = await run_firestore(_get)
                if res is not None:
                    _memory_stats[uid] = res
                    return res
            except Exception as exc:
                logger.warning("user_stats_repo.get_failed", uid=uid, error=str(exc), exc_info=True)

        return _memory_stats.get(
            uid,
            {
                "total_documents": 0,
                "completed_documents": 0,
                "total_chunks": 0,
                "total_entities": 0,
                "total_relationships": 0,
            }
        )

    async def increment_stats(
        self,
        uid: str,
        docs: int = 0,
        completed_docs: int = 0,
        chunks: int = 0,
        entities: int = 0,
        relationships: int = 0,
    ) -> None:
        # Update memory
        if uid not in _memory_stats:
            _memory_stats[uid] = {
                "total_documents": 0,
                "completed_documents": 0,
                "total_chunks": 0,
                "total_entities": 0,
                "total_relationships": 0,
            }
            
        # In memory it's just normal addition
        _memory_stats[uid]["total_documents"] += docs
        _memory_stats[uid]["completed_documents"] += completed_docs
        _memory_stats[uid]["total_chunks"] += chunks
        _memory_stats[uid]["total_entities"] += entities
        _memory_stats[uid]["total_relationships"] += relationships

        if is_firestore_available():
            try:
                db = get_firestore()
                from google.cloud import firestore

                def _increment() -> None:
                    updates = {}
                    if docs: updates["total_documents"] = firestore.Increment(docs)
                    if completed_docs: updates["completed_documents"] = firestore.Increment(completed_docs)
                    if chunks: updates["total_chunks"] = firestore.Increment(chunks)
                    if entities: updates["total_entities"] = firestore.Increment(entities)
                    if relationships: updates["total_relationships"] = firestore.Increment(relationships)
                    
                    if updates:
                        # set with merge=True will create document if not exists and increment fields
                        db.collection(self.COLLECTION).document(uid).set(updates, merge=True)

                await run_firestore(_increment)
            except Exception as exc:
                logger.warning("user_stats_repo.increment_failed", uid=uid, error=str(exc), exc_info=True)
