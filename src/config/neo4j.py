"""Neo4j driver initialization with graceful degradation.

If Neo4j is unreachable at startup the server continues and a background
task retries the connection with exponential back-off.
"""

from __future__ import annotations

import asyncio
from typing import Optional

from neo4j import AsyncDriver, AsyncGraphDatabase

from src.config.env import settings
from src.config.logging_config import get_logger

logger = get_logger(__name__)

_neo4j_driver: AsyncDriver | None = None
_neo4j_available: bool = False
_retry_task: Optional[asyncio.Task] = None

_CONNECT_TIMEOUT_S = 12
_MAX_RETRIES = 5
_BASE_BACKOFF_S = 5


# ── public state ──────────────────────────────────────────────────────

def is_neo4j_available() -> bool:
    return _neo4j_available


def get_neo4j_driver() -> AsyncDriver:
    if _neo4j_driver is None or not _neo4j_available:
        raise RuntimeError("Neo4j is not connected. The service is temporarily unavailable.")
    return _neo4j_driver


# ── helpers ───────────────────────────────────────────────────────────

def _validate_config() -> bool:
    if not settings.NEO4J_URI:
        logger.error("neo4j.config_error", detail="NEO4J_URI is empty")
        return False
    if not settings.NEO4J_USER or not settings.NEO4J_PASSWORD:
        logger.error("neo4j.config_error", detail="NEO4J_USER or NEO4J_PASSWORD is empty")
        return False
    return True


async def bootstrap_neo4j(driver: AsyncDriver) -> None:
    async with driver.session() as session:
        await session.run(
            "CREATE INDEX entity_name_type IF NOT EXISTS FOR (e:Entity) ON (e.name, e.type)"
        )
        await session.run(
            "CREATE INDEX entity_document IF NOT EXISTS FOR (e:Entity) ON (e.document_id)"
        )
        await session.run(
            "CREATE INDEX entity_user IF NOT EXISTS FOR (e:Entity) ON (e.user_id)"
        )


async def _try_connect() -> bool:
    global _neo4j_driver, _neo4j_available

    try:
        driver = AsyncGraphDatabase.driver(
            settings.NEO4J_URI,
            auth=(settings.NEO4J_USER, settings.NEO4J_PASSWORD),
            connection_acquisition_timeout=_CONNECT_TIMEOUT_S,
        )

        # Verify the connection is actually working
        async with driver.session() as session:
            result = await asyncio.wait_for(
                session.run("RETURN 1 AS ok"), timeout=_CONNECT_TIMEOUT_S
            )
            record = await result.single()
            if record is None or record["ok"] != 1:
                await driver.close()
                return False

        await bootstrap_neo4j(driver)

        _neo4j_driver = driver
        _neo4j_available = True
        logger.info("neo4j.connected", uri=settings.NEO4J_URI)
        return True

    except Exception as exc:
        _neo4j_available = False
        logger.warning("neo4j.connect_failed", error=str(exc))
        return False


# ── background retry ──────────────────────────────────────────────────

async def _retry_loop() -> None:
    for attempt in range(1, _MAX_RETRIES + 1):
        wait = _BASE_BACKOFF_S * (2 ** (attempt - 1))
        logger.info("neo4j.retry_scheduled", attempt=f"{attempt}/{_MAX_RETRIES}", wait_s=wait)
        await asyncio.sleep(wait)

        if await _try_connect():
            logger.info("neo4j.retry_success", attempt=f"{attempt}/{_MAX_RETRIES}")
            return

        logger.warning("neo4j.retry_failed", attempt=f"{attempt}/{_MAX_RETRIES}")

    logger.error(
        "neo4j.all_retries_exhausted",
        detail="Neo4j remains unavailable. Graph features are disabled.",
    )


def _start_background_retry() -> None:
    global _retry_task
    if _retry_task is not None and not _retry_task.done():
        return
    _retry_task = asyncio.create_task(_retry_loop(), name="neo4j-retry")


# ── public lifecycle API ──────────────────────────────────────────────

async def connect_neo4j() -> None:
    """Try to connect; on failure start background retries.  Never raises."""
    if not _validate_config():
        logger.warning("neo4j.skipped", detail="Invalid configuration — skipping Neo4j")
        return

    if await _try_connect():
        return

    logger.warning("neo4j.unavailable", detail="Neo4j unreachable. Retrying in background…")
    _start_background_retry()


async def disconnect_neo4j() -> None:
    global _neo4j_driver, _neo4j_available, _retry_task

    if _retry_task is not None and not _retry_task.done():
        _retry_task.cancel()
        try:
            await _retry_task
        except asyncio.CancelledError:
            pass
        _retry_task = None

    if _neo4j_driver is not None:
        try:
            await _neo4j_driver.close()
        except Exception:
            pass
    _neo4j_driver = None
    _neo4j_available = False
    logger.info("neo4j.disconnected")


async def check_neo4j_health() -> bool:
    try:
        if _neo4j_driver is None or not _neo4j_available:
            return False
        async with _neo4j_driver.session() as session:
            result = await asyncio.wait_for(
                session.run("RETURN 1 AS ok"), timeout=5
            )
            record = await result.single()
            return record is not None and record["ok"] == 1
    except Exception:
        return False
