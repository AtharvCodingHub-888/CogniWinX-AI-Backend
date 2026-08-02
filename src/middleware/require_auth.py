"""Authentication middleware."""

from __future__ import annotations

from typing import Annotated

import jwt
from fastapi import Depends, HTTPException, status
from fastapi.security import HTTPAuthorizationCredentials, HTTPBearer

from src.modules.auth.service import AuthService
from src.types import AuthUser

security = HTTPBearer(auto_error=False)


async def require_auth(
    credentials: Annotated[HTTPAuthorizationCredentials | None, Depends(security)],
) -> AuthUser:
    if credentials is None or not credentials.credentials:
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail={"code": "UNAUTHORIZED", "message": "Missing authentication token"},
        )
    auth_service = AuthService()
    try:
        return await auth_service.get_user_from_token(credentials.credentials)
    except jwt.ExpiredSignatureError as exc:
        # Token was validly signed but has passed its expiry — frontend should
        # attempt a silent refresh before forcing a full re-login.
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail={"code": "TOKEN_EXPIRED", "message": "Access token expired"},
        ) from exc
    except (jwt.InvalidSignatureError, jwt.DecodeError, jwt.InvalidTokenError) as exc:
        # Token is structurally broken or signed with a different secret —
        # frontend must force a full re-login, retrying with this token is pointless.
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail={"code": "TOKEN_INVALID", "message": "Token signature is invalid or malformed"},
        ) from exc
    except Exception as exc:
        # Any other unexpected failure (Firestore unavailable, etc.) — generic guard.
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail={"code": "UNAUTHORIZED", "message": "Authentication failed"},
        ) from exc
