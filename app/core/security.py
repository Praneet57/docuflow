"""
app/core/security.py

JWT token management, password hashing, and FastAPI authentication dependencies.

Dependencies:
  - PyJWT for token encoding/decoding
  - pwdlib[argon2] for password hashing (Argon2id — industry standard)

Usage in routers:
  from app.core.security import get_current_user, require_role
  from app.models.user import User, UserRoleEnum

  @router.get("/protected")
  async def protected(user: User = Depends(get_current_user)):
      ...

  @router.get("/admin-only")
  async def admin_only(user: User = Depends(require_role(UserRoleEnum.ADMIN))):
      ...
"""

import uuid
import logging
from datetime import datetime, timedelta, timezone
from typing import Annotated

import jwt
from fastapi import Depends, HTTPException, status
from fastapi.security import OAuth2PasswordBearer
from pwdlib import PasswordHash
from pwdlib.hashers.argon2 import Argon2Hasher
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.config import settings
from app.database import get_db
from app.models.user import User, UserRoleEnum
from app.schemas.user import TokenData

logger = logging.getLogger(__name__)

# ── Password hashing (Argon2id) ──────────────────────────────────────────────

password_hash = PasswordHash((Argon2Hasher(),))


def hash_password(plain: str) -> str:
    """Hash a plaintext password using Argon2id."""
    return password_hash.hash(plain)


def verify_password(plain: str, hashed: str) -> bool:
    """Verify a plaintext password against an Argon2id hash."""
    return password_hash.verify(plain, hashed)


# ── JWT token creation ────────────────────────────────────────────────────────

def create_access_token(
    user_id: uuid.UUID,
    email: str,
    role: UserRoleEnum,
    expires_delta: timedelta | None = None,
) -> str:
    """
    Create a signed JWT access token.

    Claims:
      sub  — user UUID (string)
      email — user email
      role — user role (string)
      exp  — expiration timestamp
      iat  — issued-at timestamp
      type — "access"
    """
    now = datetime.now(timezone.utc)
    if expires_delta is None:
        expires_delta = timedelta(minutes=settings.access_token_expire_minutes)

    payload = {
        "sub": str(user_id),
        "email": email,
        "role": role.value,
        "exp": now + expires_delta,
        "iat": now,
        "type": "access",
    }
    return jwt.encode(payload, settings.secret_key, algorithm=settings.algorithm)


def create_refresh_token(
    user_id: uuid.UUID,
    email: str,
    role: UserRoleEnum,
) -> str:
    """
    Create a longer-lived refresh token.
    Used to obtain a new access token without re-entering credentials.
    """
    now = datetime.now(timezone.utc)
    payload = {
        "sub": str(user_id),
        "email": email,
        "role": role.value,
        "exp": now + timedelta(days=settings.refresh_token_expire_days),
        "iat": now,
        "type": "refresh",
    }
    return jwt.encode(payload, settings.secret_key, algorithm=settings.algorithm)


def decode_token(token: str) -> TokenData:
    """
    Decode and validate a JWT token.
    Raises HTTPException 401 if the token is invalid, expired, or malformed.
    """
    try:
        payload = jwt.decode(
            token,
            settings.secret_key,
            algorithms=[settings.algorithm],
        )
        user_id = payload.get("sub")
        email = payload.get("email")
        role_str = payload.get("role")

        if user_id is None or email is None:
            raise HTTPException(
                status_code=status.HTTP_401_UNAUTHORIZED,
                detail="Invalid token: missing claims.",
                headers={"WWW-Authenticate": "Bearer"},
            )

        return TokenData(
            user_id=uuid.UUID(user_id),
            email=email,
            role=UserRoleEnum(role_str) if role_str else None,
        )

    except jwt.ExpiredSignatureError:
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="Token has expired.",
            headers={"WWW-Authenticate": "Bearer"},
        )
    except jwt.InvalidTokenError as exc:
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail=f"Invalid token: {exc}",
            headers={"WWW-Authenticate": "Bearer"},
        )


# ── OAuth2 scheme ─────────────────────────────────────────────────────────────

oauth2_scheme = OAuth2PasswordBearer(tokenUrl="/auth/login")


# ── Dependency: get_current_user ──────────────────────────────────────────────

async def get_current_user(
    token: Annotated[str, Depends(oauth2_scheme)],
    db: AsyncSession = Depends(get_db),
) -> User:
    """
    FastAPI dependency that extracts and validates the JWT from the
    Authorization header, then loads the full User record from the database.

    Raises:
      401 — if the token is missing, invalid, or expired
      401 — if the user does not exist or is deactivated
    """
    token_data = decode_token(token)

    result = await db.execute(
        select(User).where(User.id == token_data.user_id)
    )
    user = result.scalar_one_or_none()

    if user is None:
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="User not found.",
            headers={"WWW-Authenticate": "Bearer"},
        )

    if not user.is_active:
        raise HTTPException(
            status_code=status.HTTP_403_FORBIDDEN,
            detail="Account is deactivated. Contact an administrator.",
        )

    return user


# ── Dependency: require_role ──────────────────────────────────────────────────

def require_role(*allowed_roles: UserRoleEnum):
    """
    Returns a FastAPI dependency that enforces role-based access.

    Usage:
        @router.get("/admin", dependencies=[Depends(require_role(UserRoleEnum.ADMIN))])
        async def admin_panel(): ...

    Or:
        @router.patch("/review")
        async def review(user: User = Depends(require_role(UserRoleEnum.REVIEWER, UserRoleEnum.ADMIN))):
            ...
    """
    async def _role_checker(
        current_user: User = Depends(get_current_user),
    ) -> User:
        if current_user.role not in allowed_roles:
            raise HTTPException(
                status_code=status.HTTP_403_FORBIDDEN,
                detail=(
                    f"Insufficient permissions. "
                    f"Required role(s): {', '.join(r.value for r in allowed_roles)}. "
                    f"Your role: {current_user.role.value}."
                ),
            )
        return current_user

    return _role_checker


# ── Optional auth (for endpoints accessible with or without login) ────────────

async def get_current_user_optional(
    token: Annotated[str | None, Depends(OAuth2PasswordBearer(tokenUrl="/auth/login", auto_error=False))] = None,
    db: AsyncSession = Depends(get_db),
) -> User | None:
    """
    Like get_current_user, but returns None if no token is provided
    instead of raising 401. Useful for endpoints where auth is optional.
    """
    if token is None:
        return None
    try:
        return await get_current_user(token, db)
    except HTTPException:
        return None
