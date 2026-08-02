"""Qdrant client initialization and collection bootstrap.

Provides graceful degradation: if Qdrant is unreachable at startup the
FastAPI server continues normally and a background task retries the
connection with exponential back-off.
"""

from __future__ import annotations

import asyncio
from typing import Optional

from qdrant_client import AsyncQdrantClient
from qdrant_client.models import Distance, PayloadSchemaType, VectorParams

from src.config.env import settings
from src.config.logging_config import get_logger

logger = get_logger(__name__)

_qdrant_client: AsyncQdrantClient | None = None
_qdrant_available: bool = False
_retry_task: Optional[asyncio.Task] = None

_CONNECT_TIMEOUT_S = 12
_MAX_RETRIES = 5
_BASE_BACKOFF_S = 5


# ── public state ──────────────────────────────────────────────────────

def is_qdrant_available() -> bool:
    """Return True when Qdrant is connected and the collection is ready."""
    return _qdrant_available


def get_qdrant_client() -> AsyncQdrantClient:
    """Return the client.  Raises RuntimeError when Qdrant is offline."""
    if _qdrant_client is None or not _qdrant_available:
        raise RuntimeError("Qdrant is not connected. The service is temporarily unavailable.")
    return _qdrant_client


# ── connection helpers ────────────────────────────────────────────────

def _validate_config() -> bool:
    """Verify required env vars before attempting a connection."""
    if not settings.QDRANT_URL:
        logger.error("qdrant.config_error", detail="QDRANT_URL is empty")
        return False
    if not settings.QDRANT_API_KEY:
        logger.error("qdrant.config_error", detail="QDRANT_API_KEY is empty")
        return False
    return True


async def _ping(client: AsyncQdrantClient) -> bool:
    """Validate the connection by listing collections with a timeout."""
    try:
        await asyncio.wait_for(client.get_collections(), timeout=_CONNECT_TIMEOUT_S)
        return True
    except Exception:
        return False


async def _create_client() -> AsyncQdrantClient:
    """Create a fresh AsyncQdrantClient instance."""
    return AsyncQdrantClient(
        url=settings.QDRANT_URL,
        api_key=settings.QDRANT_API_KEY,
        timeout=_CONNECT_TIMEOUT_S,
    )


async def bootstrap_collection(client: AsyncQdrantClient) -> None:
    """Create the collection and payload indexes if they don't exist."""
    collections = await asyncio.wait_for(client.get_collections(), timeout=_CONNECT_TIMEOUT_S)
    existing = {c.name for c in collections.collections}

    if settings.QDRANT_COLLECTION not in existing:
        logger.info("qdrant.creating_collection", collection=settings.QDRANT_COLLECTION)
        await client.create_collection(
            collection_name=settings.QDRANT_COLLECTION,
            vectors_config=VectorParams(
                size=settings.EMBEDDING_DIMENSION,
                distance=Distance.COSINE,
            ),
        )
        for field_name in ("document_type", "user_id", "document_id"):
            await client.create_payload_index(
                collection_name=settings.QDRANT_COLLECTION,
                field_name=field_name,
                field_schema=PayloadSchemaType.KEYWORD,
            )
        logger.info("qdrant.collection_created", collection=settings.QDRANT_COLLECTION)
    else:
        logger.info("qdrant.collection_exists", collection=settings.QDRANT_COLLECTION)


async def _try_connect() -> bool:
    """Attempt one full connect → ping → bootstrap cycle.

    Returns True on success, False on failure (logged internally).
    """
    global _qdrant_client, _qdrant_available

    try:
        client = await _create_client()

        if not await _ping(client):
            await client.close()
            return False

        await bootstrap_collection(client)

        _qdrant_client = client
        _qdrant_available = True
        logger.info("qdrant.connected", url=settings.QDRANT_URL)
        return True

    except Exception as exc:
        _qdrant_available = False
        logger.warning("qdrant.connect_failed", error=str(exc))
        return False


# ── background retry ──────────────────────────────────────────────────

async def _retry_loop() -> None:
    """Background coroutine: retry connecting with exponential back-off."""
    for attempt in range(1, _MAX_RETRIES + 1):
        wait = _BASE_BACKOFF_S * (2 ** (attempt - 1))  # 5, 10, 20, 40, 80
        logger.info("qdrant.retry_scheduled", attempt=f"{attempt}/{_MAX_RETRIES}", wait_s=wait)
        await asyncio.sleep(wait)

        if await _try_connect():
            logger.info("qdrant.retry_success", attempt=f"{attempt}/{_MAX_RETRIES}")
            return

        logger.warning("qdrant.retry_failed", attempt=f"{attempt}/{_MAX_RETRIES}")

    logger.error(
        "qdrant.all_retries_exhausted",
        detail="Qdrant remains unavailable after all retries. "
               "Vector-database features are disabled.",
    )


def _start_background_retry() -> None:
    """Schedule the retry loop as a fire-and-forget asyncio task."""
    global _retry_task
    if _retry_task is not None and not _retry_task.done():
        return  # already retrying
    _retry_task = asyncio.create_task(_retry_loop(), name="qdrant-retry")


# ── public lifecycle API (called from lifespan) ──────────────────────

async def connect_qdrant() -> None:
    """Try to connect; on failure start background retries.

    **Never raises** — the server always starts.
    """
    if not _validate_config():
        logger.warning("qdrant.skipped", detail="Invalid configuration — skipping Qdrant")
        return

    if await _try_connect():
        return  # happy path

    logger.warning("qdrant.unavailable", detail="Qdrant unreachable. Retrying in background…")
    _start_background_retry()


async def disconnect_qdrant() -> None:
    """Gracefully close the client and cancel pending retries."""
    global _qdrant_client, _qdrant_available, _retry_task

    if _retry_task is not None and not _retry_task.done():
        _retry_task.cancel()
        try:
            await _retry_task
        except asyncio.CancelledError:
            pass
        _retry_task = None

    if _qdrant_client is not None:
        try:
            await _qdrant_client.close()
        except Exception:
            pass
    _qdrant_client = None
    _qdrant_available = False
    logger.info("qdrant.disconnected")


async def check_qdrant_health() -> bool:
    """Lightweight liveness probe."""
    if _qdrant_client is None or not _qdrant_available:
        return False
    try:
        await asyncio.wait_for(_qdrant_client.get_collections(), timeout=5)
        return True
    except Exception:
        return False
