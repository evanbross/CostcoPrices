# ai: claude-sonnet-4-6 | 2026-06-18
from collections.abc import AsyncGenerator

from sqlalchemy.engine import URL, make_url
from sqlalchemy.ext.asyncio import AsyncEngine, AsyncSession, async_sessionmaker, create_async_engine
from sqlalchemy.orm import DeclarativeBase

from app.config import settings

# ai: claude-opus-5-5 | 2026-09-28
# The configured URL stays in its plain sync form because Alembic migrates with a sync
# engine; the app derives its async driver from that one value so they can't drift.
# psycopg 3 serves both sync and async from the same dialect name.
_ASYNC_DRIVERS = {"sqlite": "sqlite+aiosqlite", "postgresql+psycopg": "postgresql+psycopg"}


def async_database_url(url: str | URL) -> URL:
    parsed = make_url(url)
    async_driver = _ASYNC_DRIVERS.get(parsed.drivername)
    if async_driver is None:
        raise ValueError(
            f"No async driver configured for database driver '{parsed.drivername}'. "
            f"Supported: {', '.join(_ASYNC_DRIVERS)}."
        )
    return parsed.set(drivername=async_driver)


# ai: claude-sonnet-5-5 | 2026-12-22
def _create_engine(url: URL) -> AsyncEngine:
    if url.get_backend_name() == "postgresql":
        # pool_pre_ping: Neon suspends idle computes and PgBouncer closes idle
        # connections, so test a pooled connection before handing it out.
        # prepare_threshold=None: never server-side prepare, which PgBouncer's
        # transaction pooling can't route reliably.
        return create_async_engine(url, pool_pre_ping=True, connect_args={"prepare_threshold": None})
    return create_async_engine(url)


engine = _create_engine(async_database_url(settings.sqlalchemy_url()))
# expire_on_commit=False: an async session can't lazily reload expired attributes,
# so objects must stay readable after commit when routes build their responses.
SessionLocal = async_sessionmaker(engine, autoflush=False, expire_on_commit=False)


class Base(DeclarativeBase):
    pass


# ai: claude-opus-5-5 | 2026-09-28
async def get_db() -> AsyncGenerator[AsyncSession, None]:
    async with SessionLocal() as db:
        yield db
