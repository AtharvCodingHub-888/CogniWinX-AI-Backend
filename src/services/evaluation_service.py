"""Evaluation harness service."""

from __future__ import annotations

import json
from pathlib import Path
from typing import Any

from src.config.logging_config import get_logger
from src.modules.citation.service import CitationEngine
from src.modules.query.service import QueryService

logger = get_logger(__name__)

GOLDEN_SET_PATH = Path(__file__).parent.parent.parent / "evaluation" / "golden_qa_set.json"


class EvaluationService:
    def __init__(self) -> None:
        self._query_service = QueryService()
        self._citation_engine = CitationEngine()

    def load_golden_set(self) -> list[dict[str, Any]]:
        if not GOLDEN_SET_PATH.exists():
            return []
        with open(GOLDEN_SET_PATH, encoding="utf-8") as f:
            data = json.load(f)
        return data.get("questions", [])

    async def run_evaluation(self, user_id: str) -> dict[str, Any]:
        golden_set = self.load_golden_set()
        if not golden_set:
            return {"error": "Golden QA set not found or empty", "metrics": {}}

        results: list[dict[str, Any]] = []
        retrieval_precisions: list[float] = []
        hallucination_count = 0
        citation_accuracies: list[float] = []
        latencies: list[float] = []

        for item in golden_set:
            question = item["question"]
            expected_sources = set(item.get("expected_sources", []))
            expected_answer_contains = item.get("expected_answer_contains", [])

            response = await self._query_service.process_query(question, user_id)

            retrieved_docs = {
                s.document_id for s in response.sources
            }
            if expected_sources:
                relevant = len(retrieved_docs & expected_sources)
                precision = relevant / max(len(retrieved_docs), 1)
                retrieval_precisions.append(precision)

            is_hallucination = response.status == "success" and expected_answer_contains
            if is_hallucination:
                answer_lower = response.answer.lower()
                if not any(term.lower() in answer_lower for term in expected_answer_contains):
                    if "insufficient evidence" not in answer_lower:
                        hallucination_count += 1

            if response.sources:
                chunks = []
                citation_acc = self._citation_engine.validate_citation_accuracy(
                    response.sources, chunks
                )
                citation_accuracies.append(citation_acc)

            latency = response.metadata.get("latency", {}).get("total_ms", 0)
            latencies.append(latency)

            results.append({
                "question": question,
                "status": response.status,
                "confidence": response.confidence.overall,
                "source_count": len(response.sources),
            })

        total = len(golden_set)
        metrics = {
            "retrieval_precision": sum(retrieval_precisions) / max(len(retrieval_precisions), 1),
            "hallucination_rate": hallucination_count / max(total, 1),
            "hallucination_containment_rate": 1 - (hallucination_count / max(total, 1)),
            "citation_accuracy": sum(citation_accuracies) / max(len(citation_accuracies), 1),
            "citation_traceability": sum(1 for r in results if r["source_count"] > 0) / max(total, 1),
            "latency_p50_ms": sorted(latencies)[len(latencies) // 2] if latencies else 0,
            "latency_p95_ms": sorted(latencies)[int(len(latencies) * 0.95)] if latencies else 0,
            "total_questions": total,
        }

        logger.info("evaluation.complete", metrics=metrics)
        return {"metrics": metrics, "results": results}
