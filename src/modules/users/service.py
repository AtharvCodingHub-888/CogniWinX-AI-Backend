"""User profile, settings, and API key management service."""

from __future__ import annotations

import uuid
from datetime import datetime, timezone
from typing import Any

from src.config.firestore import get_firestore, is_firestore_available
from src.config.logging_config import get_logger
from src.utils.encryption import encrypt_secret, mask_secret

logger = get_logger(__name__)

class UserService:
    def _get_doc_ref(self, user_id: str):
        if not is_firestore_available():
            return None
        db = get_firestore()
        return db.collection("users").document(user_id)

    async def get_user_me(self, user_id: str, email: str = "", name: str = "") -> dict[str, Any]:
        ref = self._get_doc_ref(user_id)
        if ref is None:
            return {
                "user_id": user_id,
                "email": email,
                "name": name or "User",
                "preferences": {"email_notifications": True, "theme": "dark"},
                "api_keys": [],
            }

        snapshot = ref.get()
        if not snapshot.exists:
            default_data = {
                "user_id": user_id,
                "email": email,
                "name": name or email.split("@")[0].capitalize() if email else "User",
                "preferences": {
                    "email_notifications": True,
                    "pipeline_alerts": True,
                    "theme": "dark",
                },
                "api_keys": [],
                "created_at": datetime.now(timezone.utc).isoformat(),
            }
            ref.set(default_data)
            return default_data

        data = snapshot.to_dict() or {}
        # Ensure masked API keys are returned, never raw keys
        api_keys = data.get("api_keys", [])
        masked_keys = []
        for k in api_keys:
            masked_keys.append({
                "id": k.get("id"),
                "name": k.get("name"),
                "masked_key": k.get("masked_key") or mask_secret(k.get("raw_prefix", "sk-....")),
                "created_at": k.get("created_at"),
            })
        data["api_keys"] = masked_keys
        return data

    async def update_profile(self, user_id: str, name: str) -> dict[str, Any]:
        ref = self._get_doc_ref(user_id)
        if ref is not None:
            ref.set({"name": name, "updated_at": datetime.now(timezone.utc).isoformat()}, merge=True)
        return await self.get_user_me(user_id, name=name)

    async def update_preferences(self, user_id: str, preferences: dict[str, Any]) -> dict[str, Any]:
        ref = self._get_doc_ref(user_id)
        if ref is not None:
            ref.set({"preferences": preferences, "updated_at": datetime.now(timezone.utc).isoformat()}, merge=True)
        return await self.get_user_me(user_id)

    async def add_api_key(self, user_id: str, key_name: str, raw_key: str) -> dict[str, Any]:
        encrypted_val = encrypt_secret(raw_key)
        masked_val = mask_secret(raw_key)
        key_id = str(uuid.uuid4())
        created_at = datetime.now(timezone.utc).isoformat()

        key_obj = {
            "id": key_id,
            "name": key_name,
            "encrypted_key": encrypted_val,
            "masked_key": masked_val,
            "created_at": created_at,
        }

        ref = self._get_doc_ref(user_id)
        if ref is not None:
            snapshot = ref.get()
            current_keys = snapshot.to_dict().get("api_keys", []) if snapshot.exists else []
            current_keys.append(key_obj)
            ref.set({"api_keys": current_keys, "updated_at": created_at}, merge=True)

        logger.info("users.add_api_key", user_id=user_id, key_id=key_id, key_name=key_name)
        return {
            "id": key_id,
            "name": key_name,
            "masked_key": masked_val,
            "created_at": created_at,
        }

    async def delete_api_key(self, user_id: str, key_id: str) -> bool:
        ref = self._get_doc_ref(user_id)
        if ref is None:
            return True

        snapshot = ref.get()
        if not snapshot.exists:
            return False

        current_keys = snapshot.to_dict().get("api_keys", [])
        updated_keys = [k for k in current_keys if k.get("id") != key_id]
        ref.set({"api_keys": updated_keys, "updated_at": datetime.now(timezone.utc).isoformat()}, merge=True)
        logger.info("users.delete_api_key", user_id=user_id, key_id=key_id)
        return True
