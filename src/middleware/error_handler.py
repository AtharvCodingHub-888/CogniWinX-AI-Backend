"""Central error handler middleware."""

from __future__ import annotations

from fastapi import Request
from fastapi.responses import JSONResponse
from fastapi.exceptions import RequestValidationError
from starlette.exceptions import HTTPException as StarletteHTTPException

from src.config.logging_config import get_logger
from src.middleware.exceptions import AppError, LowConfidenceAnswerError
from src.utils.ownership_check import OwnershipError

logger = get_logger(__name__)


async def error_handler(request: Request, exc: Exception) -> JSONResponse:
    if isinstance(exc, RequestValidationError):
        return JSONResponse(
            status_code=422,
            content={
                "success": False,
                "error": {
                    "code": "VALIDATION_ERROR",
                    "message": "Invalid request parameters",
                    "fields": {"details": exc.errors()},
                },
            },
        )

    if isinstance(exc, StarletteHTTPException):
        code_str = "UNAUTHORIZED" if exc.status_code == 401 else "HTTP_ERROR"
        message = getattr(exc, "detail", "HTTP Error")
        
        # Sometimes detail is already a dict from custom raises
        if isinstance(message, dict):
            code_str = message.get("code", code_str)
            message = message.get("message", "HTTP Error")
            
        return JSONResponse(
            status_code=exc.status_code,
            content={
                "success": False,
                "error": {
                    "code": code_str,
                    "message": message,
                    "fields": {},
                },
            },
        )

    if isinstance(exc, LowConfidenceAnswerError):
        return JSONResponse(
            status_code=exc.status_code,
            content={
                "success": False,
                "error": {
                    "code": exc.code,
                    "message": exc.message,
                    "fields": exc.fields,
                },
                "data": exc.data,
            },
        )

    if isinstance(exc, AppError):
        return JSONResponse(
            status_code=exc.status_code,
            content={
                "success": False,
                "error": {
                    "code": exc.code,
                    "message": exc.message,
                    "fields": exc.fields,
                },
            },
        )

    if isinstance(exc, OwnershipError):
        return JSONResponse(
            status_code=404,
            content={
                "success": False,
                "error": {
                    "code": "NOT_FOUND",
                    "message": "Resource not found",
                    "fields": {},
                },
            },
        )

    logger.error("unhandled_exception", path=str(request.url.path), error=str(exc), exc_info=True)
    return JSONResponse(
        status_code=500,
        content={
            "success": False,
            "error": {
                "code": "INTERNAL_ERROR",
                "message": "An unexpected error occurred",
                "fields": {},
            },
        },
    )
