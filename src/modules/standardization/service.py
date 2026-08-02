"""Standardization layer — unified Document → Chunks → Metadata model."""

from __future__ import annotations

from src.config.logging_config import get_logger
from src.modules.ingestion.service import ParseResult
from src.types import (
    ChunkMetadata,
    DocumentChunk,
    DocumentType,
    StandardizedDocument,
)
from src.utils.chunk_id import generate_chunk_id, generate_document_id
from src.utils.token_compare import count_tokens

logger = get_logger(__name__)


class StandardizationService:
    def standardize(
        self,
        parse_result: ParseResult,
        user_id: str,
        filename: str,
        document_type: DocumentType,
        document_id: str | None = None,
    ) -> StandardizedDocument:
        doc_id = document_id or generate_document_id()
        chunks: list[DocumentChunk] = []

        if parse_result.pages:
            for idx, page in enumerate(parse_result.pages):
                page_text = page.get("text", "").strip()
                if not page_text:
                    continue
                metadata = ChunkMetadata(
                    file=filename,
                    page=page.get("page"),
                    paragraph=page.get("paragraph"),
                    timestamp_start=page.get("start"),
                    timestamp_end=page.get("end"),
                    section=page.get("section"),
                    language=parse_result.metadata.get("language"),
                    author=parse_result.metadata.get("author"),
                    document_type=document_type,
                    sheet_name=page.get("sheet_name"),
                    row=page.get("row"),
                    column=page.get("column"),
                    confidence=page.get("confidence", parse_result.confidence),
                )
                chunks.append(
                    DocumentChunk(
                        chunk_id=generate_chunk_id(doc_id, idx),
                        document_id=doc_id,
                        text=page_text,
                        metadata=metadata,
                        token_count=count_tokens(page_text),
                    )
                )
        elif parse_result.text.strip():
            metadata = ChunkMetadata(
                file=filename,
                page=1,
                language=parse_result.metadata.get("language"),
                document_type=document_type,
                confidence=parse_result.confidence,
            )
            chunks.append(
                DocumentChunk(
                    chunk_id=generate_chunk_id(doc_id, 0),
                    document_id=doc_id,
                    text=parse_result.text.strip(),
                    metadata=metadata,
                    token_count=count_tokens(parse_result.text),
                )
            )

        doc = StandardizedDocument(
            document_id=doc_id,
            user_id=user_id,
            title=filename,
            document_type=document_type,
            language=parse_result.metadata.get("language"),
            author=parse_result.metadata.get("author"),
            chunks=chunks,
            raw_metadata=parse_result.metadata,
            quality_score=parse_result.confidence,
        )

        logger.info(
            "standardization.complete",
            document_id=doc_id,
            chunk_count=len(chunks),
            quality_score=doc.quality_score,
        )
        return doc
