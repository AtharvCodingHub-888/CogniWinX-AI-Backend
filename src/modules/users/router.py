"""User settings and API key management routes."""

from __future__ import annotations

from typing import Annotated, Any

from fastapi import APIRouter, Depends, HTTPException, status
from pydantic import BaseModel, Field

from src.config.logging_config import get_logger
from src.middleware.require_auth import require_auth
from src.modules.users.service import UserService
from src.types import ApiSuccessResponse, AuthUser

logger = get_logger(__name__)
router = APIRouter(prefix="/api/v1/users", tags=["users"])


def get_user_service() -> UserService:
    return UserService()


class UpdateProfileRequest(BaseModel):
    name: str = Field(..., min_length=1, max_length=100)


class UpdatePreferencesRequest(BaseModel):
    preferences: dict[str, Any] = Field(...)


class CreateApiKeyRequest(BaseModel):
    name: str = Field(..., min_length=1, max_length=100)
    key: str = Field(..., min_length=5, max_length=200)


@router.get("/me", response_model=ApiSuccessResponse)
async def get_my_profile(
    user: Annotated[AuthUser, Depends(require_auth)],
    user_service: UserService = Depends(get_user_service),
) -> ApiSuccessResponse:
    profile = await user_service.get_user_me(user.uid, email=user.email)
    return ApiSuccessResponse(data=profile)


@router.patch("/me", response_model=ApiSuccessResponse)
async def update_my_profile(
    body: UpdateProfileRequest,
    user: Annotated[AuthUser, Depends(require_auth)],
    user_service: UserService = Depends(get_user_service),
) -> ApiSuccessResponse:
    updated = await user_service.update_profile(user.uid, body.name)
    return ApiSuccessResponse(data=updated)


@router.patch("/me/preferences", response_model=ApiSuccessResponse)
async def update_my_preferences(
    body: UpdatePreferencesRequest,
    user: Annotated[AuthUser, Depends(require_auth)],
    user_service: UserService = Depends(get_user_service),
) -> ApiSuccessResponse:
    updated = await user_service.update_preferences(user.uid, body.preferences)
    return ApiSuccessResponse(data=updated)


@router.post("/me/api-keys", response_model=ApiSuccessResponse)
async def create_api_key(
    body: CreateApiKeyRequest,
    user: Annotated[AuthUser, Depends(require_auth)],
    user_service: UserService = Depends(get_user_service),
) -> ApiSuccessResponse:
    key_doc = await user_service.add_api_key(user.uid, body.name, body.key)
    return ApiSuccessResponse(data=key_doc)


@router.delete("/me/api-keys/{key_id}", response_model=ApiSuccessResponse)
async def delete_api_key(
    key_id: str,
    user: Annotated[AuthUser, Depends(require_auth)],
    user_service: UserService = Depends(get_user_service),
) -> ApiSuccessResponse:
    success = await user_service.delete_api_key(user.uid, key_id)
    if not success:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="API key not found")
    return ApiSuccessResponse(data={"message": "API key deleted successfully", "id": key_id})
