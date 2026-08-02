"""Firestore repository for auth sessions with in-memory fallback."""

from __future__ import annotations

from typing import Any

from src.config.firestore import get_firestore, is_firestore_available, run_firestore
from src.config.logging_config import get_logger

logger = get_logger(__name__)

_memory_sessions: dict[str, dict[str, Any]] = {}


class SessionsRepository:
    COLLECTION = "sessions"

    async def create(self, session_doc: dict[str, Any]) -> None:
        session_id = session_doc["session_id"]
        _memory_sessions[session_id] = session_doc

        if is_firestore_available():
            try:
                db = get_firestore()

                def _create() -> None:
                    db.collection(self.COLLECTION).document(session_id).set(session_doc)

                await run_firestore(_create)
            except Exception as exc:
                logger.warning("sessions_repo.create_failed", session_id=session_id, error=str(exc), exc_info=True)

    async def find_active(self, user_id: str, token_hash: str) -> dict[str, Any] | None:
        if is_firestore_available():
            try:
                db = get_firestore()

                def _find() -> dict[str, Any] | None:
                    query = (
                        db.collection(self.COLLECTION)
                        .where("user_id", "==", user_id)
                        .where("refresh_token_hash", "==", token_hash)
                        .where("revoked", "==", False)
                        .limit(1)
                    )
                    docs = list(query.stream())
                    return docs[0].to_dict() if docs else None

                res = await run_firestore(_find)
                if res is not None:
                    return res
            except Exception as exc:
                logger.warning("sessions_repo.find_active_failed", user_id=user_id, error=str(exc), exc_info=True)

        for s in _memory_sessions.values():
            if (
                s.get("user_id") == user_id
                and s.get("refresh_token_hash") == token_hash
                and not s.get("revoked", False)
            ):
                return s
        return None

    async def revoke(self, user_id: str, token_hash: str) -> None:
        for s in _memory_sessions.values():
            if s.get("user_id") == user_id and s.get("refresh_token_hash") == token_hash:
                s["revoked"] = True

        if is_firestore_available():
            try:
                db = get_firestore()

                def _revoke() -> None:
                    query = (
                        db.collection(self.COLLECTION)
                        .where("user_id", "==", user_id)
                        .where("refresh_token_hash", "==", token_hash)
                    )
                    for doc in query.stream():
                        doc.reference.update({"revoked": True})

                await run_firestore(_revoke)
            except Exception as exc:
                logger.warning("sessions_repo.revoke_failed", user_id=user_id, error=str(exc), exc_info=True)

    async def revoke_all(self, user_id: str) -> None:
        for s in _memory_sessions.values():
            if s.get("user_id") == user_id:
                s["revoked"] = True

        if is_firestore_available():
            try:
                db = get_firestore()

                def _revoke_all() -> None:
                    query = (
                        db.collection(self.COLLECTION)
                        .where("user_id", "==", user_id)
                        .where("revoked", "==", False)
                    )
                    for doc in query.stream():
                        doc.reference.update({"revoked": True})

                await run_firestore(_revoke_all)
            except Exception as exc:
                logger.warning("sessions_repo.revoke_all_failed", user_id=user_id, error=str(exc), exc_info=True)

