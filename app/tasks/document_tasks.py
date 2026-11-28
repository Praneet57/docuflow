"""
app/tasks/document_tasks.py

Celery task definitions for document processing.

Key design decisions:
  - Tasks are SYNC wrappers around async pipeline code (asyncio.run).
    Celery's default prefork pool does not support async tasks natively.
    Each task creates a fresh event loop — safe with prefork workers.

  - acks_late=True: message is NOT removed from Redis until the task
    succeeds or permanently fails. If the worker crashes mid-task,
    the message is re-queued automatically.

  - Exponential backoff: retry waits double the previous delay.
    Attempt 1: immediate
    Attempt 2: 60s   (2^0 * base)
    Attempt 3: 120s  (2^1 * base)
    Attempt 4: 240s  (2^2 * base)  ← final attempt

  - Idempotent: pipeline.run() checks document status first and skips
    already-completed documents, so duplicate task execution is safe.
"""

import asyncio
import logging
import uuid

from celery import Task
from celery.utils.log import get_task_logger

from app.worker import celery_app
from app.database import dispose_engine
from app.services.pipeline import PermanentPipelineError, PipelineError, run as pipeline_run
from app.config import settings

logger = get_task_logger(__name__)

_RETRY_BASE_DELAY = settings.celery_retry_backoff  # seconds (default: 60)


# ── Task ──────────────────────────────────────────────────────────────────────

@celery_app.task(
    name="docuflow.tasks.process_document",
    bind=True,                              # gives access to self (task instance)
    max_retries=settings.celery_max_retries,
    acks_late=True,                         # safe re-queue on worker crash
    reject_on_worker_lost=True,
    track_started=True,
    # Default soft/hard time limits (seconds)
    soft_time_limit=300,   # 5 min — raises SoftTimeLimitExceeded
    time_limit=360,        # 6 min — hard kill
)
def process_document(self: Task, document_id: str) -> dict:
    """
    Process a single document through the full AI extraction pipeline.

    Args:
        document_id: UUID string of the document to process.

    Returns:
        dict with processing result summary on success.

    Retries:
        On PipelineError (transient): up to max_retries times with exponential backoff.
        On PermanentPipelineError:   no retry, task marked FAILURE immediately.
    """
    doc_uuid = uuid.UUID(document_id)

    logger.info(
        "🔄 Starting task (attempt %d/%d) for document %s",
        self.request.retries + 1,
        self.max_retries + 1,
        document_id,
    )

    # ── Create a fresh event loop for this task ────────────────────────────────
    async def _run_and_cleanup() -> None:
        try:
            await pipeline_run(doc_uuid)
        finally:
            await dispose_engine()

    loop = asyncio.new_event_loop()
    asyncio.set_event_loop(loop)

    try:
        loop.run_until_complete(_run_and_cleanup())
        logger.info("✅ Task completed successfully for document %s", document_id)
        return {"document_id": document_id, "status": "completed"}

    except PermanentPipelineError as exc:
        # Do NOT retry permanent errors
        logger.error("❌ Permanent failure for document %s: %s", document_id, exc)
        raise  # task marked FAILURE, no retry

    except PipelineError as exc:
        # Exponential backoff: 60s, 120s, 240s …
        backoff = _RETRY_BASE_DELAY * (2 ** self.request.retries)
        logger.warning(
            "⚠️ Transient error for document %s (retry in %ds): %s",
            document_id, backoff, exc,
        )
        raise self.retry(exc=exc, countdown=backoff)

    except Exception as exc:
        # Unexpected errors — retry once, then fail permanently
        backoff = _RETRY_BASE_DELAY * (2 ** self.request.retries)
        logger.error(
            "💥 Unexpected error for document %s (retry in %ds): %s",
            document_id, backoff, exc, exc_info=True,
        )
        raise self.retry(exc=exc, countdown=backoff)

    finally:
        loop.close()


# ── Utility tasks ─────────────────────────────────────────────────────────────

@celery_app.task(name="docuflow.tasks.health_check")
def health_check() -> dict:
    """
    Simple no-op task used to verify the Celery worker is alive.
    Call from: celery_app.send_task("docuflow.tasks.health_check")
    """
    return {"status": "ok", "worker": "alive"}
