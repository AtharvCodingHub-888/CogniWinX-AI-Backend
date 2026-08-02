"""Firestore repository for document metadata."""

from __future__ import annotations

from typing import Any

from firebase_admin import firestore as fs

from src.config.firestore import get_firestore, is_firestore_available, run_firestore
from src.config.logging_config import get_logger

logger = get_logger(__name__)

_memory_documents: dict[str, dict[str, Any]] = {}


class DocumentsRepository:
    COLLECTION = "documents"

    async def find_by_hash(self, user_id: str, file_hash: str) -> dict[str, Any] | None:
        for doc in _memory_documents.values():
            if doc.get("user_id") == user_id and doc.get("file_hash") == file_hash:
                return doc

        if not is_firestore_available():
            return None

        db = get_firestore()

        def _find() -> dict[str, Any] | None:
            query = (
                db.collection(self.COLLECTION)
                .where("user_id", "==", user_id)
                .where("file_hash", "==", file_hash)
                .limit(1)
            )
            docs = list(query.stream())
            return docs[0].to_dict() if docs else None

        try:
            return await run_firestore(_find)
        except Exception as exc:
            logger.warning("documents.find_by_hash_fallback", error=str(exc))
            return None

    async def create(self, document_doc: dict[str, Any]) -> None:
        document_id = document_doc["document_id"]
        _memory_documents[document_id] = dict(document_doc)

        if not is_firestore_available():
            return

        db = get_firestore()

        def _create() -> None:
            db.collection(self.COLLECTION).document(document_id).set(document_doc)

        try:
            await run_firestore(_create)
        except Exception as exc:
            logger.warning("documents.create_fallback", error=str(exc))

    async def get_by_id(self, document_id: str, user_id: str) -> dict[str, Any] | None:
        cached = _memory_documents.get(document_id)
        if cached and cached.get("user_id") == user_id:
            return cached

        if not is_firestore_available():
            return cached if cached and cached.get("user_id") == user_id else None

        db = get_firestore()

        def _get() -> dict[str, Any] | None:
            doc = db.collection(self.COLLECTION).document(document_id).get()
            if not doc.exists:
                return None
            data = doc.to_dict()
            return data if data and data.get("user_id") == user_id else None

        try:
            data = await run_firestore(_get)
            if data:
                _memory_documents[document_id] = data
            return data
        except Exception as exc:
            logger.warning("documents.get_by_id_fallback", error=str(exc))
            return cached if cached and cached.get("user_id") == user_id else None

    async def delete(self, document_id: str, user_id: str) -> None:
        _memory_documents.pop(document_id, None)

        if not is_firestore_available():
            return

        db = get_firestore()

        def _delete() -> None:
            ref = db.collection(self.COLLECTION).document(document_id)
            doc = ref.get()
            if doc.exists and doc.to_dict().get("user_id") == user_id:
                ref.delete()

        try:
            await run_firestore(_delete)
        except Exception as exc:
            logger.warning("documents.delete_fallback", error=str(exc))

    async def list_by_user(self, user_id: str, skip: int, limit: int) -> tuple[list[dict[str, Any]], int]:
        mem_docs = [
            d for d in _memory_documents.values()
            if d.get("user_id") == user_id
        ]

        if not is_firestore_available():
            total = len(mem_docs)
            return mem_docs[skip : skip + limit], total

        db = get_firestore()

        def _list() -> tuple[list[dict[str, Any]], int]:
            try:
                query = db.collection(self.COLLECTION).where("user_id", "==", user_id)
                all_docs = [doc.to_dict() for doc in query.stream()]
            except Exception as exc:
                logger.warning("documents.list_by_user_query_error", error=str(exc))
                all_docs = []

            # Merge memory docs
            doc_map = {d["document_id"]: d for d in all_docs if "document_id" in d}
            for md in mem_docs:
                if md.get("document_id") and md["document_id"] not in doc_map:
                    all_docs.append(md)

            # Sort in Python memory — zero Firestore composite index dependency
            all_docs.sort(key=lambda d: str(d.get("created_at", "")), reverse=True)

            total = len(all_docs)
            return all_docs[skip : skip + limit], total

        try:
            return await run_firestore(_list)
        except Exception as exc:
            logger.warning("documents.list_by_user_fallback", error=str(exc))
            total = len(mem_docs)
            return mem_docs[skip : skip + limit], total

    async def count_by_user(self, user_id: str, status: str | None = None) -> int:
        mem_count = sum(
            1 for d in _memory_documents.values()
            if d.get("user_id") == user_id and (status is None or d.get("status") == status)
        )

        if not is_firestore_available():
            return mem_count

        db = get_firestore()

        def _count() -> int:
            query = db.collection(self.COLLECTION).where("user_id", "==", user_id)
            if status:
                query = query.where("status", "==", status)
            return sum(1 for _ in query.stream())

        try:
            return await run_firestore(_count)
        except Exception as exc:
            logger.warning("documents.count_by_user_fallback", error=str(exc))
            return mem_count
