"""
app/worker.py

Celery application instance for DocuFlow AI.

Start the worker with:
    celery -A app.worker worker --loglevel=info

Start Flower monitoring dashboard:
    celery -A app.worker flower --port=5555
"""

from celery import Celery
from celery.utils.log import get_task_logger

from app.config import settings

# ── Celery app ────────────────────────────────────────────────────────────────

celery_app = Celery(
    "docuflow",
    broker=settings.celery_broker_url,
    backend=settings.celery_result_backend,
    include=["app.tasks.document_tasks"],
)

# ── Configuration ─────────────────────────────────────────────────────────────

celery_app.conf.update(
    # Serialisation
    task_serializer="json",
    accept_content=["json"],
    result_serializer="json",

    # Timezone
    timezone="UTC",
    enable_utc=True,

    # Reliability
    task_acks_late=True,            # only ack after task finishes (safe on crash)
    task_reject_on_worker_lost=True, # re-queue if worker dies mid-task

    # Tracking
    task_track_started=True,         # expose STARTED state in result backend
    result_extended=True,            # store task args, kwargs, name in backend

    # Performance
    worker_prefetch_multiplier=1,    # 1 task at a time per worker process
    task_compression="gzip",         # compress payloads in Redis

    # Result expiry (keeps Redis lean)
    result_expires=86400,            # 24 hours

    # Retry defaults (overridden per-task)
    task_max_retries=settings.celery_max_retries,
)

logger = get_task_logger(__name__)
