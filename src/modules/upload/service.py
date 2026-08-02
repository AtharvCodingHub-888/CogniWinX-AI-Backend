"""Upload module — validation, dedupe, async job queue."""

from __future__ import annotations

import mimetypes
import zipfile
from datetime import datetime, timezone
from pathlib import Path

import aiofiles

from src.config.env import settings
from src.config.logging_config import get_logger
from src.middleware.exceptions import (
    DuplicateDocumentError,
    UnsupportedFileTypeError,
    ValidationError,
)
from src.repositories.documents import DocumentsRepository
from src.repositories.upload_jobs import UploadJobsRepository
from src.types import DocumentType, JobStatus, UploadJob
from src.utils.chunk_id import compute_file_hash, generate_job_id

logger = get_logger(__name__)

ALLOWED_MIME_TYPES: dict[str, DocumentType] = {
    "application/pdf": DocumentType.PDF,
    "application/vnd.openxmlformats-officedocument.wordprocessingml.document": DocumentType.DOCX,
    "application/msword": DocumentType.DOCX,
    "text/plain": DocumentType.TEXT,
    "text/markdown": DocumentType.TEXT,
    "application/vnd.openxmlformats-officedocument.presentationml.presentation": DocumentType.PPTX,
    "application/vnd.ms-powerpoint": DocumentType.PPTX,
    "text/csv": DocumentType.CSV,
    "application/vnd.ms-excel": DocumentType.XLSX,
    "application/vnd.openxmlformats-officedocument.spreadsheetml.sheet": DocumentType.XLSX,
    "image/png": DocumentType.IMAGE,
    "image/jpeg": DocumentType.IMAGE,
    "image/jpg": DocumentType.IMAGE,
    "audio/mpeg": DocumentType.AUDIO,
    "audio/mp3": DocumentType.AUDIO,
    "audio/wav": DocumentType.AUDIO,
    "audio/x-wav": DocumentType.AUDIO,
    "application/zip": DocumentType.ZIP,
    "application/x-zip-compressed": DocumentType.ZIP,
}

ALLOWED_EXTENSIONS: dict[str, DocumentType] = {
    ".pdf": DocumentType.PDF,
    ".docx": DocumentType.DOCX,
    ".doc": DocumentType.DOCX,
    ".txt": DocumentType.TEXT,
    ".md": DocumentType.TEXT,
    ".pptx": DocumentType.PPTX,
    ".ppt": DocumentType.PPTX,
    ".csv": DocumentType.CSV,
    ".xlsx": DocumentType.XLSX,
    ".xls": DocumentType.XLSX,
    ".png": DocumentType.IMAGE,
    ".jpg": DocumentType.IMAGE,
    ".jpeg": DocumentType.IMAGE,
    ".mp3": DocumentType.AUDIO,
    ".wav": DocumentType.AUDIO,
    ".zip": DocumentType.ZIP,
}


class UploadService:
    def __init__(self) -> None:
        self._jobs = UploadJobsRepository()
        self._documents = DocumentsRepository()
        self._upload_dir = Path(settings.UPLOAD_DIR)
        self._upload_dir.mkdir(parents=True, exist_ok=True)

    def detect_document_type(self, filename: str, content_type: str | None) -> DocumentType:
        ext = Path(filename).suffix.lower()
        if ext in ALLOWED_EXTENSIONS:
            return ALLOWED_EXTENSIONS[ext]
        if content_type and content_type in ALLOWED_MIME_TYPES:
            return ALLOWED_MIME_TYPES[content_type]
        guessed, _ = mimetypes.guess_type(filename)
        if guessed and guessed in ALLOWED_MIME_TYPES:
            return ALLOWED_MIME_TYPES[guessed]
        raise UnsupportedFileTypeError(f"Unsupported file type: {filename}")

    def validate_file_size(self, size: int) -> None:
        if size <= 0:
            raise ValidationError("Empty file")
        if size > settings.max_upload_size_bytes:
            raise ValidationError(
                f"File exceeds maximum size of {settings.MAX_UPLOAD_SIZE_MB}MB"
            )

    def scan_for_malware(self, content: bytes) -> None:
        header = content[:4096].lower()
        if header.startswith(b"#!/bin/") or header.startswith(b"mz"):
            raise ValidationError("File failed security scan")

    async def check_duplicate(self, user_id: str, file_hash: str) -> None:
        existing = await self._documents.find_by_hash(user_id, file_hash)
        if existing:
            raise DuplicateDocumentError(
                f"Document with hash {file_hash[:12]}... already exists"
            )

    async def save_file(self, job_id: str, filename: str, content: bytes) -> Path:
        safe_name = Path(filename).name
        file_path = self._upload_dir / job_id / safe_name
        file_path.parent.mkdir(parents=True, exist_ok=True)
        async with aiofiles.open(file_path, "wb") as f:
            await f.write(content)
        return file_path

    async def create_upload_job(
        self,
        user_id: str,
        filename: str,
        content: bytes,
        content_type: str | None = None,
        source_system: str | None = None,
    ) -> UploadJob:
        self.validate_file_size(len(content))
        self.scan_for_malware(content)
        doc_type = self.detect_document_type(filename, content_type)
        file_hash = compute_file_hash(content)
        await self.check_duplicate(user_id, file_hash)

        job_id = generate_job_id()
        file_path = await self.save_file(job_id, filename, content)

        job = UploadJob(
            job_id=job_id,
            user_id=user_id,
            filename=filename,
            file_hash=file_hash,
            status=JobStatus.PENDING,
            stage="queued",
            progress=0.0,
        )
        job_doc = job.model_dump(mode="json")
        job_doc["file_path"] = str(file_path)
        job_doc["document_type"] = doc_type.value
        job_doc["content_type"] = content_type
        job_doc["source_system"] = source_system
        await self._jobs.create(job_doc)

        logger.info(
            "upload.job_created",
            job_id=job_id,
            user_id=user_id,
            filename=filename,
            document_type=doc_type.value,
            file_hash=file_hash[:12],
        )
        return job

    async def get_job(self, job_id: str, user_id: str) -> UploadJob | None:
        doc = await self._jobs.get_by_id(job_id, user_id)
        if doc is None:
            return None
        doc.pop("file_path", None)
        return UploadJob(**doc)

    async def update_job_status(
        self,
        job_id: str,
        status: JobStatus,
        stage: str,
        progress: float,
        document_id: str | None = None,
        error_message: str | None = None,
    ) -> None:
        update: dict = {
            "status": status.value,
            "stage": stage,
            "progress": progress,
            "updated_at": datetime.now(timezone.utc).isoformat(),
        }
        if document_id:
            update["document_id"] = document_id
        if error_message:
            update["error_message"] = error_message
        await self._jobs.update(job_id, update)

    async def get_pending_jobs(self, limit: int = 5) -> list[dict]:
        return await self._jobs.get_pending(limit)

    def safe_extract_zip(self, zip_path: Path, extract_dir: Path) -> list[Path]:
        extracted: list[Path] = []
        with zipfile.ZipFile(zip_path, "r") as zf:
            for member in zf.namelist():
                member_path = Path(member)
                if member_path.is_absolute() or ".." in member_path.parts:
                    raise ValidationError(f"Unsafe path in ZIP archive: {member}")
                target = (extract_dir / member_path).resolve()
                if not str(target).startswith(str(extract_dir.resolve())):
                    raise ValidationError(f"Zip-slip attempt detected: {member}")
                zf.extract(member, extract_dir)
                if target.is_file():
                    extracted.append(target)
        return extracted
