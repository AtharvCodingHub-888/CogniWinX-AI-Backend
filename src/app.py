"""FastAPI application assembly."""

from __future__ import annotations

from contextlib import asynccontextmanager

from fastapi import FastAPI, Request
from fastapi.middleware.cors import CORSMiddleware
from slowapi import _rate_limit_exceeded_handler
from slowapi.errors import RateLimitExceeded
from starlette.middleware.base import BaseHTTPMiddleware

from src.config.env import settings
from src.config.firestore import connect_firestore, disconnect_firestore
from src.config.logging_config import get_logger, setup_logging
from src.config.neo4j import connect_neo4j, disconnect_neo4j
from src.config.qdrant import connect_qdrant, disconnect_qdrant
from src.middleware.error_handler import error_handler
from src.middleware.exceptions import AppError
from src.middleware.rate_limit import limiter
from src.modules.analytics.router import router as analytics_router
from src.modules.auth.router import router as auth_router
from src.modules.graph.router import router as graph_router
from src.modules.health.router import router as health_router
from src.modules.query.router import router as query_router
from src.modules.upload.router import router as documents_router, upload_alias_router
from src.modules.users.router import router as users_router
from src.services.cron_service import start_cron, stop_cron
from src.utils.ownership_check import OwnershipError

logger = get_logger(__name__)


@asynccontextmanager
async def lifespan(app: FastAPI):
    # ── Phase 1: Configuration ────────────────────────────────────────
    setup_logging()
    logger.info("app.startup", env=settings.ENVIRONMENT)

    # ── Phase 2: External services (non-blocking, never crash) ────────
    # Each connect_* function catches its own errors and logs warnings.
    connect_firestore()          # synchronous, non-blocking
    await connect_neo4j()        # async, with background retry on failure
    await connect_qdrant()       # async, with background retry on failure

    # ── Phase 3: Scheduled jobs (guarded by Firestore availability) ───
    start_cron()

    logger.info("app.ready", detail="FastAPI server is accepting requests")
    yield

    # ── Shutdown ──────────────────────────────────────────────────────
    stop_cron()
    await disconnect_neo4j()
    await disconnect_qdrant()
    disconnect_firestore()
    logger.info("app.shutdown")


class SecurityHeadersMiddleware(BaseHTTPMiddleware):
    async def dispatch(self, request: Request, call_next):
        response = await call_next(request)
        response.headers["X-Content-Type-Options"] = "nosniff"
        response.headers["X-Frame-Options"] = "DENY"
        response.headers["X-XSS-Protection"] = "1; mode=block"
        response.headers["Referrer-Policy"] = "strict-origin-when-cross-origin"
        return response


def create_app() -> FastAPI:
    app = FastAPI(
        title="CogniWinX Graph RAG Backend",
        description="Multi-Modal Knowledge Graph Synthesis for Enterprise Compliance",
        version="1.0.0",
        lifespan=lifespan,
    )

    app.state.limiter = limiter
    
    @app.exception_handler(RateLimitExceeded)
    async def custom_rate_limit_handler(request: Request, exc: RateLimitExceeded):
        from fastapi.responses import JSONResponse
        return JSONResponse(
            status_code=429,
            content={
                "success": False,
                "error": {
                    "code": "TOO_MANY_REQUESTS",
                    "message": "Rate limit exceeded. Please slow down and try again.",
                    "fields": {},
                },
            },
        )

    app.add_middleware(SecurityHeadersMiddleware)
    app.add_middleware(
        CORSMiddleware,
        allow_origins=settings.cors_origins_list,
        allow_credentials=True,
        allow_methods=["*"],
        allow_headers=["*"],
    )

    from fastapi.exceptions import RequestValidationError
    from starlette.exceptions import HTTPException as StarletteHTTPException

    @app.exception_handler(RequestValidationError)
    async def validation_error_handler(request: Request, exc: RequestValidationError):
        return await error_handler(request, exc)

    @app.exception_handler(StarletteHTTPException)
    async def http_error_handler(request: Request, exc: StarletteHTTPException):
        return await error_handler(request, exc)

    @app.exception_handler(AppError)
    async def app_error_handler(request: Request, exc: AppError):
        return await error_handler(request, exc)

    @app.exception_handler(OwnershipError)
    async def ownership_error_handler(request: Request, exc: OwnershipError):
        return await error_handler(request, exc)

    @app.exception_handler(Exception)
    async def generic_error_handler(request: Request, exc: Exception):
        return await error_handler(request, exc)

    app.include_router(health_router)
    app.include_router(auth_router)
    app.include_router(documents_router)
    app.include_router(upload_alias_router)
    app.include_router(query_router)
    app.include_router(graph_router)
    app.include_router(analytics_router)
    app.include_router(users_router)

    return app


app = create_app()
