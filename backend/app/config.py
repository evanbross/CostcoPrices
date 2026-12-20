# ai: claude-sonnet-4-6 | 2026-06-18
import os
import sys
from pathlib import Path

from pydantic_settings import BaseSettings, SettingsConfigDict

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
    database_url: str = "sqlite:///./costco_prices.db"
    cors_origins: str = "http://costco.localhost"  # ai: claude-opus-5-5 | 2026-09-28
    # ai: claude-sonnet-5-5 | 2026-12-20
    # Shared secret every /api request (except health and auth status) must present as
    # "Authorization: Bearer <token>". Empty disables the check, which is only meant for
    # local development; docker-compose.yml makes it mandatory in production.
    app_access_token: str = ""


settings = Settings()
