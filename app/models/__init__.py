"""
app/models/__init__.py

Exports all ORM models so Alembic can discover them automatically.
Import order matters: Base must be imported before models that use it.
"""

from app.database import Base  # noqa: F401 — needed for Alembic autogenerate
from app.models.user import User  # noqa: F401
from app.models.document import Document, ExtractionResult, AuditLog  # noqa: F401

__all__ = [
    "Base",
    "User",
    "Document",
    "ExtractionResult",
    "AuditLog",
]
