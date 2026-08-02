"""Shared type definitions for the Graph RAG backend."""

from __future__ import annotations

from datetime import datetime
from enum import Enum
from typing import Any, Literal

from pydantic import BaseModel, Field


class UserRole(str, Enum):
    OWNER = "owner"
    ADMIN = "admin"
    MEMBER = "member"


class DocumentType(str, Enum):
    PDF = "pdf"
    DOCX = "docx"
    PPTX = "pptx"
    CSV = "csv"
    XLSX = "xlsx"
    IMAGE = "image"
    AUDIO = "audio"
    ZIP = "zip"
    TEXT = "text"
    UNKNOWN = "unknown"


class JobStatus(str, Enum):
    PENDING = "pending"
    PROCESSING = "processing"
    COMPLETED = "completed"
    FAILED = "failed"


class EntityType(str, Enum):
    COUNTRY = "Country"
    SERVER = "Server"
    EMPLOYEE = "Employee"
    DEPARTMENT = "Department"
    POLICY = "Policy"
    TECHNOLOGY = "Technology"
    DATABASE = "Database"
    APPLICATION = "Application"


class RelationshipType(str, Enum):
    STORED_IN = "stored_in"
    APPROVED_BY = "approved_by"
    BELONGS_TO = "belongs_to"
    REGULATED_BY = "regulated_by"
    USES = "uses"
    CONNECTED_TO = "connected_to"
    ENCRYPTED_BY = "encrypted_by"
    DEPENDS_ON = "depends_on"


class ChunkMetadata(BaseModel):
    file: str
    page: int | None = None
    paragraph: int | None = None
    timestamp_start: float | None = None
    timestamp_end: float | None = None
    section: str | None = None
    language: str | None = None
    author: str | None = None
    document_type: DocumentType = DocumentType.UNKNOWN
    sheet_name: str | None = None
    row: int | None = None
    column: str | None = None
    confidence: float = 1.0


class DocumentChunk(BaseModel):
    chunk_id: str
    document_id: str
    text: str
    metadata: ChunkMetadata
    token_count: int = 0


class StandardizedDocument(BaseModel):
    document_id: str
    user_id: str
    title: str
    document_type: DocumentType
    language: str | None = None
    author: str | None = None
    chunks: list[DocumentChunk] = Field(default_factory=list)
    raw_metadata: dict[str, Any] = Field(default_factory=dict)
    quality_score: float = 1.0
    created_at: datetime = Field(default_factory=datetime.utcnow)


class ExtractedEntity(BaseModel):
    name: str
    entity_type: EntityType
    description: str | None = None
    source_chunk_ids: list[str] = Field(default_factory=list)
    confidence: float = 1.0


class ExtractedRelationship(BaseModel):
    source_entity: str
    source_type: EntityType
    relationship_type: RelationshipType
    target_entity: str
    target_type: EntityType
    source_chunk_ids: list[str] = Field(default_factory=list)
    confidence: float = 1.0


class RetrievedChunk(BaseModel):
    chunk_id: str
    document_id: str
    text: str
    metadata: ChunkMetadata
    vector_score: float = 0.0
    graph_score: float = 0.0
    recency_score: float = 0.0
    source_confidence: float = 1.0
    combined_score: float = 0.0


class GraphContext(BaseModel):
    entities: list[dict[str, Any]] = Field(default_factory=list)
    relationships: list[dict[str, Any]] = Field(default_factory=list)
    graph_score: float = 0.0


class Citation(BaseModel):
    claim: str
    document_id: str
    document_name: str
    page: int | None = None
    paragraph: int | None = None
    timestamp_start: float | None = None
    timestamp_end: float | None = None
    sheet_name: str | None = None
    row: int | None = None
    confidence: float = 1.0
    source_reference: str = ""


class ConfidenceBreakdown(BaseModel):
    retrieval_score: float = 0.0
    embedding_similarity: float = 0.0
    graph_score: float = 0.0
    llm_confidence: float = 0.0
    citation_coverage: float = 0.0
    overall: float = 0.0


class QueryResponse(BaseModel):
    answer: str
    confidence: ConfidenceBreakdown
    sources: list[Citation] = Field(default_factory=list)
    knowledge_graph_context: GraphContext = Field(default_factory=GraphContext)
    reasoning_trace: list[str] = Field(default_factory=list)
    metadata: dict[str, Any] = Field(default_factory=dict)
    status: Literal["success", "low_confidence", "unknown"] = "success"
    rejection_reason: str | None = None


class AuthUser(BaseModel):
    uid: str
    email: str | None = None
    role: UserRole = UserRole.MEMBER
    tenant_id: str | None = None


class PaginationMeta(BaseModel):
    total: int
    page: int
    limit: int
    total_pages: int


class ApiSuccessResponse(BaseModel):
    success: bool = True
    data: Any
    pagination: PaginationMeta | None = None


class ApiErrorDetail(BaseModel):
    code: str
    message: str
    fields: dict[str, Any] = Field(default_factory=dict)


class ApiErrorResponse(BaseModel):
    success: bool = False
    error: ApiErrorDetail


class UploadJob(BaseModel):
    job_id: str
    user_id: str
    filename: str
    file_hash: str
    status: JobStatus
    document_id: str | None = None
    error_message: str | None = None
    created_at: datetime = Field(default_factory=datetime.utcnow)
    updated_at: datetime = Field(default_factory=datetime.utcnow)
    progress: float = 0.0
    stage: str = "queued"


class DocumentRecord(BaseModel):
    document_id: str
    user_id: str
    filename: str
    file_hash: str
    document_type: DocumentType
    title: str
    chunk_count: int = 0
    entity_count: int = 0
    relationship_count: int = 0
    status: JobStatus = JobStatus.COMPLETED
    created_at: datetime = Field(default_factory=datetime.utcnow)
    updated_at: datetime = Field(default_factory=datetime.utcnow)
    metadata: dict[str, Any] = Field(default_factory=dict)


class SessionRecord(BaseModel):
    session_id: str
    user_id: str
    refresh_token_hash: str
    expires_at: datetime
    created_at: datetime = Field(default_factory=datetime.utcnow)
    revoked: bool = False
