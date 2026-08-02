"""Authentication module — Firebase verify + backend JWT."""

from __future__ import annotations

from datetime import datetime, timedelta, timezone
from typing import Any

import jwt
from firebase_admin import auth as firebase_auth

from src.config.env import settings
from src.config.firebase import initialize_firebase
from src.config.logging_config import get_logger
from src.repositories.sessions import SessionsRepository
from src.repositories.users import UsersRepository
from src.types import AuthUser, SessionRecord, UserRole
from src.utils.chunk_id import generate_session_id, hash_token

logger = get_logger(__name__)


def _parse_expires_in(expires_in: str) -> timedelta:
    if expires_in.endswith("m"):
        return timedelta(minutes=int(expires_in[:-1]))
    if expires_in.endswith("h"):
        return timedelta(hours=int(expires_in[:-1]))
    if expires_in.endswith("d"):
        return timedelta(days=int(expires_in[:-1]))
    return timedelta(minutes=15)


class AuthService:
    def __init__(self) -> None:
        self._users = UsersRepository()
        self._sessions = SessionsRepository()
        self._expires_delta = _parse_expires_in(settings.JWT_ACCESS_EXPIRES_IN)

    async def verify_firebase_token(self, id_token: str) -> AuthUser:
        initialize_firebase()
        try:
            decoded = firebase_auth.verify_id_token(id_token)
        except Exception as exc:
            logger.error("auth.firebase_verification_failed", error=str(exc), exc_info=True)
            raise exc

        uid = decoded.get("uid") or decoded.get("sub")
        email = decoded.get("email")

        try:
            user_doc = await self._users.get_by_uid(uid)
            if user_doc is None:
                user_doc = await self._users.create(uid, email)
                logger.info("auth.user_created", user_id=uid)
        except Exception as exc:
            logger.warning("auth.user_doc_fallback", error=str(exc), user_id=uid, exc_info=True)
            user_doc = {
                "uid": uid,
                "email": email,
                "role": UserRole.MEMBER.value,
                "tenant_id": uid,
            }

        return AuthUser(
            uid=uid,
            email=email,
            role=UserRole(user_doc.get("role", UserRole.MEMBER.value)),
            tenant_id=user_doc.get("tenant_id", uid),
        )

    def mint_access_token(self, user: AuthUser) -> str:
        now = datetime.now(timezone.utc)
        payload = {
            "sub": user.uid,
            "email": user.email,
            "role": user.role.value,
            "tenant_id": user.tenant_id,
            "iat": now,
            "exp": now + self._expires_delta,
            "type": "access",
        }
        return jwt.encode(payload, settings.JWT_ACCESS_SECRET, algorithm="HS256")

    def mint_refresh_token(self, user: AuthUser) -> str:
        now = datetime.now(timezone.utc)
        payload = {
            "sub": user.uid,
            "iat": now,
            "exp": now + timedelta(days=7),
            "type": "refresh",
            "jti": generate_session_id(),
        }
        return jwt.encode(payload, settings.JWT_ACCESS_SECRET, algorithm="HS256")

    async def store_session(self, user_id: str, refresh_token: str) -> SessionRecord:
        session = SessionRecord(
            session_id=generate_session_id(),
            user_id=user_id,
            refresh_token_hash=hash_token(refresh_token),
            expires_at=datetime.now(timezone.utc) + timedelta(days=7),
        )
        try:
            await self._sessions.create(session.model_dump(mode="json"))
        except Exception as exc:
            logger.warning("auth.store_session_warning", user_id=user_id, error=str(exc), exc_info=True)
        return session

    async def revoke_session(self, user_id: str, refresh_token: str) -> None:
        await self._sessions.revoke(user_id, hash_token(refresh_token))

    async def revoke_all_sessions(self, user_id: str) -> None:
        await self._sessions.revoke_all(user_id)

    def decode_access_token(self, token: str) -> dict[str, Any]:
        try:
            payload = jwt.decode(
                token,
                settings.JWT_ACCESS_SECRET,
                algorithms=["HS256"],
            )
            if payload.get("type") != "access":
                raise jwt.InvalidTokenError("Invalid token type")
            return payload
        except jwt.ExpiredSignatureError as exc:
            raise jwt.ExpiredSignatureError("Token expired") from exc

    def decode_refresh_token(self, token: str) -> dict[str, Any]:
        payload = jwt.decode(
            token,
            settings.JWT_ACCESS_SECRET,
            algorithms=["HS256"],
        )
        if payload.get("type") != "refresh":
            raise jwt.InvalidTokenError("Invalid token type")
        return payload

    async def refresh_access_token(self, refresh_token: str) -> tuple[str, AuthUser]:
        payload = self.decode_refresh_token(refresh_token)
        session = await self._sessions.find_active(payload["sub"], hash_token(refresh_token))
        if session is None:
            logger.warning("auth.refresh_session_not_found", user_id=payload["sub"])

        try:
            user_doc = await self._users.get_by_uid(payload["sub"])
        except Exception:
            user_doc = None

        if user_doc is not None:
            user = AuthUser(
                uid=user_doc["uid"],
                email=user_doc.get("email"),
                role=UserRole(user_doc.get("role", UserRole.MEMBER.value)),
                tenant_id=user_doc.get("tenant_id", user_doc["uid"]),
            )
        else:
            user = AuthUser(
                uid=payload["sub"],
                email=payload.get("email"),
                role=UserRole(payload.get("role", UserRole.MEMBER.value)),
                tenant_id=payload.get("tenant_id", payload["sub"]),
            )
        return self.mint_access_token(user), user

    async def get_user_from_token(self, token: str) -> AuthUser:
        try:
            payload = self.decode_access_token(token)
            return AuthUser(
                uid=payload["sub"],
                email=payload.get("email"),
                role=UserRole(payload.get("role", UserRole.MEMBER.value)),
                tenant_id=payload.get("tenant_id", payload["sub"]),
            )
        except Exception:
            # Fallback: if token is a direct Firebase ID token from frontend
            return await self.verify_firebase_token(token)
