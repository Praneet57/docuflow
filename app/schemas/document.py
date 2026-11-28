"""
app/schemas/document.py

Pydantic v2 request/response schemas for document endpoints.
These are separate from ORM models — they define the API contract.
"""

import uuid
from datetime import datetime

from pydantic import BaseModel, Field, ConfigDict

from app.models.document import DocumentStatus, DocumentType


# ── Upload response ───────────────────────────────────────────────────────────

class DocumentUploadResponse(BaseModel):
    """Returned immediately after a file is uploaded."""

    model_config = ConfigDict(from_attributes=True)

    document_id: uuid.UUID
    original_filename: str
    file_size_bytes: int
    mime_type: str
    status: DocumentStatus
    message: str = "Document queued for processing."
    created_at: datetime


# ── Status / detail response ─────────────────────────────────────────────────

class ExtractionSummary(BaseModel):
    """Lightweight extraction result embedded in document responses."""

    model_config = ConfigDict(from_attributes=True)

    detected_document_type: str | None
    confidence_score: float | None
    requires_review: bool
    validation_errors: list | None
    extracted_data: dict | None
    corrected_data: dict | None
    processing_time_ms: int | None
    ollama_model_used: str | None


class DocumentStatusResponse(BaseModel):
    """Full document detail including extraction result."""

    model_config = ConfigDict(from_attributes=True)

    document_id: uuid.UUID = Field(alias="id")
    original_filename: str
    file_size_bytes: int
    mime_type: str
    document_type: DocumentType
    status: DocumentStatus
    error_message: str | None
    created_at: datetime
    updated_at: datetime
    extraction: ExtractionSummary | None = None


# ── List response ─────────────────────────────────────────────────────────────

class DocumentListItem(BaseModel):
    """Compact document representation for list endpoints."""

    model_config = ConfigDict(from_attributes=True)

    document_id: uuid.UUID = Field(alias="id")
    original_filename: str
    document_type: DocumentType
    status: DocumentStatus
    created_at: datetime


class DocumentListResponse(BaseModel):
    """Paginated list of documents."""

    items: list[DocumentListItem]
    total: int
    page: int
    page_size: int
    pages: int


# ── Review schemas ────────────────────────────────────────────────────────────

class ReviewSubmission(BaseModel):
    """
    Payload for a reviewer submitting corrected extraction data.
    corrected_data must match the structure of extracted_data.
    """

    corrected_data: dict = Field(
        ...,
        description="Corrected version of the extracted fields.",
    )
    notes: str | None = Field(
        default=None,
        max_length=2000,
        description="Optional reviewer notes or rejection reason.",
    )


class ReviewResponse(BaseModel):
    """Returned after a reviewer submits a correction."""

    model_config = ConfigDict(from_attributes=True)

    document_id: uuid.UUID
    status: DocumentStatus
    reviewed_at: datetime | None
    notes: str | None
    message: str
