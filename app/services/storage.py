"""
app/services/storage.py

File storage service: validates, hashes, and persists uploaded files.
Abstracts the storage backend so it can be swapped to S3/MinIO later.
"""

import hashlib
import os
import uuid
from pathlib import Path

import aiofiles
from fastapi import UploadFile

from app.config import settings
from app.core.exceptions import FileTooLargeError, UnsupportedFileTypeError

# MIME type → human-readable label mapping
MIME_TO_LABEL: dict[str, str] = {
    "application/pdf": "pdf",
    "application/vnd.openxmlformats-officedocument.wordprocessingml.document": "docx",
    "image/jpeg": "jpg",
    "image/png": "png",
}


def _ensure_upload_dir() -> Path:
    """Create the uploads directory if it does not exist."""
    path = Path(settings.upload_dir)
    path.mkdir(parents=True, exist_ok=True)
    return path


def _safe_filename(original: str, doc_uuid: uuid.UUID, extension: str) -> str:
    """
    Build a safe, unique filename for storage.
    Never use the user-supplied filename directly on disk (path traversal risk).
    Format: <uuid>.<ext>
    """
    return f"{doc_uuid}.{extension}"


async def validate_and_save(
    upload: UploadFile,
) -> tuple[str, str, str, int, str]:
    """
    Validate the uploaded file and persist it to disk.

    Validates:
      - File size (must not exceed MAX_UPLOAD_SIZE_MB)
      - MIME type (must be in ALLOWED_MIME_TYPES)

    Returns:
      Tuple of (original_filename, stored_filename, file_path, file_size_bytes, content_hash)

    Raises:
      FileTooLargeError, UnsupportedFileTypeError
    """
    upload_dir = _ensure_upload_dir()
    doc_uuid = uuid.uuid4()

    # ── Read file content ──────────────────────────────────────────────────────
    content = await upload.read()
    file_size = len(content)

    # ── Validate size ──────────────────────────────────────────────────────────
    if file_size > settings.max_upload_size_bytes:
        raise FileTooLargeError(settings.max_upload_size_mb)

    # ── Validate MIME type ────────────────────────────────────────────────────
    # Use the content-type reported by the client (FastAPI populates this from
    # the multipart header). For production, also sniff bytes with python-magic.
    mime_type = upload.content_type or ""
    if mime_type not in settings.allowed_mime_types:
        raise UnsupportedFileTypeError(mime_type)

    # ── Build safe filename ────────────────────────────────────────────────────
    extension = MIME_TO_LABEL.get(mime_type, "bin")
    stored_filename = _safe_filename(upload.filename or "document", doc_uuid, extension)
    file_path = upload_dir / stored_filename

    # ── Compute content hash (SHA-256) for duplicate detection ─────────────────
    content_hash = hashlib.sha256(content).hexdigest()

    # ── Write to disk ──────────────────────────────────────────────────────────
    async with aiofiles.open(file_path, "wb") as f:
        await f.write(content)

    return (
        upload.filename or "document",
        stored_filename,
        str(file_path),
        file_size,
        content_hash,
    )


def delete_file(file_path: str) -> None:
    """Remove a file from disk. Silently ignores missing files."""
    try:
        os.remove(file_path)
    except FileNotFoundError:
        pass


def get_file_bytes(file_path: str) -> bytes:
    """Read a stored file and return its raw bytes."""
    with open(file_path, "rb") as f:
        return f.read()
