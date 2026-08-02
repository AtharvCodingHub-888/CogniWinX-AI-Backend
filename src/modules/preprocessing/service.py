"""Document preprocessing layer."""

from __future__ import annotations

import re
import unicodedata

from langdetect import detect, LangDetectException

from src.config.logging_config import get_logger
from src.modules.ingestion.service import ParseResult
from src.utils.token_compare import count_tokens

logger = get_logger(__name__)

HEADER_FOOTER_PATTERNS = [
    re.compile(r"^Page \d+ of \d+$", re.MULTILINE),
    re.compile(r"^Confidential$", re.MULTILINE | re.IGNORECASE),
    re.compile(r"^\d+$", re.MULTILINE),
]


class PreprocessingService:
    MIN_TEXT_LENGTH = 10
    MIN_QUALITY_SCORE = 0.1

    def preprocess(self, parse_result: ParseResult) -> ParseResult:
        text = self._normalize_unicode(parse_result.text)
        text = self._clean_whitespace(text)
        text = self._strip_headers_footers(text)
        text = self._remove_noise(text)
        text = self._deduplicate_pages(text)

        language = self._detect_language(text)
        token_count = count_tokens(text) if text else 0
        quality_score = self._quality_check(text, parse_result.confidence)

        metadata = {
            **parse_result.metadata,
            "language": language,
            "token_count": token_count,
            "quality_score": quality_score,
            "preprocessed": True,
        }

        processed_pages = []
        for page in parse_result.pages:
            page_text = self._clean_whitespace(self._normalize_unicode(page.get("text", "")))
            processed_pages.append({**page, "text": page_text})

        logger.info(
            "preprocessing.complete",
            text_length=len(text),
            language=language,
            token_count=token_count,
            quality_score=quality_score,
        )

        return ParseResult(
            text=text,
            metadata=metadata,
            pages=processed_pages,
            confidence=quality_score,
        )

    def _normalize_unicode(self, text: str) -> str:
        return unicodedata.normalize("NFKC", text)

    def _clean_whitespace(self, text: str) -> str:
        text = re.sub(r"[\t\r\f\v]+", " ", text)
        text = re.sub(r"\n{3,}", "\n\n", text)
        text = re.sub(r" {2,}", " ", text)
        return text.strip()

    def _strip_headers_footers(self, text: str) -> str:
        for pattern in HEADER_FOOTER_PATTERNS:
            text = pattern.sub("", text)
        return text.strip()

    def _remove_noise(self, text: str) -> str:
        text = re.sub(r"[\x00-\x08\x0b\x0c\x0e-\x1f]", "", text)
        return text

    def _deduplicate_pages(self, text: str) -> str:
        paragraphs = text.split("\n\n")
        seen: set[str] = set()
        unique: list[str] = []
        for para in paragraphs:
            normalized = para.strip().lower()
            if normalized and normalized not in seen:
                seen.add(normalized)
                unique.append(para.strip())
        return "\n\n".join(unique)

    def _detect_language(self, text: str) -> str | None:
        if len(text) < 20:
            return None
        try:
            return detect(text)
        except LangDetectException:
            return None

    def _quality_check(self, text: str, parse_confidence: float) -> float:
        if len(text.strip()) < self.MIN_TEXT_LENGTH:
            return 0.0
        alpha_ratio = sum(c.isalpha() for c in text) / max(len(text), 1)
        quality = min(parse_confidence, alpha_ratio * 1.2)
        return max(0.0, min(1.0, quality))

    def is_acceptable_quality(self, quality_score: float) -> bool:
        return quality_score >= self.MIN_QUALITY_SCORE
