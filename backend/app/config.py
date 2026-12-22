# ai: claude-sonnet-4-6 | 2026-06-18
import os
import re
import sys
from pathlib import Path
from typing import Literal, Self

from pydantic import SecretStr, model_validator
from pydantic_settings import BaseSettings, SettingsConfigDict
from sqlalchemy.engine import URL, make_url

_ENV_FILE = Path(__file__).resolve().parent.parent / ".env"
_ENV_EXAMPLE = Path(__file__).resolve().parent.parent / ".env.example"


# ai: claude-sonnet-5-5 | 2026-12-20
# In a container there is no .env file: the key arrives as a real environment variable,
# which pydantic-settings reads first. Only bootstrap the template when neither exists.
def _ensure_env_file() -> None:
    if not _ENV_FILE.exists() and "ANTHROPIC_API_KEY" not in os.environ:
        _ENV_FILE.write_text(_ENV_EXAMPLE.read_text(encoding="utf-8"), encoding="utf-8")  # ai: claude-opus-5-5 | 2026-09-28
        print(
            f"[config] No .env found — created a template at {_ENV_FILE}\n"
            "         Fill in ANTHROPIC_API_KEY and restart.",
            file=sys.stderr,
        )
        sys.exit(1)


_ensure_env_file()


class Settings(BaseSettings):
    model_config = SettingsConfigDict(env_file=_ENV_FILE, extra="ignore")

    anthropic_api_key: str
    # ai: claude-sonnet-5-5 | 2026-12-22
    # Which database the app uses. SQLite is the default for local development; the
    # server runs Postgres (Neon). Both sets of settings can live in .env at once.
    database_backend: Literal["sqlite", "postgres"] = "sqlite"
    sqlite_database_url: str = "sqlite:///./costco_prices.db"
    # POSTGRES_HOST is the host the APP connects to; on Neon that is the pooled one
    # (name contains "-pooler"). Migrations use the direct host derived from it.
    postgres_host: str = ""
    postgres_port: int = 5432
    postgres_db: str = ""
    postgres_user: str = ""
    postgres_password: SecretStr = SecretStr("")
    postgres_sslmode: str = "require"
    postgres_channel_binding: str = ""  # Neon connection strings set this to "require"
    cors_origins: str = "http://costco.localhost"  # ai: claude-opus-5-5 | 2026-09-28
    # ai: claude-sonnet-5-5 | 2026-12-20
    # Shared secret every /api request (except health and auth status) must present as
    # "Authorization: Bearer <token>". Empty disables the check, which is only meant for
    # local development; docker-compose.yml makes it mandatory in production.
    app_access_token: str = ""

    # ai: claude-sonnet-5-5 | 2026-12-22
    @model_validator(mode="after")
    def _require_postgres_settings(self) -> Self:
        if self.database_backend != "postgres":
            return self
        required = {
            "POSTGRES_HOST": self.postgres_host,
            "POSTGRES_DB": self.postgres_db,
            "POSTGRES_USER": self.postgres_user,
            "POSTGRES_PASSWORD": self.postgres_password.get_secret_value(),
        }
        missing = [name for name, value in required.items() if not value]
        if missing:
            raise ValueError(f"DATABASE_BACKEND=postgres requires: {', '.join(missing)}")
        # A connection string reads "user:pw@host:port/db"; pasting part of it into
        # POSTGRES_HOST otherwise fails later as a baffling DNS error.
        if re.search(r"[/?@:\s]", self.postgres_host):
            raise ValueError(
                "POSTGRES_HOST must be a bare hostname (no '/', '?', '@', ':' or spaces); "
                "the database, port and user belong in POSTGRES_DB, POSTGRES_PORT and POSTGRES_USER"
            )
        return self

    def sqlalchemy_url(self, *, direct: bool = False) -> URL:
        """The synchronous SQLAlchemy URL for the configured backend.

        direct=True is for schema migrations and bulk copies: it drops Neon's "-pooler"
        suffix to reach the unpooled endpoint, because PgBouncer's transaction pooling
        breaks session-level behaviour that those operations rely on. The app itself
        keeps the pooled host. It has no effect for SQLite.
        """
        if self.database_backend == "sqlite":
            return make_url(self.sqlite_database_url)
        host = re.sub(r"-pooler(?=\.)", "", self.postgres_host, count=1) if direct else self.postgres_host
        query = {"sslmode": self.postgres_sslmode}
        if self.postgres_channel_binding:
            query["channel_binding"] = self.postgres_channel_binding
        return URL.create(
            "postgresql+psycopg",
            username=self.postgres_user,
            password=self.postgres_password.get_secret_value(),
            host=host,
            port=self.postgres_port,
            database=self.postgres_db,
            query=query,
        )


settings = Settings()
