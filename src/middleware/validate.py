"""Schema-based request validation helpers.

FastAPI validates request bodies via Pydantic models on each route.
This module provides shared validation utilities for non-body inputs.
"""

from __future__ import annotations

from typing import Any

from src.middleware.exceptions import ValidationError


def validate_pagination(page: int, limit: int, max_limit: int = 100) -> tuple[int, int]:
    if page < 1:
        raise ValidationError("page must be >= 1", fields={"page": page})
    if limit < 1 or limit > max_limit:
        raise ValidationError(f"limit must be between 1 and {max_limit}", fields={"limit": limit})
    return page, limit


def validate_required_fields(data: dict[str, Any], required: list[str]) -> None:
    missing = [field for field in required if field not in data or data[field] in (None, "")]
    if missing:
        raise ValidationError(
            "Missing required fields",
            fields={field: "required" for field in missing},
        )
