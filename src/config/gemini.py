"""Gemini client via LangChain with retries and token accounting."""

from __future__ import annotations

import asyncio
import json
import time
from typing import Any

from langchain_core.messages import HumanMessage, SystemMessage
from langchain_google_genai import ChatGoogleGenerativeAI

from src.config.env import settings
from src.config.logging_config import get_logger

logger = get_logger(__name__)

JSON_GENERATION_KWARGS = {"response_mime_type": "application/json"}


class GeminiClient:
    def __init__(self) -> None:
        self._json_llm = ChatGoogleGenerativeAI(
            model=settings.GEMINI_MODEL,
            google_api_key=settings.GEMINI_API_KEY,
            temperature=settings.TEMPERATURE,
            model_kwargs=JSON_GENERATION_KWARGS,
        )
        self._text_llm = ChatGoogleGenerativeAI(
            model=settings.GEMINI_MODEL,
            google_api_key=settings.GEMINI_API_KEY,
            temperature=settings.TEMPERATURE,
        )
        self.total_input_tokens = 0
        self.total_output_tokens = 0
        self.total_calls = 0
        self.total_latency_ms = 0.0

    async def generate_json(
        self,
        prompt: str,
        system_instruction: str | None = None,
        max_retries: int = 3,
    ) -> dict[str, Any]:
        messages = []
        if system_instruction:
            messages.append(SystemMessage(content=system_instruction))
        messages.append(HumanMessage(content=prompt))

        last_error: Exception | None = None
        for attempt in range(max_retries):
            start = time.perf_counter()
            try:
                response = await asyncio.to_thread(self._json_llm.invoke, messages)
                latency_ms = (time.perf_counter() - start) * 1000
                self._account_tokens(response, latency_ms)
                text = response.content if isinstance(response.content, str) else str(response.content)
                text = text.strip()
                if text.startswith("```"):
                    lines = text.splitlines()
                    if lines[0].startswith("```"):
                        lines = lines[1:]
                    if lines and lines[-1].startswith("```"):
                        lines = lines[:-1]
                    text = "\n".join(lines).strip()
                return json.loads(text or "{}")
            except json.JSONDecodeError as exc:
                last_error = exc
                if attempt < max_retries - 1:
                    await asyncio.sleep(2 ** attempt)
            except Exception as exc:
                last_error = exc
                if "429" in str(exc) or "RESOURCE_EXHAUSTED" in str(exc):
                    sleep_time = 15.0 * (2 ** attempt)
                    logger.warning("gemini.rate_limit_backoff", attempt=attempt, sleep_s=sleep_time, error=str(exc))
                    await asyncio.sleep(sleep_time)
                elif attempt < max_retries - 1:
                    await asyncio.sleep(2 ** attempt)

        raise RuntimeError(f"Gemini JSON generation failed after {max_retries} attempts: {last_error}")

    async def generate_text(
        self,
        prompt: str,
        system_instruction: str | None = None,
        max_retries: int = 3,
    ) -> str:
        messages = []
        if system_instruction:
            messages.append(SystemMessage(content=system_instruction))
        messages.append(HumanMessage(content=prompt))

        last_error: Exception | None = None
        for attempt in range(max_retries):
            start = time.perf_counter()
            try:
                response = await asyncio.to_thread(self._text_llm.invoke, messages)
                latency_ms = (time.perf_counter() - start) * 1000
                self._account_tokens(response, latency_ms)
                content = response.content
                return content if isinstance(content, str) else str(content)
            except Exception as exc:
                last_error = exc
                if attempt < max_retries - 1:
                    await asyncio.sleep(2 ** attempt)

        raise RuntimeError(f"Gemini text generation failed after {max_retries} attempts: {last_error}")

    def _account_tokens(self, response: Any, latency_ms: float) -> None:
        self.total_calls += 1
        self.total_latency_ms += latency_ms
        metadata = getattr(response, "response_metadata", {}) or {}
        usage = metadata.get("usage_metadata") or metadata.get("token_usage") or {}
        self.total_input_tokens += usage.get("prompt_token_count", usage.get("input_tokens", 0)) or 0
        self.total_output_tokens += usage.get("candidates_token_count", usage.get("output_tokens", 0)) or 0

    def get_stats(self) -> dict[str, Any]:
        return {
            "total_calls": self.total_calls,
            "total_input_tokens": self.total_input_tokens,
            "total_output_tokens": self.total_output_tokens,
            "total_latency_ms": self.total_latency_ms,
            "model": settings.GEMINI_MODEL,
        }


_gemini_client: GeminiClient | None = None


def get_gemini_client() -> GeminiClient:
    global _gemini_client
    if _gemini_client is None:
        _gemini_client = GeminiClient()
    return _gemini_client


def is_gemini_available() -> bool:
    """Check whether the Gemini API key is configured."""
    return bool(settings.GEMINI_API_KEY)
