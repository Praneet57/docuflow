"""
app/core/rate_limit.py

Rate limiting using slowapi.
Protects resource-intensive endpoints (upload, auth) from abuse.

Limits are applied per client IP address.
"""

from slowapi import Limiter
from slowapi.util import get_remote_address
from slowapi.errors import RateLimitExceeded
from slowapi.middleware import SlowAPIMiddleware

from fastapi import FastAPI, Request
from fastapi.responses import JSONResponse


# ── Limiter instance ──────────────────────────────────────────────────────────
# Key function: rate-limit by client IP address
limiter = Limiter(key_func=get_remote_address)


# ── Custom error handler ─────────────────────────────────────────────────────

async def rate_limit_exceeded_handler(
    request: Request, exc: RateLimitExceeded
) -> JSONResponse:
    return JSONResponse(
        status_code=429,
        content={
            "error": "RateLimitExceeded",
            "message": f"Too many requests. Limit: {exc.detail}",
            "path": str(request.url.path),
        },
    )


# ── Setup function ────────────────────────────────────────────────────────────

def setup_rate_limiting(app: FastAPI) -> None:
    """
    Register the rate limiter on the FastAPI app.
    Call this once in main.py after creating the app.
    """
    app.state.limiter = limiter
    app.add_exception_handler(RateLimitExceeded, rate_limit_exceeded_handler)
    app.add_middleware(SlowAPIMiddleware)
