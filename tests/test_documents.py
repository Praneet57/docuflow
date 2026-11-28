"""
tests/test_documents.py

Tests for document endpoints: upload, list, detail, delete.
"""

import io
import pytest
from unittest.mock import patch, AsyncMock
from httpx import AsyncClient

from app.models.user import User


# ── Upload ────────────────────────────────────────────────────────────────────

@pytest.mark.asyncio
async def test_upload_requires_auth(client: AsyncClient):
    """POST /documents/upload without token should return 401."""
    response = await client.post("/documents/upload")
    assert response.status_code == 401


@pytest.mark.asyncio
@patch("app.routers.documents.process_document")
@patch("app.routers.documents.storage")
async def test_upload_success(
    mock_storage, mock_task, client: AsyncClient, auth_headers: dict
):
    """POST /documents/upload with valid file should return 202."""
    # Mock storage to return expected values
    mock_storage.validate_and_save = AsyncMock(
        return_value=(
            "test.pdf",
            "stored_test.pdf",
            "uploads/stored_test.pdf",
            1024,
            "abc123hash",
        )
    )

    # Mock Celery task
    mock_task_result = AsyncMock()
    mock_task_result.id = "fake-task-id"
    mock_task.apply_async = AsyncMock(return_value=mock_task_result)

    file_content = b"%PDF-1.4 fake pdf content"
    response = await client.post(
        "/documents/upload",
        files={"file": ("test.pdf", io.BytesIO(file_content), "application/pdf")},
        headers=auth_headers,
    )
    assert response.status_code == 202
    data = response.json()
    assert data["original_filename"] == "test.pdf"
    assert data["status"] == "pending"
    assert "document_id" in data


# ── List ──────────────────────────────────────────────────────────────────────

@pytest.mark.asyncio
async def test_list_documents_requires_auth(client: AsyncClient):
    """GET /documents without token should return 401."""
    response = await client.get("/documents")
    assert response.status_code == 401


@pytest.mark.asyncio
async def test_list_documents_empty(client: AsyncClient, auth_headers: dict):
    """GET /documents with no uploads should return empty list."""
    response = await client.get("/documents", headers=auth_headers)
    assert response.status_code == 200
    data = response.json()
    assert data["items"] == []
    assert data["total"] == 0


# ── Review queue ──────────────────────────────────────────────────────────────

@pytest.mark.asyncio
async def test_review_queue_requires_reviewer_role(
    client: AsyncClient, auth_headers: dict
):
    """GET /documents/review/queue with uploader role should return 403."""
    response = await client.get("/documents/review/queue", headers=auth_headers)
    assert response.status_code == 403


@pytest.mark.asyncio
async def test_review_queue_admin_access(
    client: AsyncClient, admin_auth_headers: dict
):
    """GET /documents/review/queue with admin role should return 200."""
    response = await client.get(
        "/documents/review/queue", headers=admin_auth_headers
    )
    assert response.status_code == 200
    assert isinstance(response.json(), list)
