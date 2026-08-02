"""Gemini answer generation wrapper."""

from __future__ import annotations

from typing import Any

from pydantic import BaseModel, Field

from src.config.gemini import get_gemini_client
from src.config.logging_config import get_logger
from src.middleware.exceptions import LLMUpstreamError
from src.modules.prompt.service import PromptBuilder
from src.types import GraphContext, RetrievedChunk

logger = get_logger(__name__)


class AnswerGenerationSchema(BaseModel):
    answer: str
    confidence: float = Field(ge=0.0, le=1.0)
    cited_sources: list[int] = Field(default_factory=list)
    reasoning: list[str] = Field(default_factory=list)


class GenerationService:
    def __init__(self) -> None:
        self._prompt_builder = PromptBuilder()
        self._gemini = get_gemini_client()

    async def generate_answer(
        self,
        question: str,
        chunks: list[RetrievedChunk],
        graph_context: GraphContext,
    ) -> dict[str, Any]:
        if not chunks:
            return {
                "answer": "insufficient evidence to answer",
                "confidence": 0.0,
                "cited_sources": [],
                "reasoning": ["No relevant chunks retrieved"],
            }

        system_prompt, user_prompt = self._prompt_builder.build_answer_prompt(
            question, chunks, graph_context
        )

        try:
            result = await self._gemini.generate_json(
                prompt=user_prompt,
                system_instruction=system_prompt,
            )
            validated = AnswerGenerationSchema.model_validate(result)
            logger.info(
                "generation.complete",
                answer_length=len(validated.answer),
                confidence=validated.confidence,
            )
            return validated.model_dump()
        except Exception as exc:
            logger.error("generation.failed", error=str(exc))
            raise LLMUpstreamError(f"Gemini answer generation failed: {exc}") from exc

    async def compliance_reasoning(
        self,
        question: str,
        policy_context: str,
    ) -> dict[str, Any]:
        prompt = f"""Analyze whether the following scenario violates the stated policy.
Return JSON: {{"violates": true/false, "reasoning": "...", "confidence": 0.0-1.0}}

Policy:
{policy_context}

Scenario:
{question}"""
        try:
            return await self._gemini.generate_json(prompt=prompt)
        except Exception as exc:
            raise LLMUpstreamError(f"Compliance reasoning failed: {exc}") from exc
