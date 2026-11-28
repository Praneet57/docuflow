"""
app/models/document.py

Core ORM models for the document processing pipeline.

Tables:
    documents         — uploaded file metadata and processing status
    extraction_results — AI-extracted structured data per document
    audit_logs        — immutable record of every state change
"""

import enum
import uuid
from datetime import datetime

from sqlalchemy import (
    Boolean,
    DateTime,
    Enum,
    Float,
    ForeignKey,
    Integer,
    String,
    Text,
    func,
)
from sqlalchemy.dialects.postgresql import JSONB, UUID
from sqlalchemy.orm import Mapped, mapped_column, relationship

from app.database import Base


# ── Enums ─────────────────────────────────────────────────────────────────────

class DocumentStatus(str, enum.Enum):
    """
    Lifecycle states of a document through the processing pipeline.
    """
    PENDING = "pending"           # uploaded, waiting in queue
    PROCESSING = "processing"     # Celery task is actively running
    COMPLETED = "completed"       # extraction successful, confidence high
    REVIEW = "review"             # needs human review (low confidence or errors)
    APPROVED = "approved"         # human reviewer approved the extraction
    REJECTED = "rejected"         # human reviewer rejected the document
    FAILED = "failed"             # unrecoverable processing error


class DocumentType(str, enum.Enum):
    """
    Known document types the system can identify and extract.
    """
    INVOICE = "invoice"
    RESUME = "resume"
    PURCHASE_ORDER = "purchase_order"
    CONTRACT = "contract"
    RECEIPT = "receipt"
    UNKNOWN = "unknown"           # AI could not determine the type


class AuditAction(str, enum.Enum):
    """
    Actions that can appear in the audit log.
    """
    UPLOADED = "uploaded"
    PROCESSING_STARTED = "processing_started"
    OCR_COMPLETED = "ocr_completed"
    EXTRACTION_COMPLETED = "extraction_completed"
    EXTRACTION_FAILED = "extraction_failed"
    REVIEW_ASSIGNED = "review_assigned"
    CORRECTION_SUBMITTED = "correction_submitted"
    APPROVED = "approved"
    REJECTED = "rejected"
    DELETED = "deleted"


# ── Models ────────────────────────────────────────────────────────────────────

class Document(Base):
    """
    Stores metadata for every uploaded document.
    One document has one ExtractionResult and many AuditLog entries.
    """

    __tablename__ = "documents"

    # ── Primary key ───────────────────────────────────────────────────────────
    id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True),
        primary_key=True,
        default=uuid.uuid4,
        index=True,
    )

    # ── File metadata ─────────────────────────────────────────────────────────
    original_filename: Mapped[str] = mapped_column(String(512), nullable=False)
    stored_filename: Mapped[str] = mapped_column(
        String(512), nullable=False, unique=True
    )
    file_path: Mapped[str] = mapped_column(String(1024), nullable=False)
    file_size_bytes: Mapped[int] = mapped_column(Integer, nullable=False)
    mime_type: Mapped[str] = mapped_column(String(128), nullable=False)

    # SHA-256 hash of file content — used for duplicate detection
    content_hash: Mapped[str] = mapped_column(
        String(64), nullable=False, index=True
    )

    # ── Classification ────────────────────────────────────────────────────────
    document_type: Mapped[DocumentType] = mapped_column(
        Enum(DocumentType, name="document_type_enum"),
        nullable=False,
        default=DocumentType.UNKNOWN,
    )

    # ── Processing status ─────────────────────────────────────────────────────
    status: Mapped[DocumentStatus] = mapped_column(
        Enum(DocumentStatus, name="document_status_enum"),
        nullable=False,
        default=DocumentStatus.PENDING,
        index=True,
    )

    # Celery task ID — lets us track/cancel the background job
    celery_task_id: Mapped[str | None] = mapped_column(String(255), nullable=True)

    # Human-readable error message if processing failed
    error_message: Mapped[str | None] = mapped_column(Text, nullable=True)

    # ── Ownership ─────────────────────────────────────────────────────────────
    uploaded_by_id: Mapped[uuid.UUID | None] = mapped_column(
        UUID(as_uuid=True),
        ForeignKey("users.id", ondelete="SET NULL"),
        nullable=True,
        index=True,
    )

    # ── Timestamps ────────────────────────────────────────────────────────────
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True),
        server_default=func.now(),
        nullable=False,
    )
    updated_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True),
        server_default=func.now(),
        onupdate=func.now(),
        nullable=False,
    )

    # ── Relationships ─────────────────────────────────────────────────────────
    uploader: Mapped["User"] = relationship(  # type: ignore[name-defined]
        "User",
        back_populates="documents",
        lazy="select",
    )
    extraction_result: Mapped["ExtractionResult | None"] = relationship(
        "ExtractionResult",
        back_populates="document",
        uselist=False,       # one-to-one
        lazy="select",
        cascade="all, delete-orphan",
    )
    audit_logs: Mapped[list["AuditLog"]] = relationship(
        "AuditLog",
        back_populates="document",
        lazy="select",
        cascade="all, delete-orphan",
        order_by="AuditLog.created_at",
    )

    def __repr__(self) -> str:
        return (
            f"<Document id={self.id} "
            f"filename={self.original_filename!r} "
            f"status={self.status.value}>"
        )


class ExtractionResult(Base):
    """
    Stores the AI-extracted structured data for a document.
    One-to-one with Document.

    extracted_data holds the raw JSON output from Ollama after validation.
    validation_errors holds any Pydantic validation errors found.
    corrected_data holds the human-corrected version (if reviewed).
    """

    __tablename__ = "extraction_results"

    # ── Primary key ───────────────────────────────────────────────────────────
    id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True),
        primary_key=True,
        default=uuid.uuid4,
    )

    # ── Foreign key ───────────────────────────────────────────────────────────
    document_id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True),
        ForeignKey("documents.id", ondelete="CASCADE"),
        nullable=False,
        unique=True,   # enforces one-to-one
        index=True,
    )

    # ── OCR output ────────────────────────────────────────────────────────────
    # Raw text extracted by OCR/pypdf before sending to Ollama
    raw_text: Mapped[str | None] = mapped_column(Text, nullable=True)
    page_count: Mapped[int | None] = mapped_column(Integer, nullable=True)

    # ── AI extraction ─────────────────────────────────────────────────────────
    # The document type as identified by the LLM
    detected_document_type: Mapped[str | None] = mapped_column(
        String(64), nullable=True
    )

    # Structured JSON output from Ollama (validated by Pydantic)
    extracted_data: Mapped[dict | None] = mapped_column(JSONB, nullable=True)

    # Overall confidence score (0.0 – 1.0) derived from field-level scores
    confidence_score: Mapped[float | None] = mapped_column(Float, nullable=True)

    # Per-field confidence scores: {"vendor_name": 0.95, "total_amount": 0.72}
    field_confidence: Mapped[dict | None] = mapped_column(JSONB, nullable=True)

    # Pydantic validation errors, if any
    validation_errors: Mapped[list | None] = mapped_column(JSONB, nullable=True)

    # True if document was sent to human review queue
    requires_review: Mapped[bool] = mapped_column(
        Boolean, default=False, nullable=False
    )

    # ── Human review ──────────────────────────────────────────────────────────
    # Reviewer's corrected version of extracted_data
    corrected_data: Mapped[dict | None] = mapped_column(JSONB, nullable=True)
    reviewer_notes: Mapped[str | None] = mapped_column(Text, nullable=True)

    reviewed_by_id: Mapped[uuid.UUID | None] = mapped_column(
        UUID(as_uuid=True),
        ForeignKey("users.id", ondelete="SET NULL"),
        nullable=True,
    )
    reviewed_at: Mapped[datetime | None] = mapped_column(
        DateTime(timezone=True), nullable=True
    )

    # ── Processing metadata ───────────────────────────────────────────────────
    ollama_model_used: Mapped[str | None] = mapped_column(String(128), nullable=True)
    processing_time_ms: Mapped[int | None] = mapped_column(Integer, nullable=True)
    extraction_attempts: Mapped[int] = mapped_column(Integer, default=1, nullable=False)

    # ── Timestamps ────────────────────────────────────────────────────────────
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True),
        server_default=func.now(),
        nullable=False,
    )
    updated_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True),
        server_default=func.now(),
        onupdate=func.now(),
        nullable=False,
    )

    # ── Relationships ─────────────────────────────────────────────────────────
    document: Mapped["Document"] = relationship(
        "Document",
        back_populates="extraction_result",
    )
    reviewed_by: Mapped["User | None"] = relationship(  # type: ignore[name-defined]
        "User",
        foreign_keys=[reviewed_by_id],
        lazy="select",
    )

    def __repr__(self) -> str:
        return (
            f"<ExtractionResult document_id={self.document_id} "
            f"confidence={self.confidence_score} "
            f"requires_review={self.requires_review}>"
        )


class AuditLog(Base):
    """
    Immutable log of every significant event in a document's lifecycle.

    Rules:
    - Records are NEVER updated or deleted (append-only).
    - System actions have performed_by_id = NULL.
    - Human actions always have performed_by_id set.
    """

    __tablename__ = "audit_logs"

    # ── Primary key ───────────────────────────────────────────────────────────
    id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True),
        primary_key=True,
        default=uuid.uuid4,
    )

    # ── Foreign keys ──────────────────────────────────────────────────────────
    document_id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True),
        ForeignKey("documents.id", ondelete="CASCADE"),
        nullable=False,
        index=True,
    )
    performed_by_id: Mapped[uuid.UUID | None] = mapped_column(
        UUID(as_uuid=True),
        ForeignKey("users.id", ondelete="SET NULL"),
        nullable=True,  # NULL = system action
    )

    # ── Event details ─────────────────────────────────────────────────────────
    action: Mapped[AuditAction] = mapped_column(
        Enum(AuditAction, name="audit_action_enum"),
        nullable=False,
        index=True,
    )

    # Snapshot of data before the change (NULL for creation events)
    old_value: Mapped[dict | None] = mapped_column(JSONB, nullable=True)

    # Snapshot of data after the change
    new_value: Mapped[dict | None] = mapped_column(JSONB, nullable=True)

    # Free-text note about the action (e.g. rejection reason)
    notes: Mapped[str | None] = mapped_column(Text, nullable=True)

    # ── Timestamp ─────────────────────────────────────────────────────────────
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True),
        server_default=func.now(),
        nullable=False,
        index=True,
    )

    # ── Relationships ─────────────────────────────────────────────────────────
    document: Mapped["Document"] = relationship(
        "Document",
        back_populates="audit_logs",
    )
    performed_by_user: Mapped["User | None"] = relationship(  # type: ignore[name-defined]
        "User",
        back_populates="audit_logs",
        foreign_keys=[performed_by_id],
    )

    def __repr__(self) -> str:
        return (
            f"<AuditLog document_id={self.document_id} "
            f"action={self.action.value} "
            f"at={self.created_at}>"
        )
