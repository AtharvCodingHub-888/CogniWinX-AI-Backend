"""Resource-level role enforcement."""

from __future__ import annotations

from typing import Annotated, Callable

from fastapi import Depends

from src.middleware.exceptions import ForbiddenError
from src.middleware.require_auth import require_auth
from src.types import AuthUser, UserRole


def require_roles(*roles: UserRole) -> Callable:
    async def guard(user: Annotated[AuthUser, Depends(require_auth)]) -> AuthUser:
        if user.role not in roles:
            raise ForbiddenError("Insufficient permissions for this resource")
        return user

    return guard
