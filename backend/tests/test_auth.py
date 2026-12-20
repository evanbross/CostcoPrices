# =============================================================================
# Copyright (c) 2026 ZombieTech LLC. All rights reserved.
#
# SPDX-License-Identifier: PolyForm-Strict-1.0.0
# See LICENSE in the project root for the full terms.
#
# Licensing inquiries: license@zombietech.biz
# =============================================================================
# ai: claude-sonnet-5-5 | 2026-12-20
"""Shared-secret access control, exercised through the real app and a real SQLite schema."""
from collections.abc import AsyncGenerator

import pytest
from httpx import ASGITransport, AsyncClient
from sqlalchemy.ext.asyncio import AsyncSession

from app.config import settings
from app.database.database import get_db
from app.main import app

TOKEN = "correct-horse-battery-staple"

# One GET per protected router. Adding a router to app.main without protecting it
# means adding it here, and this test fails until it is protected.
PROTECTED_PATHS = ["/api/items", "/api/receipts", "/api/shopping-lists"]


@pytest.fixture
async def client(db: AsyncSession) -> AsyncGenerator[AsyncClient, None]:
    async def override_get_db() -> AsyncGenerator[AsyncSession, None]:
        yield db

    app.dependency_overrides[get_db] = override_get_db
    try:
        async with AsyncClient(transport=ASGITransport(app=app), base_url="http://test") as http:
            yield http
    finally:
        app.dependency_overrides.clear()


@pytest.fixture
def token_required(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(settings, "app_access_token", TOKEN)


@pytest.mark.parametrize("path", PROTECTED_PATHS)
async def test_protected_routes_reject_missing_token(
    client: AsyncClient, token_required: None, path: str
) -> None:
    response = await client.get(path)

    assert response.status_code == 401
    assert response.headers["www-authenticate"] == "Bearer"


@pytest.mark.parametrize("header", ["Bearer wrong-token", "Bearer ", "Basic " + TOKEN, TOKEN])
async def test_protected_routes_reject_bad_credentials(
    client: AsyncClient, token_required: None, header: str
) -> None:
    response = await client.get("/api/items", headers={"Authorization": header})

    assert response.status_code == 401


@pytest.mark.parametrize("path", PROTECTED_PATHS)
async def test_protected_routes_accept_correct_token(
    client: AsyncClient, token_required: None, path: str
) -> None:
    response = await client.get(path, headers={"Authorization": f"Bearer {TOKEN}"})

    assert response.status_code == 200


async def test_non_ascii_configured_token_rejects_with_401_not_500(
    client: AsyncClient, monkeypatch: pytest.MonkeyPatch
) -> None:
    # secrets.compare_digest raises TypeError on non-ASCII *str* arguments; the
    # dependency compares encoded bytes so an odd configured token can't cause a 500.
    monkeypatch.setattr(settings, "app_access_token", "pässwörd-✓")

    response = await client.get("/api/auth/verify", headers={"Authorization": "Bearer nope"})

    assert response.status_code == 401


async def test_health_and_auth_status_stay_open(client: AsyncClient, token_required: None) -> None:
    health = await client.get("/api/health")
    status = await client.get("/api/auth/status")

    assert health.status_code == 200
    assert status.status_code == 200
    assert status.json() == {"required": True}


async def test_verify_endpoint_checks_the_token(client: AsyncClient, token_required: None) -> None:
    missing = await client.get("/api/auth/verify")
    wrong = await client.get("/api/auth/verify", headers={"Authorization": "Bearer nope"})
    good = await client.get("/api/auth/verify", headers={"Authorization": f"Bearer {TOKEN}"})

    assert missing.status_code == 401
    assert wrong.status_code == 401
    assert good.status_code == 200
    assert good.json() == {"required": True}


async def test_auth_is_disabled_when_no_token_is_configured(
    client: AsyncClient, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setattr(settings, "app_access_token", "")

    items = await client.get("/api/items")
    status = await client.get("/api/auth/status")

    assert items.status_code == 200
    assert status.json() == {"required": False}
