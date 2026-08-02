"""Cron service — background ingestion queue worker.

The scheduler is started only when Firestore is available (the ingestion
worker depends on Firestore for job tracking).  If Firestore is offline
the cron is silently skipped.
"""

from __future__ import annotations

from apscheduler.schedulers.asyncio import AsyncIOScheduler

from src.config.firestore import is_firestore_available
from src.config.logging_config import get_logger

logger = get_logger(__name__)

_scheduler: AsyncIOScheduler | None = None


async def _process_queue() -> None:
    if not is_firestore_available():
        return  # skip silently when Firestore is down
    try:
        from src.services.ingestion_worker import IngestionPipeline
        pipeline = IngestionPipeline()
        count = await pipeline.process_pending_jobs(limit=3)
        if count > 0:
            logger.info("cron.processed_jobs", count=count)
    except Exception as exc:
        logger.error("cron.queue_error", error=str(exc))


def start_cron() -> AsyncIOScheduler:
    global _scheduler
    if _scheduler is not None:
        return _scheduler

    if not is_firestore_available():
        logger.warning("cron.skipped", detail="Firestore unavailable — cron jobs disabled")
        return None  # type: ignore[return-value]

    _scheduler = AsyncIOScheduler()
    _scheduler.add_job(_process_queue, "interval", seconds=5, id="ingestion_worker")
    _scheduler.start()
    logger.info("cron.started")
    return _scheduler


def stop_cron() -> None:
    global _scheduler
    if _scheduler is not None:
        _scheduler.shutdown(wait=False)
        _scheduler = None
        logger.info("cron.stopped")
