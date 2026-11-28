"""
app/main.py

DocuFlow AI — FastAPI application entry point.
Run with: uvicorn app.main:app --reload
"""

from contextlib import asynccontextmanager

from fastapi import Depends, FastAPI
from fastapi.middleware.cors import CORSMiddleware
from sqlalchemy import text
from sqlalchemy.ext.asyncio import AsyncSession

from app.config import settings
from app.core.exceptions import register_exception_handlers
from app.core.logging import (
    AccessLogMiddleware,
    RequestIDMiddleware,
    setup_logging,
)
from app.core.rate_limit import setup_rate_limiting
from app.database import create_tables, dispose_engine, get_db
from app.routers import auth, documents
from app.services.ollama import check_ollama_health


# ── Lifespan ──────────────────────────────────────────────────────────────────

@asynccontextmanager
async def lifespan(app: FastAPI):
    """Startup and shutdown logic."""
    # ── Structured logging ────────────────────────────────────────────────────
    setup_logging()

    print(f"🚀 Starting {settings.app_name} v{settings.app_version}")
    if settings.debug:
        # In production, always use: alembic upgrade head
        await create_tables()
        print("📦 Database tables verified (debug mode).")
    yield
    await dispose_engine()
    print("🛑 Database connections closed.")


# ── Application ───────────────────────────────────────────────────────────────

app = FastAPI(
    title=settings.app_name,
    description=settings.app_description,
    version=settings.app_version,
    docs_url="/docs",
    redoc_url="/redoc",
    openapi_url="/openapi.json",
    lifespan=lifespan,
)

# ── Exception handlers ────────────────────────────────────────────────────────
register_exception_handlers(app)

# ── Rate Limiting ─────────────────────────────────────────────────────────────
setup_rate_limiting(app)

# ── Middleware (order matters: first added = outermost) ───────────────────────
app.add_middleware(AccessLogMiddleware)
app.add_middleware(RequestIDMiddleware)
app.add_middleware(
    CORSMiddleware,
    allow_origins=settings.cors_origins,
    allow_credentials=True,
    allow_methods=["*"],
    allow_headers=["*"],
)

# ── Routers ───────────────────────────────────────────────────────────────────
app.include_router(auth.router,      prefix="/auth",      tags=["Auth"])
app.include_router(documents.router, prefix="/documents", tags=["Documents"])

# ── Core routes ───────────────────────────────────────────────────────────────

@app.get("/", tags=["System"])
async def root():
    return {
        "app": settings.app_name,
        "version": settings.app_version,
        "status": "running",
        "docs": "/docs",
    }


@app.get("/health", tags=["System"])
async def health():
    """Basic liveness check — always returns 200 if the app process is up."""
    return {"status": "healthy", "version": settings.app_version}


@app.get("/health/ollama", tags=["System"])
async def health_ollama():
    """Check Ollama connectivity and model availability."""
    return await check_ollama_health()


@app.get("/health/db", tags=["System"])
async def health_db(db: AsyncSession = Depends(get_db)):
    """Check database connectivity."""
    await db.execute(text("SELECT 1"))
    return {"status": "healthy", "database": "connected"}
