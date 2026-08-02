"""Authentication API routes."""

from __future__ import annotations

from fastapi import APIRouter, Depends, HTTPException, Request, status
from pydantic import BaseModel, Field

import jwt

from src.config.logging_config import get_logger
from src.middleware.rate_limit import limiter
from src.modules.auth.service import AuthService
from src.types import ApiSuccessResponse

logger = get_logger(__name__)
router = APIRouter(prefix="/api/v1/auth", tags=["auth"])


class VerifyRequest(BaseModel):
    id_token: str = Field(..., min_length=10)


class RefreshRequest(BaseModel):
    refresh_token: str = Field(..., min_length=10)


class LogoutRequest(BaseModel):
    refresh_token: str = Field(..., min_length=10)


class AuthTokensResponse(BaseModel):
    access_token: str
    refresh_token: str
    token_type: str = "Bearer"
    expires_in: str


def get_auth_service() -> AuthService:
    return AuthService()


@router.post("/verify", response_model=ApiSuccessResponse)
@limiter.limit("10/minute")
async def verify_token(
    request: Request,
    body: VerifyRequest,
    auth_service: AuthService = Depends(get_auth_service),
) -> ApiSuccessResponse:
    try:
        user = await auth_service.verify_firebase_token(body.id_token)
        access_token = auth_service.mint_access_token(user)
        refresh_token = auth_service.mint_refresh_token(user)
        await auth_service.store_session(user.uid, refresh_token)
        logger.info("auth.verify_success", user_id=user.uid)
        return ApiSuccessResponse(
            data=AuthTokensResponse(
                access_token=access_token,
                refresh_token=refresh_token,
                expires_in="15m",
            ).model_dump()
        )
    except (
        jwt.PyJWTError,
        ValueError,
        TypeError,
    ) as exc:
        logger.warning("auth.verify_invalid_token", error=str(exc), exc_info=True)
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail={"code": "UNAUTHORIZED", "message": f"Invalid Firebase token: {exc}"},
        ) from exc
    except HTTPException:
        raise
    except Exception as exc:
        # Check if it's a firebase auth token error
        err_msg = str(exc)
        if any(term in err_msg.lower() for term in ["token", "expired", "signature", "decoded", "issuer", "audience"]):
            logger.warning("auth.verify_token_invalid_str", error=err_msg, exc_info=True)
            raise HTTPException(
                status_code=status.HTTP_401_UNAUTHORIZED,
                detail={"code": "UNAUTHORIZED", "message": f"Invalid Firebase token: {err_msg}"},
            ) from exc

        logger.error("auth.verify_failed_internal", error=err_msg, exc_info=True)
        raise HTTPException(
            status_code=status.HTTP_500_INTERNAL_SERVER_ERROR,
            detail={"code": "INTERNAL_ERROR", "message": "Failed to complete authentication verification"},
        ) from exc


@router.post("/refresh", response_model=ApiSuccessResponse)
@limiter.limit("10/minute")
async def refresh_token(
    request: Request,
    body: RefreshRequest,
    auth_service: AuthService = Depends(get_auth_service),
) -> ApiSuccessResponse:
    try:
        access_token, user = await auth_service.refresh_access_token(body.refresh_token)
        logger.info("auth.refresh_success", user_id=user.uid)
        return ApiSuccessResponse(
            data=AuthTokensResponse(
                access_token=access_token,
                refresh_token=body.refresh_token,
                expires_in="15m",
            ).model_dump()
        )
    except jwt.ExpiredSignatureError as exc:
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail={"code": "TOKEN_EXPIRED", "message": "Refresh token expired"},
        ) from exc
    except Exception as exc:
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail={"code": "UNAUTHORIZED", "message": "Invalid refresh token"},
        ) from exc


@router.post("/logout", response_model=ApiSuccessResponse)
async def logout(
    body: LogoutRequest,
    auth_service: AuthService = Depends(get_auth_service),
) -> ApiSuccessResponse:
    try:
        payload = auth_service.decode_refresh_token(body.refresh_token)
        await auth_service.revoke_session(payload["sub"], body.refresh_token)
        logger.info("auth.logout_success", user_id=payload["sub"])
        return ApiSuccessResponse(data={"message": "Logged out successfully"})
    except Exception as exc:
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail={"code": "UNAUTHORIZED", "message": "Invalid refresh token"},
        ) from exc
