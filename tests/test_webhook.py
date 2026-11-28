"""
tests/test_webhook.py

Unit tests for the outbound webhook service.
"""

import pytest
from unittest.mock import patch, AsyncMock

from app.services.webhook import fire_webhook


@pytest.mark.asyncio
async def test_webhook_skipped_when_no_url():
    """fire_webhook should return True (skip) when no URL is configured."""
    with patch("app.services.webhook.settings") as mock_settings:
        mock_settings.webhook_url = ""
        result = await fire_webhook(
            document_id="test-id",
            document_type="invoice",
            status="completed",
        )
        assert result is True


@pytest.mark.asyncio
async def test_webhook_sends_on_success():
    """fire_webhook should POST to the configured URL."""
    with patch("app.services.webhook.settings") as mock_settings, \
         patch("app.services.webhook.httpx.AsyncClient") as mock_client_cls:
        mock_settings.webhook_url = "https://webhook.example.com/hook"
        mock_settings.app_version = "1.0.0"

        mock_response = AsyncMock()
        mock_response.status_code = 200
        mock_response.raise_for_status = AsyncMock()

        mock_client = AsyncMock()
        mock_client.post = AsyncMock(return_value=mock_response)
        mock_client.__aenter__ = AsyncMock(return_value=mock_client)
        mock_client.__aexit__ = AsyncMock(return_value=False)
        mock_client_cls.return_value = mock_client

        result = await fire_webhook(
            document_id="doc-123",
            document_type="invoice",
            status="completed",
            extracted_data={"invoice_number": "INV-001"},
            confidence_score=0.95,
        )
        assert result is True
        mock_client.post.assert_called_once()
