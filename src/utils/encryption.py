"""AES-256-GCM encryption utilities for sensitive credentials."""

from __future__ import annotations

import base64
import os
import hashlib
from cryptography.hazmat.primitives.ciphers.aead import AESGCM

from src.config.env import settings

def _get_encryption_key() -> bytes:
    # Derive a 256-bit key from JWT_ACCESS_SECRET or custom secret
    secret = getattr(settings, "ENCRYPTION_KEY", None) or settings.JWT_ACCESS_SECRET
    return hashlib.sha256(secret.encode("utf-8")).digest()

def encrypt_secret(plaintext: str) -> str:
    """Encrypt plaintext using AES-256-GCM, returning base64 string (nonce + ciphertext + tag)."""
    key = _get_encryption_key()
    aesgcm = AESGCM(key)
    nonce = os.urandom(12)  # 96-bit nonce
    ciphertext = aesgcm.encrypt(nonce, plaintext.encode("utf-8"), None)
    payload = nonce + ciphertext
    return base64.b64encode(payload).decode("utf-8")

def decrypt_secret(encrypted_b64: str) -> str:
    """Decrypt AES-256-GCM base64 encoded string."""
    key = _get_encryption_key()
    aesgcm = AESGCM(key)
    data = base64.b64decode(encrypted_b64.encode("utf-8"))
    nonce = data[:12]
    ciphertext = data[12:]
    plaintext_bytes = aesgcm.decrypt(nonce, ciphertext, None)
    return plaintext_bytes.decode("utf-8")

def mask_secret(secret: str) -> str:
    """Mask secret key showing only prefix and last 4 chars."""
    if len(secret) <= 8:
        return "****"
    prefix = secret[:4]
    suffix = secret[-4:]
    return f"{prefix}...{suffix}"
