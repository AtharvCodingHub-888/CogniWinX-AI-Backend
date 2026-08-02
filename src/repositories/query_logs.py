"""Firestore repository for user RAG query execution logs."""

from __future__ import annotations

from typing import Any
from datetime import datetime, timezone

from src.config.firestore import get_firestore, is_firestore_available, run_firestore
from src.config.logging_config import get_logger

logger = get_logger(__name__)

_memory_query_logs: list[dict[str, Any]] = []

class QueryLogsRepository:
    COLLECTION = "query_logs"

    async def log_query(
        self,
        user_id: str,
        question: str,
        confidence_score: float,
        total_latency_ms: float,
        status: str = "success",
    ) -> None:
        log_entry = {
            "user_id": user_id,
            "question": question,
            "confidence_score": confidence_score,
            "total_latency_ms": total_latency_ms,
            "status": status,
            "created_at": datetime.now(timezone.utc).isoformat(),
        }
        _memory_query_logs.append(log_entry)

        if not is_firestore_available():
            return

        db = get_firestore()

        def _write() -> None:
            db.collection(self.COLLECTION).add(log_entry)

        try:
            await run_firestore(_write)
        except Exception as exc:
            logger.warning("query_logs.write_fallback", error=str(exc))

    async def get_stats_by_user(self, user_id: str) -> dict[str, Any]:
        user_logs = [l for l in _memory_query_logs if l.get("user_id") == user_id]

        if is_firestore_available():
            db = get_firestore()

            def _query() -> list[dict[str, Any]]:
                query = db.collection(self.COLLECTION).where("user_id", "==", user_id)
                return [doc.to_dict() for doc in query.stream()]

            try:
                fs_logs = await run_firestore(_query)
                if fs_logs:
                    user_logs = fs_logs
            except Exception as exc:
                logger.warning("query_logs.get_stats_fallback", error=str(exc))

        total_queries = len(user_logs)
        if total_queries == 0:
            return {
                "total_queries": 0,
                "avg_confidence": 0.0,
                "avg_latency_ms": 0.0,
            }

        conf_sum = sum(float(l.get("confidence_score", 0.0)) for l in user_logs)
        lat_sum = sum(float(l.get("total_latency_ms", 0.0)) for l in user_logs)

        return {
            "total_queries": total_queries,
            "avg_confidence": round(conf_sum / total_queries, 4),
            "avg_latency_ms": round(lat_sum / total_queries, 2),
        }
