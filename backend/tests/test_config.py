# =============================================================================
# Copyright (c) 2026 ZombieTech LLC. All rights reserved.
#
# SPDX-License-Identifier: PolyForm-Strict-1.0.0
# See LICENSE in the project root for the full terms.
#
# Licensing inquiries: license@zombietech.biz
# =============================================================================
# ai: claude-sonnet-5-5 | 2026-12-22
"""The SQLite URL setting is read from SQLITE_DATABASE_URL, and only from that name."""
import re
from pathlib import Path

import pytest

from app.config import Settings

COMPOSE_FILE = Path(__file__).resolve().parents[2] / "docker-compose.yml"


def test_sqlite_database_url_is_read_from_its_env_var(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setenv("ANTHROPIC_API_KEY", "test-key")
    monkeypatch.setenv("SQLITE_DATABASE_URL", "sqlite:////tmp/from-env.db")

    assert Settings(_env_file=None).sqlite_database_url == "sqlite:////tmp/from-env.db"


def test_legacy_database_url_is_ignored(monkeypatch: pytest.MonkeyPatch) -> None:
    # DATABASE_URL is now free for a future non-SQLite backend, so it must not be
    # mistaken for the SQLite path (it would otherwise point SQLite at a Postgres URL).
    monkeypatch.setenv("ANTHROPIC_API_KEY", "test-key")
    monkeypatch.delenv("SQLITE_DATABASE_URL", raising=False)
    monkeypatch.setenv("DATABASE_URL", "postgresql://example/ignored")

    assert Settings(_env_file=None).sqlite_database_url == "sqlite:///./costco_prices.db"


def test_production_compose_pins_the_postgres_backend() -> None:
    # The container has no volume, so if compose stopped selecting Postgres the app would
    # silently fall back to a SQLite file on the container's ephemeral filesystem and lose
    # every write on the next redeploy.
    compose = COMPOSE_FILE.read_text(encoding="utf-8")

    assert re.search(r"^\s+DATABASE_BACKEND: postgres\s*$", compose, re.M)


# ai: claude-sonnet-5-5 | 2026-12-22
def _postgres_settings(**overrides: str) -> Settings:
    values = {
        "anthropic_api_key": "test-key",
        "database_backend": "postgres",
        "postgres_host": "ep-example-pooler.us-east-2.aws.neon.tech",
        "postgres_db": "neondb",
        "postgres_user": "app",
        "postgres_password": "secret",
    }
    return Settings(_env_file=None, **{**values, **overrides})  # pyright: ignore[reportArgumentType]


def test_direct_url_drops_the_pooler_suffix_but_the_app_url_keeps_it() -> None:
    settings = _postgres_settings()

    assert settings.sqlalchemy_url().host == "ep-example-pooler.us-east-2.aws.neon.tech"
    assert settings.sqlalchemy_url(direct=True).host == "ep-example.us-east-2.aws.neon.tech"


def test_postgres_host_pasted_from_a_connection_string_is_rejected() -> None:
    with pytest.raises(ValueError, match="bare hostname"):
        _postgres_settings(postgres_host="ep-example.us-east-2.aws.neon.tech/neondb")


def test_postgres_backend_requires_its_settings() -> None:
    with pytest.raises(ValueError, match="POSTGRES_DB"):
        _postgres_settings(postgres_db="")
