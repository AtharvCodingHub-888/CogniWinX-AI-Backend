"""Speech-to-text pipeline using Faster-Whisper."""

from __future__ import annotations

import asyncio
from pathlib import Path
from typing import Any

from src.config.env import settings
from src.config.logging_config import get_logger

logger = get_logger(__name__)

_whisper_model = None


def _get_whisper_model():
    global _whisper_model
    if _whisper_model is None:
        from faster_whisper import WhisperModel
        _whisper_model = WhisperModel(settings.WHISPER_MODEL, device="cpu", compute_type="int8")
    return _whisper_model


class SpeechService:
    async def transcribe(self, file_path: Path) -> dict[str, Any]:
        logger.info("speech.transcribe_start", file_path=str(file_path))
        model = _get_whisper_model()

        def _run_transcription():
            segments, info = model.transcribe(str(file_path), beam_size=5, word_timestamps=True)
            segment_list = []
            full_text_parts = []
            confidences = []

            for segment in segments:
                segment_data = {
                    "start": segment.start,
                    "end": segment.end,
                    "text": segment.text.strip(),
                    "confidence": segment.avg_logprob,
                }
                segment_list.append(segment_data)
                full_text_parts.append(segment.text.strip())
                confidences.append(max(0.0, min(1.0, (segment.avg_logprob + 1.0))))

            return {
                "text": " ".join(full_text_parts),
                "language": info.language,
                "segments": segment_list,
                "confidence": sum(confidences) / len(confidences) if confidences else 0.0,
            }

        result = await asyncio.to_thread(_run_transcription)
        logger.info(
            "speech.transcribe_complete",
            file_path=str(file_path),
            segment_count=len(result["segments"]),
            confidence=result["confidence"],
        )
        return result
