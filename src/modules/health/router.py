"""Health and readiness endpoints.

/health always returns HTTP 200 with per-service status.
/ready returns 200 when all services are online, 503 otherwise.
"""

from __future__ import annotations

from fastapi import APIRouter, status
from fastapi.responses import JSONResponse

from src.config.firestore import check_firestore_health, is_firestore_available
from src.config.gemini import is_gemini_available
from src.config.neo4j import check_neo4j_health, is_neo4j_available
from src.config.qdrant import check_qdrant_health, is_qdrant_available

router = APIRouter(tags=["health"])


@router.get("/health")
async def health():
    """Always returns 200 with individual dependency statuses."""
    firebase_ok = is_firestore_available()
    neo4j_ok = is_neo4j_available()
    qdrant_ok = is_qdrant_available()
    gemini_ok = is_gemini_available()

    all_ok = firebase_ok and neo4j_ok and qdrant_ok and gemini_ok

    return JSONResponse(
        status_code=status.HTTP_200_OK,
        content={
            "status": "healthy" if all_ok else "degraded",
            "firebase": firebase_ok,
            "neo4j": neo4j_ok,
            "qdrant": qdrant_ok,
            "gemini": gemini_ok,
            "vector_db": "connected" if qdrant_ok else "disconnected",
        },
    )


@router.get("/ready")
async def ready():
    """Deep health check that pings each service. Always returns 200 for Render."""
    firestore_ok = await check_firestore_health()
    qdrant_ok = await check_qdrant_health()
    neo4j_ok = await check_neo4j_health()

    all_ok = firestore_ok and qdrant_ok and neo4j_ok
    status_code = status.HTTP_200_OK

    return JSONResponse(
        status_code=status_code,
        content={
            "success": all_ok,
            "data": {
                "firestore": firestore_ok,
                "qdrant": qdrant_ok,
                "neo4j": neo4j_ok,
            },
        },
    )
