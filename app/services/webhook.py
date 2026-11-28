"""
app/services/webhook.py

Outbound webhook service.
Sends extraction results to a configured external URL after processing completes.

Usage in pipeline.py:
    from app.services.webhook import fire_webhook
    await fire_webhook(document_id, extracted_data, document_type, status)

Configuration:
    Set WEBHOOK_URL in .env to enable. If empty/unset, webhooks are silently skipped.
"""

import logging
from typing import Any

import httpx

from app.config import settings

logger = logging.getLogger(__name__)


async def fire_webhook(
    document_id: str,
    document_type: str,
    status: str,
    extracted_data: dict[str, Any] | None = None,
    confidence_score: float | None = None,
    error_message: str | None = None,
) -> bool:
    """
    POST the extraction result to the configured webhook URL.

    Payload format:
    {
        "event": "document.processed",
        "document_id": "uuid",
        "document_type": "invoice",
        "status": "completed",
        "confidence_score": 0.95,
        "extracted_data": { ... },
        "error_message": null
    }

    Returns:
        True if webhook was sent successfully (or skipped because no URL configured).
        False if the webhook call failed.
    """
    webhook_url = getattr(settings, "webhook_url", "")
    if not webhook_url:
        return True  # silently skip — no webhook configured

    payload = {
        "event": "document.processed",
        "document_id": document_id,
        "document_type": document_type,
        "status": status,
        "confidence_score": confidence_score,
        "extracted_data": extracted_data,
        "error_message": error_message,
    }

    try:
        async with httpx.AsyncClient(timeout=10) as client:
            response = await client.post(
                webhook_url,
                json=payload,
                headers={
                    "Content-Type": "application/json",
                    "User-Agent": f"DocuFlow-AI/{settings.app_version}",
                    "X-DocuFlow-Event": "document.processed",
                },
            )
            response.raise_for_status()

        logger.info(
            "Webhook sent for document %s → %s (status %d)",
            document_id, webhook_url, response.status_code,
        )
        return True

    except httpx.TimeoutException:
        logger.warning("Webhook timeout for document %s → %s", document_id, webhook_url)
        return False
    except httpx.HTTPStatusError as exc:
        logger.warning(
            "Webhook rejected for document %s → %s (HTTP %d)",
            document_id, webhook_url, exc.response.status_code,
        )
        return False
    except Exception as exc:
        logger.error("Webhook failed for document %s: %s", document_id, exc)
        return False
