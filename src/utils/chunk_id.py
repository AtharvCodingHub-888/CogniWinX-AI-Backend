"""Utility functions."""

from __future__ import annotations

import hashlib
import uuid


def generate_chunk_id(document_id: str, index: int) -> str:
    return f"{document_id}_chunk_{index:05d}"


def generate_document_id() -> str:
    return str(uuid.uuid4())


def generate_job_id() -> str:
    return str(uuid.uuid4())


def generate_session_id() -> str:
    return str(uuid.uuid4())


def compute_file_hash(content: bytes) -> str:
    return hashlib.sha256(content).hexdigest()


def hash_token(token: str) -> str:
    return hashlib.sha256(token.encode()).hexdigest()


def truncate_text(text: str, max_length: int = 100) -> str:
    if len(text) <= max_length:
        return text
    return text[:max_length] + "..."
