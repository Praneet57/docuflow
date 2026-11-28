"""
tests/test_auth.py

Tests for authentication endpoints: register, login, refresh, me.
"""

import pytest
from httpx import AsyncClient

from app.models.user import User


# ── Register ──────────────────────────────────────────────────────────────────

@pytest.mark.asyncio
async def test_register_success(client: AsyncClient):
    """POST /auth/register with valid data should return 201."""
    response = await client.post(
        "/auth/register",
        json={
            "email": "newuser@example.com",
            "full_name": "New User",
            "password": "SecurePass123!",
        },
    )
    assert response.status_code == 201
    data = response.json()
    assert data["email"] == "newuser@example.com"
    assert data["full_name"] == "New User"
    assert data["role"] == "uploader"
    assert data["is_active"] is True
    assert "id" in data


@pytest.mark.asyncio
async def test_register_duplicate_email(client: AsyncClient, test_user: User):
    """POST /auth/register with existing email should return 409."""
    response = await client.post(
        "/auth/register",
        json={
            "email": test_user.email,
            "full_name": "Duplicate User",
            "password": "Password123!",
        },
    )
    assert response.status_code == 409


# ── Login ─────────────────────────────────────────────────────────────────────

@pytest.mark.asyncio
async def test_login_success(client: AsyncClient, test_user: User):
    """POST /auth/login with valid credentials should return tokens."""
    response = await client.post(
        "/auth/login",
        data={"username": test_user.email, "password": "TestPass123!"},
    )
    assert response.status_code == 200
    data = response.json()
    assert "access_token" in data
    assert "refresh_token" in data
    assert data["token_type"] == "bearer"
    assert data["expires_in"] > 0


@pytest.mark.asyncio
async def test_login_wrong_password(client: AsyncClient, test_user: User):
    """POST /auth/login with wrong password should return 401."""
    response = await client.post(
        "/auth/login",
        data={"username": test_user.email, "password": "WrongPassword!"},
    )
    assert response.status_code == 401


@pytest.mark.asyncio
async def test_login_nonexistent_user(client: AsyncClient):
    """POST /auth/login with unknown email should return 401."""
    response = await client.post(
        "/auth/login",
        data={"username": "ghost@example.com", "password": "Whatever123!"},
    )
    assert response.status_code == 401


# ── Token refresh ─────────────────────────────────────────────────────────────

@pytest.mark.asyncio
async def test_refresh_token(client: AsyncClient, test_user: User):
    """POST /auth/refresh should return new tokens."""
    # First login to get refresh token
    login_resp = await client.post(
        "/auth/login",
        data={"username": test_user.email, "password": "TestPass123!"},
    )
    refresh_token = login_resp.json()["refresh_token"]

    # Refresh
    response = await client.post(
        "/auth/refresh",
        params={"refresh_token": refresh_token},
    )
    assert response.status_code == 200
    data = response.json()
    assert "access_token" in data
    assert "refresh_token" in data


# ── Me ────────────────────────────────────────────────────────────────────────

@pytest.mark.asyncio
async def test_me_authenticated(client: AsyncClient, auth_headers: dict):
    """GET /auth/me with valid token should return user profile."""
    response = await client.get("/auth/me", headers=auth_headers)
    assert response.status_code == 200
    data = response.json()
    assert data["email"] == "test@example.com"
    assert data["role"] == "uploader"


@pytest.mark.asyncio
async def test_me_unauthenticated(client: AsyncClient):
    """GET /auth/me without token should return 401."""
    response = await client.get("/auth/me")
    assert response.status_code == 401
