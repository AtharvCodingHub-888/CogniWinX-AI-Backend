"""Firebase Admin SDK initialization with graceful degradation."""

from __future__ import annotations

import firebase_admin
from firebase_admin import credentials

from src.config.env import settings
from src.config.logging_config import get_logger

logger = get_logger(__name__)

_initialized = False
_firebase_available = False


def is_firebase_available() -> bool:
    return _firebase_available


def initialize_firebase() -> None:
    """Initialize the Firebase Admin SDK.

    Logs a warning and continues if initialization fails — never raises.
    """
    global _initialized, _firebase_available

    if _initialized:
        return

    # Validate config
    if not settings.FIREBASE_PROJECT_ID:
        logger.warning("firebase.config_error", detail="FIREBASE_PROJECT_ID is empty")
        return
    if not settings.FIREBASE_CLIENT_EMAIL:
        logger.warning("firebase.config_error", detail="FIREBASE_CLIENT_EMAIL is empty")
        return
    if not settings.FIREBASE_PRIVATE_KEY:
        logger.warning("firebase.config_error", detail="FIREBASE_PRIVATE_KEY is empty")
        return

    try:
        cred = credentials.Certificate(
            {
                "type": "service_account",
                "project_id": settings.FIREBASE_PROJECT_ID,
                "private_key": settings.FIREBASE_PRIVATE_KEY,
                "client_email": settings.FIREBASE_CLIENT_EMAIL,
                "token_uri": "https://oauth2.googleapis.com/token",
            }
        )
        firebase_admin.initialize_app(cred)
        _initialized = True
        _firebase_available = True
        logger.info("firebase.initialized")
    except Exception as exc:
        _firebase_available = False
        logger.warning("firebase.init_failed", error=str(exc))
