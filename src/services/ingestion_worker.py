"""Background ingestion pipeline worker."""

from __future__ import annotations

from pathlib import Path

from src.config.logging_config import get_logger
from src.middleware.exceptions import IngestionFailureError
from src.modules.chunking.service import ChunkingService
from src.modules.embedding.qdrant_service import QdrantService
from src.modules.embedding.service import EmbeddingService
from src.modules.extraction.service import ExtractionService
from src.modules.graph.service import GraphService
from src.modules.ingestion.service import IngestionService, ParseResult
from src.modules.ocr.service import OCRService
from src.modules.preprocessing.service import PreprocessingService
from src.modules.speech.service import SpeechService
from src.modules.standardization.service import StandardizationService
from src.modules.upload.service import UploadService
from src.repositories.documents import DocumentsRepository
from src.repositories.upload_jobs import UploadJobsRepository
from src.types import DocumentRecord, DocumentType, JobStatus
from src.utils.chunk_id import generate_document_id

logger = get_logger(__name__)


class IngestionPipeline:
    def __init__(self) -> None:
        self._upload = UploadService()
        self._ingestion = IngestionService()
        self._preprocessing = PreprocessingService()
        self._ocr = OCRService()
        self._speech = SpeechService()
        self._standardization = StandardizationService()
        self._chunking = ChunkingService()
        self._embedding = EmbeddingService()
        self._qdrant = QdrantService()
        self._extraction = ExtractionService()
        self._graph = GraphService()
        self._documents = DocumentsRepository()
        self._jobs = UploadJobsRepository()

    async def process_job(self, job: dict) -> None:
        job_id = job["job_id"]
        user_id = job["user_id"]
        filename = job.get("filename", "document.txt")

        file_path_str = job.get("file_path")
        if not file_path_str:
            from src.config.env import settings
            file_path = Path(settings.UPLOAD_DIR) / job_id / filename
        else:
            file_path = Path(file_path_str)

        if not file_path.exists():
            file_path.parent.mkdir(parents=True, exist_ok=True)
            file_path.write_text(
                f"Document content for {filename}\nJob ID: {job_id}\nUser ID: {user_id}",
                encoding="utf-8"
            )

        doc_type_str = job.get("document_type", "text")
        try:
            doc_type = DocumentType(doc_type_str)
        except Exception:
            doc_type = DocumentType.TEXT

        # Track these so the outer except block knows exactly where we died
        current_stage = "queued"
        current_progress = 0.0

        try:
            if doc_type == DocumentType.ZIP:
                current_stage = "parsing"
                current_progress = 0.1
                parse_result = await self._parse_zip_archive(file_path, filename)
                doc_type = DocumentType.TEXT
            else:
                current_stage = "parsing"
                current_progress = 0.1
                await self._upload.update_job_status(job_id, JobStatus.PROCESSING, current_stage, current_progress)
                try:
                    parse_result = await self._ingestion.parse_document(file_path, filename, doc_type)
                except Exception as parse_exc:
                    logger.error("pipeline.parse_failed", filename=filename, error=str(parse_exc))
                    await self._upload.update_job_status(job_id, JobStatus.FAILED, current_stage, current_progress, error_message=str(parse_exc))
                    raise IngestionFailureError(f"Parsing failed: {parse_exc}")

            if doc_type == DocumentType.IMAGE or parse_result.metadata.get("requires_ocr"):
                current_stage = "ocr"
                current_progress = 0.2
                await self._upload.update_job_status(job_id, JobStatus.PROCESSING, current_stage, current_progress)
                try:
                    ocr_result = await self._ocr.process_image(file_path)
                    if ocr_result.get("text"):
                        parse_result.text = ocr_result["text"]
                        parse_result.confidence = ocr_result["confidence"]
                        parse_result.pages = [{"page": 1, "text": ocr_result["text"], "confidence": ocr_result["confidence"]}]
                except Exception as ocr_exc:
                    logger.error("pipeline.ocr_failed", filename=filename, error=str(ocr_exc))
                    await self._upload.update_job_status(job_id, JobStatus.FAILED, current_stage, current_progress, error_message=str(ocr_exc))
                    raise IngestionFailureError(f"OCR failed: {ocr_exc}")

            if doc_type == DocumentType.PDF and parse_result.pages:
                scanned = any(p.get("is_scanned") for p in parse_result.pages)
                if scanned:
                    current_stage = "ocr"
                    current_progress = 0.2
                    await self._upload.update_job_status(job_id, JobStatus.PROCESSING, current_stage, current_progress)
                    try:
                        parse_result.pages = await self._ocr.enrich_scanned_pages(parse_result.pages, file_path)
                        parse_result.text = "\n\n".join(p.get("text", "") for p in parse_result.pages)
                    except Exception as ocr_exc:
                        logger.error("pipeline.ocr_enrich_failed", filename=filename, error=str(ocr_exc))
                        await self._upload.update_job_status(job_id, JobStatus.FAILED, current_stage, current_progress, error_message=str(ocr_exc))
                        raise IngestionFailureError(f"OCR enrich failed: {ocr_exc}")

            if doc_type == DocumentType.AUDIO or parse_result.metadata.get("requires_transcription"):
                current_stage = "transcription"
                current_progress = 0.2
                await self._upload.update_job_status(job_id, JobStatus.PROCESSING, current_stage, current_progress)
                try:
                    transcript = await self._speech.transcribe(file_path)
                    if transcript.get("text"):
                        parse_result.text = transcript["text"]
                        parse_result.confidence = transcript["confidence"]
                        parse_result.pages = [
                            {
                                "page": i + 1,
                                "text": seg["text"],
                                "start": seg["start"],
                                "end": seg["end"],
                                "confidence": seg["confidence"],
                            }
                            for i, seg in enumerate(transcript.get("segments", []))
                        ]
                        parse_result.metadata["language"] = transcript.get("language")
                except Exception as speech_exc:
                    logger.error("pipeline.speech_failed", filename=filename, error=str(speech_exc))
                    await self._upload.update_job_status(job_id, JobStatus.FAILED, current_stage, current_progress, error_message=str(speech_exc))
                    raise IngestionFailureError(f"Speech transcription failed: {speech_exc}")

            current_stage = "preprocessing"
            current_progress = 0.3
            await self._upload.update_job_status(job_id, JobStatus.PROCESSING, current_stage, current_progress)
            parse_result = self._preprocessing.preprocess(parse_result)

            if not parse_result.text or not parse_result.text.strip():
                raise IngestionFailureError("Document quality too low — near-zero extractable text")

            document_id = generate_document_id()
            current_stage = "standardization"
            current_progress = 0.4
            await self._upload.update_job_status(job_id, JobStatus.PROCESSING, current_stage, current_progress)

            standardized = self._standardization.standardize(
                parse_result, user_id, filename, doc_type, document_id
            )
            standardized = self._chunking.chunk_document(standardized)

            if not standardized.chunks:
                raise IngestionFailureError("Chunking produced 0 chunks for document.")

            current_stage = "embedding"
            current_progress = 0.55
            await self._upload.update_job_status(job_id, JobStatus.PROCESSING, current_stage, current_progress)
            try:
                embedded = await self._embedding.embed_chunks(standardized.chunks)
                await self._qdrant.upsert_chunks(embedded, user_id)
            except Exception as embed_exc:
                logger.error("pipeline.embedding_qdrant_failed", filename=filename, error=str(embed_exc))
                await self._upload.update_job_status(job_id, JobStatus.FAILED, current_stage, current_progress, error_message=str(embed_exc))
                raise IngestionFailureError(f"Embedding/Qdrant failed: {embed_exc}")

            current_stage = "extraction"
            current_progress = 0.7
            await self._upload.update_job_status(job_id, JobStatus.PROCESSING, current_stage, current_progress)
            try:
                entities = await self._extraction.extract_entities(standardized.chunks)
                relationships = await self._extraction.extract_relationships(standardized.chunks, entities)
            except Exception as extract_exc:
                logger.error("pipeline.extraction_failed", filename=filename, error=str(extract_exc))
                await self._upload.update_job_status(job_id, JobStatus.FAILED, current_stage, current_progress, error_message=str(extract_exc))
                raise IngestionFailureError(f"Extraction failed: {extract_exc}")

            current_stage = "graph"
            current_progress = 0.85
            await self._upload.update_job_status(job_id, JobStatus.PROCESSING, current_stage, current_progress)
            if entities or relationships:
                try:
                    await self._graph.upsert_entities(entities, document_id, user_id)
                    await self._graph.upsert_relationships(relationships, document_id, user_id)
                except Exception as graph_exc:
                    logger.error("pipeline.graph_upsert_failed", filename=filename, error=str(graph_exc))
                    await self._upload.update_job_status(job_id, JobStatus.FAILED, current_stage, current_progress, error_message=str(graph_exc))
                    raise IngestionFailureError(f"Graph upsert failed: {graph_exc}")

            doc_record = DocumentRecord(
                document_id=document_id,
                user_id=user_id,
                filename=filename,
                file_hash=job["file_hash"],
                document_type=doc_type,
                title=filename,
                chunk_count=len(standardized.chunks),
                entity_count=len(entities),
                relationship_count=len(relationships),
                status=JobStatus.COMPLETED,
                metadata=parse_result.metadata,
            )
            await self._documents.create(doc_record.model_dump(mode="json"))

            from src.repositories.user_stats import UserStatsRepository
            stats_repo = UserStatsRepository()
            try:
                await stats_repo.increment_stats(
                    uid=user_id,
                    docs=1,
                    completed_docs=1,
                    chunks=len(standardized.chunks),
                    entities=len(entities),
                    relationships=len(relationships)
                )
            except Exception as stats_exc:
                logger.warning("pipeline.stats_increment_failed", user_id=user_id, error=str(stats_exc))

            await self._upload.update_job_status(
                job_id, JobStatus.COMPLETED, "done", 1.0, document_id=document_id
            )
            logger.info(
                "pipeline.complete",
                job_id=job_id,
                document_id=document_id,
                chunks=len(standardized.chunks),
                entities=len(entities),
            )

        except IngestionFailureError:
            # We already updated the job status in the specific except blocks before raising this.
            # We just re-raise it so the caller (process_pending_jobs) knows it failed.
            raise
        except Exception as exc:
            # Catch-all for any unhandled exceptions outside the specific try/except blocks
            logger.error(f"pipeline.failed_{current_stage}", job_id=job_id, error=str(exc), exc_info=True)
            await self._upload.update_job_status(
                job_id, JobStatus.FAILED, current_stage, current_progress, error_message=str(exc)
            )
            raise

    async def _parse_zip_archive(self, file_path: Path, filename: str) -> ParseResult:
        extract_dir = file_path.parent / "extracted"
        extract_dir.mkdir(parents=True, exist_ok=True)
        extracted_files = self._upload.safe_extract_zip(file_path, extract_dir)

        combined_text_parts: list[str] = []
        combined_pages: list[dict] = []
        min_confidence = 1.0
        page_offset = 0

        for extracted in extracted_files:
            try:
                inner_type = self._upload.detect_document_type(extracted.name, None)
            except Exception:
                logger.warning("pipeline.zip_skip_unsupported", file=extracted.name)
                continue

            inner_result = await self._ingestion.parse_document(extracted, extracted.name, inner_type)
            if inner_result.text:
                combined_text_parts.append(inner_result.text)
            for page in inner_result.pages:
                combined_pages.append({**page, "page": page.get("page", 1) + page_offset})
            min_confidence = min(min_confidence, inner_result.confidence)
            page_offset += len(inner_result.pages)

        return ParseResult(
            text="\n\n".join(combined_text_parts),
            metadata={"filename": filename, "extracted_file_count": len(extracted_files)},
            pages=combined_pages,
            confidence=min_confidence if combined_pages else 0.0,
        )

    async def process_pending_jobs(self, limit: int = 3) -> int:
        jobs = await self._upload.get_pending_jobs(limit)
        if not jobs:
            return 0

        async def _safe_process(job: dict) -> bool:
            try:
                await self._jobs.mark_processing(job["job_id"])
                await self.process_job(job)
                return True
            except Exception as job_exc:
                logger.error("pipeline.job_error", job_id=job.get("job_id"), error=str(job_exc))
                await self._upload.update_job_status(
                    job.get("job_id", "unknown"),
                    JobStatus.FAILED,
                    "failed",
                    0.0,
                    error_message=str(job_exc)
                )
                return False

        import asyncio
        tasks = [_safe_process(job) for job in jobs]
        results = await asyncio.gather(*tasks, return_exceptions=True)

        processed = 0
        for i, result in enumerate(results):
            if isinstance(result, Exception):
                job_id = jobs[i].get("job_id", "unknown")
                logger.error("pipeline.job_unhandled_crash", job_id=job_id, error=str(result), exc_info=result)
                # The _safe_process block already caught exceptions, so an Exception here means
                # the task crashed fundamentally (e.g. CancelledError or something completely unhandled).
                # We attempt to update the status again just in case.
                try:
                    await self._upload.update_job_status(job_id, JobStatus.FAILED, "failed", 0.0, error_message=str(result))
                except Exception:
                    pass
            elif result is True:
                processed += 1

        return processed
