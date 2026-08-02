"""Citation engine — per-claim source resolution."""

from __future__ import annotations

import re
from typing import Any

from src.config.logging_config import get_logger
from src.types import Citation, RetrievedChunk

logger = get_logger(__name__)


class CitationEngine:
    def build_citations(
        self,
        answer: str,
        chunks: list[RetrievedChunk],
        cited_source_indices: list[int],
    ) -> list[Citation]:
        citations: list[Citation] = []
        seen_indices: set[int] = set()

        inline_refs = re.findall(r"\[SOURCE:(\d+)\]", answer)
        all_indices = set(cited_source_indices)
        for ref in inline_refs:
            all_indices.add(int(ref))

        sentences = re.split(r"(?<=[.!?])\s+", answer)
        for idx in sorted(all_indices):
            if idx in seen_indices or idx >= len(chunks):
                continue
            seen_indices.add(idx)
            chunk = chunks[idx]
            meta = chunk.metadata

            claim = self._find_claim_for_source(sentences, idx)
            source_ref = self._build_source_reference(chunk)

            citations.append(
                Citation(
                    claim=claim,
                    document_id=chunk.document_id,
                    document_name=meta.file or chunk.document_id,
                    page=meta.page,
                    paragraph=meta.paragraph,
                    timestamp_start=meta.timestamp_start,
                    timestamp_end=meta.timestamp_end,
                    sheet_name=meta.sheet_name,
                    row=meta.row,
                    confidence=meta.confidence,
                    source_reference=source_ref,
                )
            )

        logger.info("citation.built", citation_count=len(citations))
        return citations

    def _find_claim_for_source(self, sentences: list[str], source_idx: int) -> str:
        marker = f"[SOURCE:{source_idx}]"
        for sentence in sentences:
            if marker in sentence:
                return sentence.replace(marker, "").strip()
        return sentences[0] if sentences else ""

    def _build_source_reference(self, chunk: RetrievedChunk) -> str:
        meta = chunk.metadata
        parts = [f"document:{chunk.document_id}"]
        if meta.file:
            parts.append(f"file:{meta.file}")
        if meta.page:
            parts.append(f"page:{meta.page}")
        if meta.timestamp_start is not None:
            parts.append(f"timestamp:{meta.timestamp_start}-{meta.timestamp_end}")
        if meta.sheet_name:
            parts.append(f"sheet:{meta.sheet_name}")
        if meta.row:
            parts.append(f"row:{meta.row}")
        return "/".join(parts)

    def validate_citation_accuracy(
        self,
        citations: list[Citation],
        chunks: list[RetrievedChunk],
    ) -> float:
        if not citations:
            return 0.0
        accurate = 0
        for citation in citations:
            matching = [
                c for c in chunks
                if c.document_id == citation.document_id
            ]
            if matching:
                accurate += 1
        return accurate / len(citations)
