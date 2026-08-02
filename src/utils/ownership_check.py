"""Resource ownership verification."""

from __future__ import annotations

from typing import Any


class OwnershipError(Exception):
    pass


def assert_ownership(resource: dict[str, Any] | None, user_id: str) -> dict[str, Any]:
    if resource is None:
        raise OwnershipError("Resource not found")
    if resource.get("user_id") != user_id:
        raise OwnershipError("Resource not found")
    return resource
