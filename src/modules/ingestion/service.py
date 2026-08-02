"""Document ingestion — format-specific parsers."""

from __future__ import annotations

import csv
import io
from abc import ABC, abstractmethod
from pathlib import Path
from typing import Any

import fitz
import pandas as pd
from docx import Document as DocxDocument
from pptx import Presentation

from src.config.logging_config import get_logger
from src.types import DocumentType

logger = get_logger(__name__)


class ParseResult:
    def __init__(
        self,
        text: str,
        metadata: dict[str, Any],
        pages: list[dict[str, Any]] | None = None,
        confidence: float = 1.0,
    ) -> None:
        self.text = text
        self.metadata = metadata
        self.pages = pages or []
        self.confidence = confidence


class BaseParser(ABC):
    @abstractmethod
    async def parse(self, file_path: Path, filename: str) -> ParseResult:
        pass


class PDFParser(BaseParser):
    async def parse(self, file_path: Path, filename: str) -> ParseResult:
        doc = fitz.open(str(file_path))
        pages: list[dict[str, Any]] = []
        full_text_parts: list[str] = []
        min_confidence = 1.0

        for page_num in range(len(doc)):
            page = doc[page_num]
            text = page.get_text("text").strip()
            is_scanned = len(text) < 20
            confidence = 0.5 if is_scanned else 1.0
            min_confidence = min(min_confidence, confidence)
            pages.append({
                "page": page_num + 1,
                "text": text,
                "is_scanned": is_scanned,
                "confidence": confidence,
            })
            if text:
                full_text_parts.append(text)

        doc.close()
        return ParseResult(
            text="\n\n".join(full_text_parts),
            metadata={"filename": filename, "page_count": len(pages)},
            pages=pages,
            confidence=min_confidence,
        )


class DOCXParser(BaseParser):
    async def parse(self, file_path: Path, filename: str) -> ParseResult:
        doc = DocxDocument(str(file_path))
        paragraphs = [p.text.strip() for p in doc.paragraphs if p.text.strip()]
        text = "\n\n".join(paragraphs)
        return ParseResult(
            text=text,
            metadata={"filename": filename, "paragraph_count": len(paragraphs)},
            pages=[{"page": 1, "text": text, "confidence": 1.0}],
            confidence=1.0,
        )


class PPTXParser(BaseParser):
    async def parse(self, file_path: Path, filename: str) -> ParseResult:
        prs = Presentation(str(file_path))
        slides: list[dict[str, Any]] = []
        full_text_parts: list[str] = []

        for idx, slide in enumerate(prs.slides):
            slide_texts: list[str] = []
            for shape in slide.shapes:
                if hasattr(shape, "text") and shape.text:
                    slide_texts.append(shape.text.strip())
            slide_text = "\n".join(slide_texts)
            slides.append({"page": idx + 1, "text": slide_text, "confidence": 1.0})
            if slide_text:
                full_text_parts.append(slide_text)

        return ParseResult(
            text="\n\n".join(full_text_parts),
            metadata={"filename": filename, "slide_count": len(slides)},
            pages=slides,
            confidence=1.0,
        )


class CSVParser(BaseParser):
    async def parse(self, file_path: Path, filename: str) -> ParseResult:
        rows: list[dict[str, Any]] = []
        text_parts: list[str] = []
        with open(file_path, newline="", encoding="utf-8-sig") as f:
            reader = csv.DictReader(f)
            headers = reader.fieldnames or []
            for row_idx, row in enumerate(reader, start=2):
                row_text = ", ".join(f"{k}: {v}" for k, v in row.items() if v)
                rows.append({"row": row_idx, "text": row_text, "data": row})
                text_parts.append(row_text)

        return ParseResult(
            text="\n".join(text_parts),
            metadata={"filename": filename, "headers": headers, "row_count": len(rows)},
            pages=rows,
            confidence=1.0,
        )


class XLSXParser(BaseParser):
    async def parse(self, file_path: Path, filename: str) -> ParseResult:
        sheets = pd.read_excel(str(file_path), sheet_name=None, engine="openpyxl")
        all_pages: list[dict[str, Any]] = []
        text_parts: list[str] = []

        for sheet_name, df in sheets.items():
            df = df.fillna("")
            for row_idx, row in df.iterrows():
                row_text = ", ".join(
                    f"{col}: {row[col]}" for col in df.columns if str(row[col]).strip()
                )
                all_pages.append({
                    "sheet_name": sheet_name,
                    "row": int(row_idx) + 2,
                    "text": row_text,
                })
                text_parts.append(f"[{sheet_name}] {row_text}")

        return ParseResult(
            text="\n".join(text_parts),
            metadata={"filename": filename, "sheet_count": len(sheets)},
            pages=all_pages,
            confidence=1.0,
        )


class ImageParser(BaseParser):
    async def parse(self, file_path: Path, filename: str) -> ParseResult:
        return ParseResult(
            text="",
            metadata={"filename": filename, "requires_ocr": True},
            pages=[{"page": 1, "text": "", "requires_ocr": True, "confidence": 0.0}],
            confidence=0.0,
        )


class AudioParser(BaseParser):
    async def parse(self, file_path: Path, filename: str) -> ParseResult:
        return ParseResult(
            text="",
            metadata={"filename": filename, "requires_transcription": True},
            pages=[{"page": 1, "text": "", "requires_transcription": True, "confidence": 0.0}],
            confidence=0.0,
        )


class TextParser(BaseParser):
    async def parse(self, file_path: Path, filename: str) -> ParseResult:
        text = file_path.read_text(encoding="utf-8", errors="replace")
        return ParseResult(
            text=text,
            metadata={"filename": filename},
            pages=[{"page": 1, "text": text, "confidence": 1.0}],
            confidence=1.0,
        )


class IngestionService:
    def __init__(self) -> None:
        self._parsers: dict[DocumentType, BaseParser] = {
            DocumentType.PDF: PDFParser(),
            DocumentType.DOCX: DOCXParser(),
            DocumentType.PPTX: PPTXParser(),
            DocumentType.CSV: CSVParser(),
            DocumentType.XLSX: XLSXParser(),
            DocumentType.IMAGE: ImageParser(),
            DocumentType.AUDIO: AudioParser(),
            DocumentType.TEXT: TextParser(),
        }

    async def parse_document(
        self,
        file_path: Path,
        filename: str,
        document_type: DocumentType,
    ) -> ParseResult:
        parser = self._parsers.get(document_type)
        if parser is None:
            raise ValueError(f"No parser for document type: {document_type}")
        logger.info("ingestion.parse_start", filename=filename, document_type=document_type.value)
        result = await parser.parse(file_path, filename)
        logger.info(
            "ingestion.parse_complete",
            filename=filename,
            text_length=len(result.text),
            confidence=result.confidence,
        )
        return result
