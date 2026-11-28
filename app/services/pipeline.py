"""
app/services/pipeline.py

Core async document processing pipeline.
Extracted into its own module so it can be called from:
  - Celery tasks (Phase 3)  — sync wrapper via asyncio.run()
  - Direct BackgroundTasks  — async directly (Phase 2 fallback)
  - Tests                   — awaited in pytest-asyncio fixtures
"""

import logging
import time
import uuid
from datetime import datetime, timezone

from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.database import AsyncSessionLocal
from app.models.document import (
    AuditAction,
    AuditLog,
    Document,
    DocumentStatus,
    DocumentType,
    ExtractionResult,
)
from app.services import ocr as ocr_service
from app.services.ollama import ollama_client
from app.services.validator import validate_and_score
from app.services.webhook import fire_webhook

logger = logging.getLogger(__name__)


# ── Helpers ───────────────────────────────────────────────────────────────────

def _map_type_string(type_str: str) -> DocumentType:
    """Convert LLM document type string → DocumentType enum safely."""
    try:
        return DocumentType(type_str.lower())
    except ValueError:
        return DocumentType.UNKNOWN


async def add_audit_log(
    db: AsyncSession,
    document_id: uuid.UUID,
    action: AuditAction,
    new_value: dict | None = None,
    old_value: dict | None = None,
    notes: str | None = None,
) -> None:
    """Append an immutable audit log entry and commit."""
    log = AuditLog(
        document_id=document_id,
        action=action,
        old_value=old_value,
        new_value=new_value,
        notes=notes,
    )
    db.add(log)
    await db.commit()


# ── Main pipeline ─────────────────────────────────────────────────────────────

class PipelineError(Exception):
    """Raised for errors that should trigger a Celery retry."""
    pass


class PermanentPipelineError(Exception):
    """Raised for errors where retrying will not help (e.g. corrupt file)."""
    pass


async def run(document_id: uuid.UUID) -> None:
    """
    Full async processing pipeline for a single document.

    Steps:
      1. Load document from DB
      2. Mark status → PROCESSING
      3. OCR / text extraction
      4. Ollama: identify document type
      5. Ollama: extract structured fields (JSON mode)
      6. Pydantic validation + confidence scoring
      7. Persist ExtractionResult
      8. Update document status → COMPLETED or REVIEW

    Creates its own AsyncSession so it works from both Celery workers
    and FastAPI BackgroundTasks (both run outside the request session).

    Raises:
      PipelineError            — transient, should be retried by Celery
      PermanentPipelineError   — permanent, should NOT be retried
    """
    async with AsyncSessionLocal() as db:
        # ── 1. Load document ───────────────────────────────────────────────────
        result = await db.execute(
            select(Document).where(Document.id == document_id)
        )
        document = result.scalar_one_or_none()
        if not document:
            raise PermanentPipelineError(
                f"Document {document_id} not found in database."
            )

        # Guard: skip if already processed (idempotent — safe to retry)
        if document.status in (DocumentStatus.COMPLETED, DocumentStatus.APPROVED):
            logger.info(
                "[%s] Already in status '%s', skipping.", document_id, document.status.value
            )
            return

        # ── 2. Mark as PROCESSING ──────────────────────────────────────────────
        document.status = DocumentStatus.PROCESSING
        await db.commit()
        await add_audit_log(db, document_id, AuditAction.PROCESSING_STARTED)

        start_time = time.monotonic()

        try:
            # ── 3. OCR / text extraction ───────────────────────────────────────
            logger.info("[%s] Step 1/4 — OCR extraction (%s).", document_id, document.mime_type)
            ocr_result = ocr_service.extract_text(document.file_path, document.mime_type)
            logger.info(
                "[%s] OCR done: %d chars via %s (scanned=%s).",
                document_id, ocr_result.char_count, ocr_result.method, ocr_result.is_scanned,
            )

            await add_audit_log(
                db, document_id, AuditAction.OCR_COMPLETED,
                new_value={
                    "method": ocr_result.method,
                    "char_count": ocr_result.char_count,
                    "page_count": ocr_result.page_count,
                    "is_scanned": ocr_result.is_scanned,
                },
            )

            if not ocr_result.text:
                raise PermanentPipelineError(
                    "No text could be extracted. If this is a scanned document, "
                    "ensure Tesseract OCR is installed and in PATH."
                )

            # ── 4. Ollama: identify document type ─────────────────────────────
            logger.info("[%s] Step 2/4 — Identifying document type.", document_id)
            try:
                type_result = await ollama_client.identify_document_type(ocr_result.text)
            except Exception as exc:
                # Ollama errors are transient → trigger retry
                raise PipelineError(f"Ollama type identification failed: {exc}") from exc

            detected_type = type_result["document_type"]
            logger.info(
                "[%s] Detected type: '%s' (confidence=%.2f).",
                document_id, detected_type, type_result["confidence"],
            )
            document.document_type = _map_type_string(detected_type)
            await db.commit()

            # ── 5. Ollama: extract structured fields ──────────────────────────
            logger.info("[%s] Step 3/4 — Extracting fields for '%s'.", document_id, detected_type)
            try:
                raw_extracted = await ollama_client.extract_fields(ocr_result.text, detected_type)
            except Exception as exc:
                raise PipelineError(f"Ollama field extraction failed: {exc}") from exc

            # ── 6. Pydantic validation + confidence scoring ───────────────────
            logger.info("[%s] Step 4/4 — Validating extraction.", document_id)
            validation = validate_and_score(raw_extracted, detected_type)
            logger.info("[%s] Validation result: %s", document_id, validation)

            processing_ms = int((time.monotonic() - start_time) * 1000)

            # ── 7. Persist ExtractionResult (upsert-safe) ─────────────────────
            # Check if one already exists (from a previous retry attempt)
            existing_er = await db.execute(
                select(ExtractionResult).where(
                    ExtractionResult.document_id == document_id
                )
            )
            er = existing_er.scalar_one_or_none()

            if er:
                # Update existing (retry scenario)
                er.raw_text = ocr_result.text
                er.page_count = ocr_result.page_count
                er.detected_document_type = detected_type
                er.extracted_data = validation.validated_data
                er.confidence_score = validation.confidence_score
                er.field_confidence = validation.field_scores
                er.validation_errors = validation.validation_errors
                er.requires_review = validation.requires_review
                er.ollama_model_used = ollama_client.model
                er.processing_time_ms = processing_ms
                er.extraction_attempts = (er.extraction_attempts or 1) + 1
            else:
                er = ExtractionResult(
                    document_id=document_id,
                    raw_text=ocr_result.text,
                    page_count=ocr_result.page_count,
                    detected_document_type=detected_type,
                    extracted_data=validation.validated_data,
                    confidence_score=validation.confidence_score,
                    field_confidence=validation.field_scores,
                    validation_errors=validation.validation_errors,
                    requires_review=validation.requires_review,
                    ollama_model_used=ollama_client.model,
                    processing_time_ms=processing_ms,
                    extraction_attempts=1,
                )
                db.add(er)

            # ── 8. Update document status ──────────────────────────────────────
            document.status = (
                DocumentStatus.REVIEW if validation.requires_review
                else DocumentStatus.COMPLETED
            )
            await db.commit()

            await add_audit_log(
                db, document_id, AuditAction.EXTRACTION_COMPLETED,
                new_value={
                    "document_type": detected_type,
                    "confidence": validation.confidence_score,
                    "requires_review": validation.requires_review,
                    "processing_ms": processing_ms,
                    "validation_errors": validation.validation_errors,
                },
            )

            # ── Fire webhook on successful extraction ─────────────────────────
            await fire_webhook(
                document_id=str(document_id),
                document_type=detected_type,
                status=document.status.value,
                extracted_data=validation.validated_data,
                confidence_score=validation.confidence_score,
            )

            logger.info(
                "[%s] ✅ Pipeline complete in %dms. Status: %s.",
                document_id, processing_ms, document.status.value,
            )

        except PermanentPipelineError as exc:
            # Mark FAILED — do not retry
            logger.error("[%s] ❌ Permanent failure: %s", document_id, exc)
            document.status = DocumentStatus.FAILED
            document.error_message = str(exc)
            await db.commit()
            await add_audit_log(
                db, document_id, AuditAction.EXTRACTION_FAILED, notes=str(exc)
            )
            # Fire webhook on failure
            await fire_webhook(
                document_id=str(document_id),
                document_type="unknown",
                status="failed",
                error_message=str(exc),
            )
            raise  # re-raise so Celery records it as FAILURE (no retry)

        except PipelineError as exc:
            # Transient — Celery will retry
            logger.warning("[%s] ⚠️ Transient error (will retry): %s", document_id, exc)
            document.status = DocumentStatus.PENDING  # reset to pending so UI shows it
            await db.commit()
            await add_audit_log(
                db, document_id, AuditAction.EXTRACTION_FAILED,
                notes=f"Transient error (retrying): {exc}",
            )
            raise  # re-raise so Celery triggers retry

        except Exception as exc:
            # Unexpected — treat as permanent failure
            logger.error("[%s] ❌ Unexpected error: %s", document_id, exc, exc_info=True)
            document.status = DocumentStatus.FAILED
            document.error_message = f"Unexpected error: {exc}"
            await db.commit()
            await add_audit_log(
                db, document_id, AuditAction.EXTRACTION_FAILED, notes=str(exc)
            )
            raise
