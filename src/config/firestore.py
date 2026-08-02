"""Firestore connection and health checks with graceful degradation.

If Firestore / the Cloud Firestore API is disabled or unreachable the
application keeps running and Firestore features are simply unavailable.
"""

from __future__ import annotations

import asyncio
from typing import Any, Callable, TypeVar

from src.config.firebase import initialize_firebase, is_firebase_available
from src.config.logging_config import get_logger

logger = get_logger(__name__)

T = TypeVar("T")

_db: Any = None  # firestore.Client | None
_firestore_available: bool = False


def is_firestore_available() -> bool:
    return _firestore_available


def connect_firestore() -> None:
    """Initialize Firestore.  Never raises.

    Validates the connection by attempting a lightweight API call. If the
    Cloud Firestore API is disabled (403) or the project is misconfigured,
    the server continues with Firestore features disabled.
    """
    global _db, _firestore_available

    if _db is not None and _firestore_available:
        return

    initialize_firebase()

    if not is_firebase_available():
        logger.warning("firestore.skipped", detail="Firebase not available — skipping Firestore")
        return

    try:
        from firebase_admin import firestore as _fs
        client = _fs.client()

        # Validate that the Firestore API is actually enabled by making a
        # lightweight call.  This catches the 403 "API disabled" error at
        # startup instead of letting it surface repeatedly in the cron.
        next(iter(client.collections()), None)

        _db = client
        _firestore_available = True
        logger.info("firestore.connected")
    except Exception as exc:
        _db = None
        _firestore_available = False
        error_str = str(exc)
        if "403" in error_str or "SERVICE_DISABLED" in error_str:
            logger.warning(
                "firestore.api_disabled",
                detail="Cloud Firestore API is disabled for this project. "
                       "Enable it at https://console.developers.google.com/apis/api/firestore.googleapis.com/overview",
            )
        else:
            logger.warning(
                "firestore.connect_failed",
                error=error_str,
                detail="Firestore unavailable. Firestore-dependent features are disabled.",
            )


def disconnect_firestore() -> None:
    global _db, _firestore_available
    _db = None
    _firestore_available = False
    logger.info("firestore.disconnected")


def get_firestore() -> Any:
    if _db is None or not _firestore_available:
        raise RuntimeError("Firestore is not connected. The service is temporarily unavailable.")
    return _db


async def run_firestore(func: Callable[..., T], *args: Any, _timeout: float = 5.0, **kwargs: Any) -> T:
    try:
        return await asyncio.wait_for(asyncio.to_thread(func, *args, **kwargs), timeout=_timeout)
    except asyncio.TimeoutError:
        logger.warning("firestore.operation_timeout", func=getattr(func, "__name__", "unknown"))
        raise TimeoutError("Firestore operation timed out")


async def check_firestore_health() -> bool:
    try:
        if _db is None or not _firestore_available:
            return False

        def _ping() -> bool:
            next(iter(_db.collections()), None)
            return True

        return await run_firestore(_ping)
    except Exception:
        return False
