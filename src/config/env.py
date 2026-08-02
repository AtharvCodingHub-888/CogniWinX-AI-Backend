"""Centralized environment configuration with Pydantic validation."""

from __future__ import annotations

from functools import lru_cache
from typing import Literal

from pydantic import Field, field_validator
from pydantic_settings import BaseSettings, SettingsConfigDict


class Settings(BaseSettings):
    model_config = SettingsConfigDict(
        env_file=".env",
        env_file_encoding="utf-8",
        case_sensitive=True,
        extra="ignore",
    )

    ENVIRONMENT: Literal["development", "production", "test"] = "development"
    APP_NAME: str = "ComplianceGraphAI"
    HOST: str = "0.0.0.0"
    PORT: int = 8000
    LOG_LEVEL: str = "INFO"
    API_VERSION: str = "v1"

    FIREBASE_PROJECT_ID: str
    FIREBASE_CLIENT_EMAIL: str
    FIREBASE_PRIVATE_KEY: str

    JWT_ACCESS_SECRET: str = Field(min_length=16)
    JWT_ACCESS_EXPIRES_IN: str = "15m"

    QDRANT_URL: str
    QDRANT_API_KEY: str
    QDRANT_COLLECTION: str = "compliance_chunks"

    NEO4J_URI: str
    NEO4J_USER: str
    NEO4J_PASSWORD: str

    GEMINI_API_KEY: str
    GEMINI_MODEL: str = "gemini-2.5-flash"
    TEMPERATURE: float = 0.0

    EMBEDDING_MODEL: str = "BAAI/bge-small-en-v1.5"
    EMBEDDING_DIMENSION: int = 384

    CHUNK_SIZE: int = 512
    CHUNK_OVERLAP: int = 64
    MAX_CHUNKS_PER_DOCUMENT: int = 500

    VECTOR_TOP_K: int = 10
    GRAPH_TOP_K: int = 10

    MIN_RETRIEVAL_CONFIDENCE: float = 0.55
    MIN_CITATION_COVERAGE: float = 0.8
    MIN_OVERALL_CONFIDENCE: float = 0.6

    ENABLE_GRAPH_RAG: bool = True
    ENABLE_CITATIONS: bool = True
    ENABLE_HALLUCINATION_GUARD: bool = True

    MAX_UPLOAD_SIZE_MB: int = 100
    MAX_FILE_COUNT: int = 20
    ALLOWED_FILE_TYPES: str = "pdf,docx,xlsx,csv,png,jpg,jpeg,mp3,wav"
    UPLOAD_DIR: str = "./tmp/uploads"

    MAX_AUDIO_LENGTH_MINUTES: int = 30
    MAX_IMAGE_COUNT: int = 50
    OCR_LANGUAGE: str = "en"
    WHISPER_MODEL: str = "base"

    REQUEST_TIMEOUT: int = 120
    CORS_ORIGINS: str = "http://localhost:3000"
    SENTRY_DSN: str | None = None

    @field_validator("FIREBASE_PRIVATE_KEY", mode="before")
    @classmethod
    def normalize_private_key(cls, value: str) -> str:
        cleaned = value.strip().strip('"').strip("'")
        return cleaned.replace("\\n", "\n")

    @property
    def NODE_ENV(self) -> str:
        return self.ENVIRONMENT

    @property
    def cors_origins_list(self) -> list[str]:
        return [origin.strip() for origin in self.CORS_ORIGINS.split(",") if origin.strip()]

    @property
    def allowed_file_types_list(self) -> list[str]:
        return [ext.strip().lower() for ext in self.ALLOWED_FILE_TYPES.split(",") if ext.strip()]

    @property
    def max_upload_size_bytes(self) -> int:
        return self.MAX_UPLOAD_SIZE_MB * 1024 * 1024

    @property
    def is_production(self) -> bool:
        return self.ENVIRONMENT == "production"

    @property
    def is_development(self) -> bool:
        return self.ENVIRONMENT == "development"


@lru_cache
def get_settings() -> Settings:
    return Settings()


settings = get_settings()
