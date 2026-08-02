"""OCR pipeline using EasyOCR."""

from __future__ import annotations

import asyncio
from pathlib import Path
from typing import Any

from src.config.env import settings
from src.config.logging_config import get_logger

logger = get_logger(__name__)

_ocr_reader = None


def _get_ocr_reader():
    global _ocr_reader
    if _ocr_reader is None:
        import easyocr
        _ocr_reader = easyocr.Reader([settings.OCR_LANGUAGE], gpu=False, verbose=False)
    return _ocr_reader


class OCRService:
    async def process_image(self, file_path: Path) -> dict[str, Any]:
        logger.info("ocr.start", file_path=str(file_path))
        reader = _get_ocr_reader()
        results = await asyncio.to_thread(reader.readtext, str(file_path))

        text_parts: list[str] = []
        confidences: list[float] = []
        blocks: list[dict[str, Any]] = []

        for bbox, text, confidence in results:
            text_parts.append(text)
            confidences.append(confidence)
            blocks.append({
                "text": text,
                "confidence": confidence,
                "bbox": bbox,
            })

        full_text = "\n".join(text_parts)
        avg_confidence = sum(confidences) / len(confidences) if confidences else 0.0

        logger.info(
            "ocr.complete",
            file_path=str(file_path),
            block_count=len(blocks),
            avg_confidence=avg_confidence,
        )

        return {
            "text": full_text,
            "confidence": avg_confidence,
            "blocks": blocks,
            "requires_ocr": False,
        }

    async def process_pdf_page(self, page_image_path: Path) -> dict[str, Any]:
        return await self.process_image(page_image_path)

    async def enrich_scanned_pages(
        self,
        pages: list[dict[str, Any]],
        file_path: Path,
    ) -> list[dict[str, Any]]:
        enriched = []
        for page in pages:
            if page.get("is_scanned") or page.get("requires_ocr"):
                import fitz
                doc = fitz.open(str(file_path))
                page_idx = page.get("page", 1) - 1
                if 0 <= page_idx < len(doc):
                    pdf_page = doc[page_idx]
                    pix = pdf_page.get_pixmap(dpi=200)
                    temp_path = file_path.parent / f"ocr_page_{page_idx}.png"
                    pix.save(str(temp_path))
                    ocr_result = await self.process_image(temp_path)
                    temp_path.unlink(missing_ok=True)
                    page["text"] = ocr_result["text"]
                    page["confidence"] = ocr_result["confidence"]
                    page["ocr_blocks"] = ocr_result["blocks"]
                doc.close()
            enriched.append(page)
        return enriched
