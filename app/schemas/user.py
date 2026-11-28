"""
app/schemas/user.py

Pydantic v2 schemas for authentication and user management endpoints.
"""

import uuid
from datetime import datetime

from pydantic import BaseModel, EmailStr, Field, ConfigDict

from app.models.user import UserRoleEnum


# ── Registration ──────────────────────────────────────────────────────────────

class UserCreate(BaseModel):
    """Payload for POST /auth/register."""

    email: EmailStr
    full_name: str = Field(..., min_length=2, max_length=255)
    password: str = Field(..., min_length=8, max_length=128)
    role: UserRoleEnum = UserRoleEnum.UPLOADER


# ── Login ─────────────────────────────────────────────────────────────────────

class UserLogin(BaseModel):
    """Payload for POST /auth/login."""

    email: EmailStr
    password: str


# ── Responses ─────────────────────────────────────────────────────────────────

class UserResponse(BaseModel):
    """Public user information — never expose hashed_password."""

    model_config = ConfigDict(from_attributes=True)

    id: uuid.UUID
    email: EmailStr
    full_name: str
    role: UserRoleEnum
    is_active: bool
    created_at: datetime


# ── JWT tokens ────────────────────────────────────────────────────────────────

class Token(BaseModel):
    """Returned by /auth/login on success."""

    access_token: str
    refresh_token: str | None = None
    token_type: str = "bearer"
    expires_in: int  # seconds


class TokenData(BaseModel):
    """Claims decoded from a JWT access token."""

    user_id: uuid.UUID | None = None
    email: str | None = None
    role: UserRoleEnum | None = None
