"""Hallucination guard — evidence check, source validation, thresholds."""

from __future__ import annotations

import re
from typing import Any

from src.config.env import settings
from src.config.logging_config import get_logger
from src.types import GraphContext, RetrievedChunk

logger = get_logger(__name__)

INSUFFICIENT_EVIDENCE_PHRASES = [
    "insufficient evidence",
    "i don't know",
    "cannot determine",
    "not enough information",
    "unable to answer",
]


class HallucinationGuard:
    async def validate(
        self,
        answer: str,
        chunks: list[RetrievedChunk],
        graph_context: GraphContext,
        cited_source_indices: list[int],
        llm_confidence: float,
    ) -> dict[str, Any]:
        checks: list[dict[str, Any]] = []

        unknown_check = self._check_unknown_detection(answer)
        checks.append(unknown_check)

        if unknown_check["passed"] and self._is_unknown_answer(answer):
            return {
                "passed": False,
                "status": "unknown",
                "reason": "Insufficient evidence to answer",
                "checks": checks,
            }

        evidence_check = self._check_evidence(answer, chunks)
        checks.append(evidence_check)

        source_check = self._check_source_validation(cited_source_indices, chunks)
        checks.append(source_check)

        citation_check = self._check_citation_validation(answer, cited_source_indices)
        checks.append(citation_check)

        graph_check = self._check_graph_validation(answer, graph_context)
        checks.append(graph_check)

        confidence_check = self._check_confidence_threshold(llm_confidence)
        checks.append(confidence_check)

        all_passed = all(c["passed"] for c in checks if c["name"] != "unknown_detection")

        if not all_passed:
            failed = [c for c in checks if not c["passed"]]
            reason = "; ".join(c["reason"] for c in failed)
            logger.warning("guard.rejected", reason=reason)
            return {
                "passed": False,
                "status": "low_confidence",
                "reason": reason,
                "checks": checks,
            }

        logger.info("guard.passed")
        return {
            "passed": True,
            "status": "success",
            "reason": None,
            "checks": checks,
        }

    def _is_unknown_answer(self, answer: str) -> bool:
        lower = answer.lower()
        return any(phrase in lower for phrase in INSUFFICIENT_EVIDENCE_PHRASES)

    def _check_unknown_detection(self, answer: str) -> dict[str, Any]:
        is_unknown = self._is_unknown_answer(answer)
        return {
            "name": "unknown_detection",
            "passed": True,
            "reason": "Answer indicates insufficient evidence" if is_unknown else "Answer provided",
        }

    def _check_evidence(self, answer: str, chunks: list[RetrievedChunk]) -> dict[str, Any]:
        if not chunks:
            return {"name": "evidence_check", "passed": False, "reason": "No retrieved evidence"}
        if self._is_unknown_answer(answer):
            return {"name": "evidence_check", "passed": True, "reason": "Unknown answer accepted"}

        sentences = re.split(r"(?<=[.!?])\s+", answer)
        factual_sentences = [s for s in sentences if len(s.split()) > 4 and not self._is_unknown_answer(s)]
        if not factual_sentences:
            return {"name": "evidence_check", "passed": True, "reason": "No factual claims"}

        chunk_texts = " ".join(c.text.lower() for c in chunks)
        unsupported = []
        for sentence in factual_sentences:
            keywords = [w.lower() for w in re.findall(r"\b\w{4,}\b", sentence)][:5]
            if keywords and not any(kw in chunk_texts for kw in keywords):
                unsupported.append(sentence[:50])

        if unsupported:
            return {
                "name": "evidence_check",
                "passed": False,
                "reason": f"Unsupported claims detected: {len(unsupported)}",
            }
        return {"name": "evidence_check", "passed": True, "reason": "All claims supported"}

    def _check_source_validation(
        self,
        cited_indices: list[int],
        chunks: list[RetrievedChunk],
    ) -> dict[str, Any]:
        if not cited_indices:
            return {"name": "source_validation", "passed": False, "reason": "No sources cited"}
        valid = all(0 <= idx < len(chunks) for idx in cited_indices)
        return {
            "name": "source_validation",
            "passed": valid,
            "reason": "All cited sources exist" if valid else "Invalid source indices",
        }

    def _check_citation_validation(self, answer: str, cited_indices: list[int]) -> dict[str, Any]:
        if self._is_unknown_answer(answer):
            return {"name": "citation_validation", "passed": True, "reason": "Unknown answer exempt"}

        inline_citations = re.findall(r"\[SOURCE:\d+\]", answer)
        sentences = re.split(r"(?<=[.!?])\s+", answer)
        factual = [s for s in sentences if len(s.split()) > 4 and not self._is_unknown_answer(s)]

        if not factual:
            return {"name": "citation_validation", "passed": True, "reason": "No factual sentences"}

        coverage = len(inline_citations) / max(len(factual), 1)
        passed = coverage >= settings.MIN_CITATION_COVERAGE or len(cited_indices) > 0
        return {
            "name": "citation_validation",
            "passed": passed,
            "reason": f"Citation coverage: {coverage:.2f}",
            "coverage": coverage,
        }

    def _check_graph_validation(self, answer: str, graph_context: GraphContext) -> dict[str, Any]:
        if not graph_context.entities:
            return {"name": "graph_validation", "passed": True, "reason": "No graph context to validate"}

        entity_names = {e.get("name", "").lower() for e in graph_context.entities}
        mentioned = []
        for name in entity_names:
            if name and name in answer.lower():
                mentioned.append(name)

        return {
            "name": "graph_validation",
            "passed": True,
            "reason": f"Graph entities mentioned: {len(mentioned)}",
        }

    def _check_confidence_threshold(self, confidence: float) -> dict[str, Any]:
        passed = confidence >= settings.MIN_OVERALL_CONFIDENCE
        return {
            "name": "confidence_threshold",
            "passed": passed,
            "reason": f"LLM confidence {confidence:.2f} vs threshold {settings.MIN_OVERALL_CONFIDENCE}",
        }
