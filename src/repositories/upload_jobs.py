"""Firestore repository for upload jobs."""

from __future__ import annotations

from datetime import datetime, timezone
from typing import Any

from firebase_admin import firestore as fs

from src.config.firestore import get_firestore, is_firestore_available, run_firestore
from src.config.logging_config import get_logger
from src.types import JobStatus

logger = get_logger(__name__)

_memory_jobs: dict[str, dict[str, Any]] = {}


class UploadJobsRepository:
    COLLECTION = "upload_jobs"

    async def create(self, job_doc: dict[str, Any]) -> None:
        job_id = job_doc["job_id"]
        _memory_jobs[job_id] = dict(job_doc)
        if not is_firestore_available():
            return

        db = get_firestore()

        def _create() -> None:
            db.collection(self.COLLECTION).document(job_id).set(job_doc)

        try:
            await run_firestore(_create)
        except Exception as exc:
            logger.warning("upload_jobs.create_firestore_fallback", error=str(exc))

    async def get_by_id(self, job_id: str, user_id: str) -> dict[str, Any] | None:
        cached = _memory_jobs.get(job_id)

        if not is_firestore_available():
            return cached if cached and cached.get("user_id") == user_id else None

        db = get_firestore()

        def _get() -> dict[str, Any] | None:
            doc = db.collection(self.COLLECTION).document(job_id).get()
            if not doc.exists:
                return None
            data = doc.to_dict()
            return data if data and data.get("user_id") == user_id else None

        try:
            # Short timeout (0.8s) so polling endpoints respond fast, but we always fetch real data
            data = await run_firestore(_get, _timeout=0.8)
            if data:
                _memory_jobs[job_id] = data
            return data
        except Exception as exc:
            logger.warning("upload_jobs.get_by_id_fallback", error=str(exc))
            return cached if cached and cached.get("user_id") == user_id else None

    async def update(self, job_id: str, updates: dict[str, Any]) -> None:
        if job_id in _memory_jobs:
            _memory_jobs[job_id].update(updates)
        else:
            _memory_jobs[job_id] = dict(updates)

        if not is_firestore_available():
            return

        db = get_firestore()

        def _update() -> None:
            db.collection(self.COLLECTION).document(job_id).update(updates)

        try:
            await run_firestore(_update)
        except Exception as exc:
            logger.warning("upload_jobs.update_firestore_fallback", error=str(exc))

    async def get_pending(self, limit: int = 5) -> list[dict[str, Any]]:
        # Include memory jobs in pending queue
        pending_memory = [
            j for j in _memory_jobs.values()
            if j.get("status") == JobStatus.PENDING.value
        ]
        if pending_memory:
            return pending_memory[:limit]

        if not is_firestore_available():
            return []

        db = get_firestore()

        def _get_pending() -> list[dict[str, Any]]:
            try:
                query = (
                    db.collection(self.COLLECTION)
                    .where("status", "==", JobStatus.PENDING.value)
                    .order_by("created_at", direction=fs.Query.ASCENDING)
                    .limit(limit)
                )
                return [doc.to_dict() for doc in query.stream()]
            except Exception:
                query = (
                    db.collection(self.COLLECTION)
                    .where("status", "==", JobStatus.PENDING.value)
                    .limit(limit)
                )
                return [doc.to_dict() for doc in query.stream()]

        try:
            return await run_firestore(_get_pending)
        except Exception as exc:
            logger.warning("upload_jobs.get_pending_fallback", error=str(exc))
            return pending_memory[:limit]

    async def mark_processing(self, job_id: str) -> None:
        await self.update(
            job_id,
            {
                "status": JobStatus.PROCESSING.value,
                "updated_at": datetime.now(timezone.utc).isoformat(),
            },
        )

    async def count_by_user(self, user_id: str, status: str) -> int:
        mem_count = sum(
            1 for j in _memory_jobs.values()
            if j.get("user_id") == user_id and j.get("status") == status
        )

        if not is_firestore_available():
            return mem_count

        db = get_firestore()

        def _count() -> int:
            query = (
                db.collection(self.COLLECTION)
                .where(filter=fs.FieldFilter("user_id", "==", user_id))
                .where(filter=fs.FieldFilter("status", "==", status))
            )
            return query.count().get()[0][0].value

        try:
            return await run_firestore(_count)
        except Exception as exc:
            logger.warning("upload_jobs.count_by_user_fallback", error=str(exc))
            return mem_count
