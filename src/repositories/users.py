"""Firestore repository for user records with in-memory fallback."""

from __future__ import annotations

from datetime import datetime, timezone
from typing import Any

from src.config.firestore import get_firestore, is_firestore_available, run_firestore
from src.config.logging_config import get_logger
from src.types import UserRole

logger = get_logger(__name__)

_memory_users: dict[str, dict[str, Any]] = {}


class UsersRepository:
    COLLECTION = "users"

    async def get_by_uid(self, uid: str) -> dict[str, Any] | None:
        if is_firestore_available():
            try:
                db = get_firestore()

                def _get() -> dict[str, Any] | None:
                    doc = db.collection(self.COLLECTION).document(uid).get()
                    return doc.to_dict() if doc.exists else None

                res = await run_firestore(_get)
                if res is not None:
                    _memory_users[uid] = res
                    return res
            except Exception as exc:
                logger.warning("users_repo.get_by_uid_failed", uid=uid, error=str(exc), exc_info=True)

        return _memory_users.get(uid)

    async def create(self, uid: str, email: str | None) -> dict[str, Any]:
        user_doc = {
            "uid": uid,
            "email": email,
            "role": UserRole.MEMBER.value,
            "tenant_id": uid,
            "created_at": datetime.now(timezone.utc).isoformat(),
        }
        _memory_users[uid] = user_doc

        if is_firestore_available():
            try:
                db = get_firestore()

                def _create() -> None:
                    db.collection(self.COLLECTION).document(uid).set(user_doc)

                await run_firestore(_create)
                logger.info("users_repo.created_in_firestore", uid=uid)
            except Exception as exc:
                logger.warning("users_repo.create_firestore_failed", uid=uid, error=str(exc), exc_info=True)

        return user_doc

