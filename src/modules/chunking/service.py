"""Chunking layer — recursive and semantic chunking."""

from __future__ import annotations

import re

from src.config.env import settings
from src.config.logging_config import get_logger
from src.types import ChunkMetadata, DocumentChunk, DocumentType, StandardizedDocument
from src.utils.chunk_id import generate_chunk_id
from src.utils.token_compare import count_tokens, truncate_to_token_limit

logger = get_logger(__name__)


class ChunkingService:
    def __init__(self) -> None:
        self._chunk_size = settings.CHUNK_SIZE
        self._chunk_overlap = settings.CHUNK_OVERLAP

    def chunk_document(self, document: StandardizedDocument) -> StandardizedDocument:
        if document.document_type in (DocumentType.CSV, DocumentType.XLSX):
            return self._chunk_tabular(document)
        return self._chunk_prose(document)

    def _chunk_prose(self, document: StandardizedDocument) -> StandardizedDocument:
        new_chunks: list[DocumentChunk] = []
        chunk_index = 0

        for source_chunk in document.chunks:
            text = source_chunk.text
            if count_tokens(text) <= self._chunk_size:
                new_chunks.append(
                    DocumentChunk(
                        chunk_id=generate_chunk_id(document.document_id, chunk_index),
                        document_id=document.document_id,
                        text=text,
                        metadata=source_chunk.metadata,
                        token_count=count_tokens(text),
                    )
                )
                chunk_index += 1
                continue

            sub_chunks = self._recursive_split(text)
            for sub_text in sub_chunks:
                new_chunks.append(
                    DocumentChunk(
                        chunk_id=generate_chunk_id(document.document_id, chunk_index),
                        document_id=document.document_id,
                        text=sub_text,
                        metadata=source_chunk.metadata,
                        token_count=count_tokens(sub_text),
                    )
                )
                chunk_index += 1

        document.chunks = new_chunks
        logger.info(
            "chunking.prose_complete",
            document_id=document.document_id,
            chunk_count=len(new_chunks),
        )
        return document

    def _chunk_tabular(self, document: StandardizedDocument) -> StandardizedDocument:
        new_chunks: list[DocumentChunk] = []
        for idx, chunk in enumerate(document.chunks):
            new_chunks.append(
                DocumentChunk(
                    chunk_id=generate_chunk_id(document.document_id, idx),
                    document_id=document.document_id,
                    text=chunk.text,
                    metadata=chunk.metadata,
                    token_count=count_tokens(chunk.text),
                )
            )
        document.chunks = new_chunks
        logger.info(
            "chunking.tabular_complete",
            document_id=document.document_id,
            chunk_count=len(new_chunks),
        )
        return document

    def _recursive_split(self, text: str) -> list[str]:
        separators = ["\n\n", "\n", ". ", " "]
        return self._split_text(text, separators)

    def _split_text(self, text: str, separators: list[str]) -> list[str]:
        if count_tokens(text) <= self._chunk_size:
            return [text]

        if not separators:
            return [truncate_to_token_limit(text, self._chunk_size)]

        separator = separators[0]
        remaining_separators = separators[1:]
        parts = text.split(separator)
        chunks: list[str] = []
        current = ""

        for part in parts:
            candidate = f"{current}{separator}{part}" if current else part
            if count_tokens(candidate) <= self._chunk_size:
                current = candidate
            else:
                if current:
                    chunks.append(current.strip())
                if count_tokens(part) > self._chunk_size:
                    chunks.extend(self._split_text(part, remaining_separators))
                    current = ""
                else:
                    current = part

        if current.strip():
            overlap_text = self._get_overlap(current)
            chunks.append(current.strip())
            if overlap_text and chunks:
                chunks[-1] = overlap_text + " " + chunks[-1]

        return [c for c in chunks if c.strip()]

    def _get_overlap(self, text: str) -> str:
        words = text.split()
        overlap_words = max(1, self._chunk_overlap // 4)
        return " ".join(words[-overlap_words:])
