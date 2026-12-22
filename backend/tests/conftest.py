# =============================================================================
# Copyright (c) 2026 ZombieTech LLC. All rights reserved.
#
# SPDX-License-Identifier: PolyForm-Strict-1.0.0
# See LICENSE in the project root for the full terms.
#
# Licensing inquiries: license@zombietech.biz
# =============================================================================
# ai: claude-opus-5-5 | 2026-09-28
"""Shared fixtures: a fresh in-memory SQLite schema per test (a real DB, not a mock)."""
import asyncio
import os
from collections.abc import AsyncGenerator, Mapping

import pytest
from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker, create_async_engine
from sqlalchemy.pool import StaticPool

import app.models.models  # noqa: F401 — registers every table on Base.metadata
from app.database.database import Base


# ai: claude-sonnet-5-5 | 2026-12-22
# Set TEST_POSTGRES_URL (for example postgresql+psycopg://user:pw@127.0.0.1:55432/postgres) to run
# the suite against a real, disposable Postgres instead of in-memory SQLite. Every test gets a
# freshly created schema, dropped afterwards, so point it at a throwaway database only.
TEST_POSTGRES_URL = os.environ.get("TEST_POSTGRES_URL")


# ai: claude-sonnet-5-5 | 2026-12-22
# psycopg's async mode cannot run on Windows' default ProactorEventLoop, so every
# async test runs on a selector loop. Linux already uses one; this only changes Windows.
def pytest_asyncio_loop_factories(
    config: pytest.Config, item: pytest.Item
) -> Mapping[str, type[asyncio.AbstractEventLoop]]:
    return {"selector": asyncio.SelectorEventLoop}


@pytest.fixture
async def db() -> AsyncGenerator[AsyncSession, None]:
    if TEST_POSTGRES_URL:
        engine = create_async_engine(TEST_POSTGRES_URL)
    else:
        # StaticPool: an in-memory SQLite DB lives only as long as its connection, so
        # every session in the test must share that one connection.
        engine = create_async_engine("sqlite+aiosqlite://", poolclass=StaticPool)
    async with engine.begin() as conn:
        await conn.run_sync(Base.metadata.drop_all)
        await conn.run_sync(Base.metadata.create_all)
    try:
        async with async_sessionmaker(engine, autoflush=False, expire_on_commit=False)() as session:
            yield session
    finally:
        async with engine.begin() as conn:
            await conn.run_sync(Base.metadata.drop_all)
        await engine.dispose()
