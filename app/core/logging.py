"""
app/core/logging.py

Structured JSON logging configuration for production observability.

Features:
  - JSON-formatted log output (machine-parseable for ELK, Datadog, etc.)
  - Request ID tracing via middleware
  - Configurable log level via DEBUG setting
  - Separate formatters for console (dev) and JSON (prod)

Usage:
    from app.core.logging import setup_logging
    setup_logging()   # call once during app startup
"""

import logging
import logging.config
import sys
import uuid
from contextvars import ContextVar
from datetime import datetime, timezone
from typing import Any

from starlette.middleware.base import BaseHTTPMiddleware
from starlette.requests import Request
from starlette.responses import Response

from app.config import settings

# ── Context variable for request tracing ──────────────────────────────────────
request_id_ctx: ContextVar[str] = ContextVar("request_id", default="-")


# ── JSON formatter ────────────────────────────────────────────────────────────

class JSONFormatter(logging.Formatter):
    """
    Formats log records as single-line JSON objects.
    Compatible with ELK, CloudWatch, Datadog, Loki, etc.
    """

    def format(self, record: logging.LogRecord) -> str:
        import json

        log_entry: dict[str, Any] = {
            "timestamp": datetime.now(timezone.utc).isoformat(),
            "level": record.levelname,
            "logger": record.name,
            "message": record.getMessage(),
            "request_id": request_id_ctx.get("-"),
        }

        # Add source location in debug mode
        if settings.debug:
            log_entry["file"] = f"{record.filename}:{record.lineno}"
            log_entry["function"] = record.funcName

        # Add exception info if present
        if record.exc_info and record.exc_info[1]:
            log_entry["exception"] = {
                "type": type(record.exc_info[1]).__name__,
                "message": str(record.exc_info[1]),
            }

        return json.dumps(log_entry, default=str)


# ── Request ID middleware ─────────────────────────────────────────────────────

class RequestIDMiddleware(BaseHTTPMiddleware):
    """
    Assigns a unique X-Request-ID to every incoming request.
    If the client sends one, it is reused; otherwise a UUID is generated.
    The ID is stored in a ContextVar so all log messages within the
    request lifecycle automatically include it.
    """

    async def dispatch(self, request: Request, call_next) -> Response:
        # Accept client-provided ID or generate one
        rid = request.headers.get("X-Request-ID", str(uuid.uuid4())[:8])
        request_id_ctx.set(rid)

        response: Response = await call_next(request)
        response.headers["X-Request-ID"] = rid
        return response


# ── Access log middleware ─────────────────────────────────────────────────────

class AccessLogMiddleware(BaseHTTPMiddleware):
    """
    Logs every HTTP request with method, path, status code, and duration.
    """

    async def dispatch(self, request: Request, call_next) -> Response:
        import time

        start = time.monotonic()
        response: Response = await call_next(request)
        duration_ms = int((time.monotonic() - start) * 1000)

        logger = logging.getLogger("app.access")
        logger.info(
            "%s %s → %d (%dms)",
            request.method,
            request.url.path,
            response.status_code,
            duration_ms,
            extra={
                "method": request.method,
                "path": request.url.path,
                "status": response.status_code,
                "duration_ms": duration_ms,
                "client": request.client.host if request.client else "-",
            },
        )
        return response


# ── Setup function ────────────────────────────────────────────────────────────

def setup_logging() -> None:
    """
    Configure logging for the application.
    Call this once during startup (in main.py lifespan).
    """
    log_level = "DEBUG" if settings.debug else "INFO"

    # Use JSON formatter in production, simple format in debug
    if settings.debug:
        formatter = logging.Formatter(
            "%(asctime)s │ %(levelname)-8s │ %(name)s │ %(message)s",
            datefmt="%H:%M:%S",
        )
    else:
        formatter = JSONFormatter()

    # Root handler
    handler = logging.StreamHandler(sys.stdout)
    handler.setFormatter(formatter)

    # Configure root logger
    root_logger = logging.getLogger()
    root_logger.setLevel(log_level)
    # Remove default handlers
    root_logger.handlers.clear()
    root_logger.addHandler(handler)

    # Suppress noisy third-party loggers
    logging.getLogger("uvicorn.access").setLevel(logging.WARNING)
    logging.getLogger("sqlalchemy.engine").setLevel(
        logging.INFO if settings.debug else logging.WARNING
    )
    logging.getLogger("celery").setLevel(logging.INFO)
    logging.getLogger("httpx").setLevel(logging.WARNING)
