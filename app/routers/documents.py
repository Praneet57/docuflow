"""
app/routers/documents.py

Document upload, status, listing, and review endpoints.
Protected by JWT authentication with role-based access control.

Access rules:
  POST /upload         — any authenticated user
  GET  /               — any authenticated user (sees only own docs; admins see all)
  GET  /{id}           — owner, reviewer, or admin
  GET  /{id}/task      — owner, reviewer, or admin
  DELETE /{id}         — owner or admin only
  GET  /review/queue   — reviewer or admin only
  PATCH /{id}/review   — reviewer or admin only
"""

import logging
import uuid as uuid_lib

from celery.result import AsyncResult
from fastapi import APIRouter, Depends, File, Query, UploadFile
from sqlalchemy import func, select
from sqlalchemy.ext.asyncio import AsyncSession
from sqlalchemy.orm import selectinload

from app.core.exceptions import (
    DocumentNotFoundError,
    DuplicateDocumentError,
)
from app.core.security import get_current_user, require_role
from app.database import get_db
from app.models.document import (
    AuditAction,
    Document,
    DocumentStatus,
    DocumentType,
    ExtractionResult,
)
from app.models.user import User, UserRoleEnum
from app.schemas.document import (
    DocumentListItem,
    DocumentListResponse,
    DocumentStatusResponse,
    DocumentUploadResponse,
    ExtractionSummary,
    ReviewResponse,
    ReviewSubmission,
)
from app.config import settings
from app.core.rate_limit import limiter
from app.services import storage
from app.services.pipeline import add_audit_log
from app.tasks.document_tasks import process_document
from app.worker import celery_app

from datetime import datetime, timezone
from fastapi import HTTPException, Request, status

logger = logging.getLogger(__name__)

router = APIRouter()


# ── Upload ────────────────────────────────────────────────────────────────────

@router.post(
    "/upload",
    response_model=DocumentUploadResponse,
    status_code=202,
    summary="Upload a document for AI processing",
    description=(
        "Accepts PDF, DOCX, JPG, or PNG. "
        "The document is queued in Celery for async OCR + AI extraction. "
        "Poll GET /documents/{id} for the processing result."
    ),
)
@limiter.limit(settings.rate_limit_uploads)
async def upload_document(
    request: Request,
    file: UploadFile = File(..., description="Document file (PDF, DOCX, JPG, PNG)"),
    current_user: User = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
) -> DocumentUploadResponse:

    # ── Validate & save file ───────────────────────────────────────────────────
    original_filename, stored_filename, file_path, file_size, content_hash = (
        await storage.validate_and_save(file)
    )

    # ── Duplicate check ────────────────────────────────────────────────────────
    existing = await db.execute(
        select(Document).where(Document.content_hash == content_hash)
    )
    existing_doc = existing.scalar_one_or_none()
    if existing_doc:
        storage.delete_file(file_path)
        raise DuplicateDocumentError(str(existing_doc.id))

    # ── Create Document record ─────────────────────────────────────────────────
    document = Document(
        original_filename=original_filename,
        stored_filename=stored_filename,
        file_path=file_path,
        file_size_bytes=file_size,
        mime_type=file.content_type or "",
        content_hash=content_hash,
        status=DocumentStatus.PENDING,
        uploaded_by_id=current_user.id,
    )
    db.add(document)
    await db.flush()

    await add_audit_log(
        db, document.id, AuditAction.UPLOADED,
        new_value={
            "filename": original_filename,
            "size_bytes": file_size,
            "mime_type": file.content_type,
            "uploaded_by": str(current_user.id),
        },
    )
    await db.commit()

    # ── Dispatch Celery task ───────────────────────────────────────────────────
    task = process_document.apply_async(args=[str(document.id)])
    document.celery_task_id = task.id
    await db.commit()

    logger.info(
        "Document %s uploaded by user %s. Celery task %s queued.",
        document.id, current_user.email, task.id,
    )

    return DocumentUploadResponse(
        document_id=document.id,
        original_filename=original_filename,
        file_size_bytes=file_size,
        mime_type=file.content_type or "",
        status=document.status,
        created_at=document.created_at,
    )


# ── List ──────────────────────────────────────────────────────────────────────

@router.get(
    "",
    response_model=DocumentListResponse,
    summary="List documents (paginated)",
    description=(
        "Uploaders see only their own documents. "
        "Reviewers and admins see all documents."
    ),
)
async def list_documents(
    page: int = Query(1, ge=1),
    page_size: int = Query(20, ge=1, le=100),
    status_filter: DocumentStatus | None = Query(None, alias="status", description="Filter by processing status"),
    document_type: DocumentType | None = Query(None, description="Filter by document type"),
    current_user: User = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
) -> DocumentListResponse:
    offset = (page - 1) * page_size

    base_query = select(Document)
    count_query = select(func.count()).select_from(Document)

    # Uploaders can only see their own documents
    if current_user.role == UserRoleEnum.UPLOADER:
        base_query = base_query.where(Document.uploaded_by_id == current_user.id)
        count_query = count_query.where(Document.uploaded_by_id == current_user.id)

    if status_filter:
        base_query = base_query.where(Document.status == status_filter)
        count_query = count_query.where(Document.status == status_filter)
    if document_type:
        base_query = base_query.where(Document.document_type == document_type)
        count_query = count_query.where(Document.document_type == document_type)

    total_result = await db.execute(count_query)
    total = total_result.scalar() or 0

    result = await db.execute(
        base_query
        .order_by(Document.created_at.desc())
        .offset(offset)
        .limit(page_size)
    )
    documents = result.scalars().all()

    return DocumentListResponse(
        items=[
            DocumentListItem(
                id=doc.id,
                original_filename=doc.original_filename,
                document_type=doc.document_type,
                status=doc.status,
                created_at=doc.created_at,
            )
            for doc in documents
        ],
        total=total,
        page=page,
        page_size=page_size,
        pages=max(1, -(-total // page_size)),
    )


# ── Helper: load document with ownership check ───────────────────────────────

async def _load_document_with_access(
    document_id: uuid_lib.UUID,
    current_user: User,
    db: AsyncSession,
    *,
    require_owner: bool = False,
    load_extraction: bool = False,
) -> Document:
    """
    Load a document and verify the user has access to it.

    Rules:
      - Admin: access to all documents
      - Reviewer: access to all documents (needed for review queue)
      - Uploader: access to only their own documents
      - If require_owner=True: only the owner or admin can access
    """
    stmt = select(Document).where(Document.id == document_id)
    if load_extraction:
        stmt = stmt.options(selectinload(Document.extraction_result))

    result = await db.execute(stmt)
    document = result.scalar_one_or_none()

    if not document:
        raise DocumentNotFoundError(str(document_id))

    # Ownership check
    if current_user.role == UserRoleEnum.UPLOADER:
        if document.uploaded_by_id != current_user.id:
            raise HTTPException(
                status_code=status.HTTP_403_FORBIDDEN,
                detail="You do not have access to this document.",
            )
    elif require_owner and current_user.role != UserRoleEnum.ADMIN:
        if document.uploaded_by_id != current_user.id:
            raise HTTPException(
                status_code=status.HTTP_403_FORBIDDEN,
                detail="Only the document owner or admin can perform this action.",
            )

    return document


# ── Detail ────────────────────────────────────────────────────────────────────

@router.get(
    "/{document_id}",
    response_model=DocumentStatusResponse,
    summary="Get document details and extraction result",
)
async def get_document(
    document_id: uuid_lib.UUID,
    current_user: User = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
) -> DocumentStatusResponse:
    document = await _load_document_with_access(
        document_id, current_user, db, load_extraction=True
    )

    extraction = None
    if document.extraction_result:
        er = document.extraction_result
        extraction = ExtractionSummary(
            detected_document_type=er.detected_document_type,
            confidence_score=er.confidence_score,
            requires_review=er.requires_review,
            validation_errors=er.validation_errors,
            extracted_data=er.extracted_data,
            corrected_data=er.corrected_data,
            processing_time_ms=er.processing_time_ms,
            ollama_model_used=er.ollama_model_used,
        )

    return DocumentStatusResponse(
        id=document.id,
        original_filename=document.original_filename,
        file_size_bytes=document.file_size_bytes,
        mime_type=document.mime_type,
        document_type=document.document_type,
        status=document.status,
        error_message=document.error_message,
        created_at=document.created_at,
        updated_at=document.updated_at,
        extraction=extraction,
    )


# ── Celery task status ────────────────────────────────────────────────────────

@router.get(
    "/{document_id}/task",
    summary="Get real-time Celery task state",
    description=(
        "Returns the live Celery task state from Redis. "
        "States: PENDING → STARTED → SUCCESS | FAILURE | RETRY."
    ),
)
async def get_task_status(
    document_id: uuid_lib.UUID,
    current_user: User = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
) -> dict:
    document = await _load_document_with_access(document_id, current_user, db)

    task_info: dict = {
        "document_id": str(document_id),
        "document_status": document.status.value,
        "celery_task_id": document.celery_task_id,
        "task_state": None,
        "task_result": None,
        "task_error": None,
    }

    if document.celery_task_id:
        async_result = AsyncResult(document.celery_task_id, app=celery_app)
        task_info["task_state"] = async_result.state

        if async_result.successful():
            task_info["task_result"] = async_result.result
        elif async_result.failed():
            task_info["task_error"] = str(async_result.result)

    return task_info


# ── Delete ────────────────────────────────────────────────────────────────────

@router.delete(
    "/{document_id}",
    status_code=204,
    summary="Delete a document and all its data",
    description="Only the document owner or admin can delete.",
)
async def delete_document(
    document_id: uuid_lib.UUID,
    current_user: User = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
) -> None:
    document = await _load_document_with_access(
        document_id, current_user, db, require_owner=True
    )

    # Revoke in-flight Celery task
    if document.celery_task_id:
        celery_app.control.revoke(document.celery_task_id, terminate=True)

    storage.delete_file(document.file_path)
    await db.delete(document)
    await db.commit()
    logger.info(
        "Document %s deleted by user %s.", document_id, current_user.email
    )


# ── Review queue ──────────────────────────────────────────────────────────────

@router.get(
    "/review/queue",
    response_model=list[DocumentListItem],
    summary="List documents awaiting human review",
    description="Only reviewers and admins can access the review queue.",
)
async def review_queue(
    current_user: User = Depends(
        require_role(UserRoleEnum.REVIEWER, UserRoleEnum.ADMIN)
    ),
    db: AsyncSession = Depends(get_db),
) -> list[DocumentListItem]:
    result = await db.execute(
        select(Document)
        .where(Document.status == DocumentStatus.REVIEW)
        .order_by(Document.created_at.asc())
    )
    documents = result.scalars().all()
    return [
        DocumentListItem(
            id=doc.id,
            original_filename=doc.original_filename,
            document_type=doc.document_type,
            status=doc.status,
            created_at=doc.created_at,
        )
        for doc in documents
    ]


@router.patch(
    "/{document_id}/review",
    response_model=ReviewResponse,
    summary="Submit corrected extraction data",
    description="Only reviewers and admins can submit reviews.",
)
async def submit_review(
    document_id: uuid_lib.UUID,
    submission: ReviewSubmission,
    current_user: User = Depends(
        require_role(UserRoleEnum.REVIEWER, UserRoleEnum.ADMIN)
    ),
    db: AsyncSession = Depends(get_db),
) -> ReviewResponse:
    document = await _load_document_with_access(
        document_id, current_user, db, load_extraction=True
    )

    er = document.extraction_result
    reviewed_at = datetime.now(timezone.utc)

    if er:
        old_data = er.corrected_data or er.extracted_data
        er.corrected_data = submission.corrected_data
        er.reviewer_notes = submission.notes
        er.reviewed_at = reviewed_at
        er.reviewed_by_id = current_user.id  # ← track who reviewed

        await add_audit_log(
            db, document_id, AuditAction.CORRECTION_SUBMITTED,
            old_value=old_data,
            new_value=submission.corrected_data,
            notes=f"Reviewed by {current_user.email}: {submission.notes or ''}",
        )

    document.status = DocumentStatus.APPROVED
    await db.commit()

    logger.info(
        "Document %s reviewed and approved by %s.", document_id, current_user.email
    )

    return ReviewResponse(
        document_id=document_id,
        status=document.status,
        reviewed_at=reviewed_at,
        notes=submission.notes,
        message="Review submitted. Document marked as approved.",
    )
