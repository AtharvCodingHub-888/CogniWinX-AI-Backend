"""Central exception definitions."""

from __future__ import annotations


class AppError(Exception):
    def __init__(self, code: str, message: str, status_code: int = 400, fields: dict | None = None):
        self.code = code
        self.message = message
        self.status_code = status_code
        self.fields = fields or {}
        super().__init__(message)


class ValidationError(AppError):
    def __init__(self, message: str, fields: dict | None = None):
        super().__init__("VALIDATION_ERROR", message, 400, fields)


class UnauthorizedError(AppError):
    def __init__(self, message: str = "Unauthorized", code: str = "UNAUTHORIZED"):
        super().__init__(code, message, 401)


class ForbiddenError(AppError):
    def __init__(self, message: str = "Forbidden"):
        super().__init__("FORBIDDEN", message, 403)


class NotFoundError(AppError):
    def __init__(self, message: str = "Resource not found"):
        super().__init__("NOT_FOUND", message, 404)


class DuplicateDocumentError(AppError):
    def __init__(self, message: str = "Duplicate document"):
        super().__init__("DUPLICATE_DOCUMENT", message, 409)


class UnsupportedFileTypeError(AppError):
    def __init__(self, message: str = "Unsupported file type"):
        super().__init__("UNSUPPORTED_FILE_TYPE", message, 400)


class LowConfidenceAnswerError(AppError):
    def __init__(self, message: str, data: dict | None = None):
        super().__init__("LOW_CONFIDENCE_ANSWER", message, 422)
        self.data = data or {}


class IngestionFailureError(AppError):
    def __init__(self, message: str = "Ingestion pipeline failed"):
        super().__init__("INGESTION_FAILURE", message, 500)


class LLMUpstreamError(AppError):
    def __init__(self, message: str = "LLM upstream error"):
        super().__init__("LLM_UPSTREAM_ERROR", message, 502)


class RateLimitExceededError(AppError):
    def __init__(self, message: str = "Rate limit exceeded"):
        super().__init__("RATE_LIMIT_EXCEEDED", message, 429)
