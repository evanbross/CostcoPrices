# ai: claude-sonnet-4-6 | 2026-06-18
import logging
import sys
import tomllib
from contextlib import asynccontextmanager
from pathlib import Path

from fastapi import Depends, FastAPI, Request, status
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import FileResponse, JSONResponse
from fastapi.staticfiles import StaticFiles
from sqlalchemy import text

from app.config import settings
from app.database.database import Base, engine
from app.database.schemas import HealthResponse
from app.routes import auth, items, receipts, reports, shopping_lists
from app.routes.dependencies import require_access_token
from app.services.errors import ConflictError, NotFoundError

logging.basicConfig(
    level=logging.INFO,
    format="%(asctime)s [%(levelname)s] %(name)s (%(filename)s:%(lineno)d): %(message)s",
    stream=sys.stdout,
)
logger = logging.getLogger(__name__)

_FRONTEND_DIST = Path(__file__).resolve().parent.parent.parent / "frontend" / "dist"
_PYPROJECT = Path(__file__).resolve().parent.parent / "pyproject.toml"


# ai: claude-sonnet-5-5 | 2026-12-20
def _read_app_version() -> str:
    """The app version, read from backend/pyproject.toml so it is defined in one place.

    The project is never pip-installed (the Docker image uses --no-install-project), so
    importlib.metadata has nothing to read; pyproject.toml ships in the image instead.
    """
    with _PYPROJECT.open("rb") as handle:
        return str(tomllib.load(handle)["project"]["version"])


APP_VERSION = _read_app_version()


# ai: claude-opus-5-5 | 2026-09-28
async def _check_database() -> None:
    try:
        async with engine.connect() as conn:
            await conn.execute(text("SELECT 1"))
        logger.info("Database reachable.")
    except Exception as exc:
        raise RuntimeError(f"Database health check failed: {exc}") from exc


@asynccontextmanager
async def lifespan(app: FastAPI):
    logger.info("Starting up — initialising database...")
    # ai: claude-opus-5-5 | 2026-09-28
    async with engine.begin() as conn:
        await conn.run_sync(Base.metadata.create_all)
    try:
        await _check_database()
    except RuntimeError as exc:
        logger.critical("Startup check failed: %s", exc)
        sys.exit(1)
    logger.info("Database ready.")
    # ai: claude-sonnet-5-5 | 2026-12-20
    if not settings.app_access_token:
        logger.warning("APP_ACCESS_TOKEN is not set: the API is UNAUTHENTICATED (fine for local dev only).")
    yield


app = FastAPI(
    title="CostcoPrices API",
    version=APP_VERSION,
    description="Track Costco item prices over time.",
    lifespan=lifespan,
)

app.add_middleware(
    CORSMiddleware,
    allow_origins=[o.strip() for o in settings.cors_origins.split(",")],
    allow_credentials=True,
    allow_methods=["*"],
    allow_headers=["*"],
)

# ai: claude-opus-5-5 | 2026-09-29
# Services raise domain errors; this is the one place they become HTTP statuses.
@app.exception_handler(NotFoundError)
async def _not_found(_request: Request, exc: NotFoundError) -> JSONResponse:
    return JSONResponse(status_code=status.HTTP_404_NOT_FOUND, content={"detail": str(exc)})


@app.exception_handler(ConflictError)
async def _conflict(_request: Request, exc: ConflictError) -> JSONResponse:
    return JSONResponse(status_code=status.HTTP_409_CONFLICT, content={"detail": str(exc)})


# ai: claude-sonnet-5-5 | 2026-12-20
# Every data router requires the shared access token. auth.router (status/verify) and
# /api/health stay open: the SPA needs them before it has a token, and the container
# healthcheck has none.
_PROTECTED = [Depends(require_access_token)]
app.include_router(auth.router)
app.include_router(items.router, dependencies=_PROTECTED)
app.include_router(receipts.router, dependencies=_PROTECTED)
app.include_router(reports.router, dependencies=_PROTECTED)
app.include_router(shopping_lists.router, dependencies=_PROTECTED)


@app.get("/api/health", tags=["health"], response_model=HealthResponse)
async def health() -> HealthResponse:
    return HealthResponse(status="ok", version=APP_VERSION)


# Serve the built frontend — only when dist/ exists (not in dev mode).
# StaticFiles with html=True doesn't do SPA fallback for unknown paths, so we
# use a catch-all route that serves index.html for any path that isn't a real file.
if _FRONTEND_DIST.exists():
    app.mount("/assets", StaticFiles(directory=str(_FRONTEND_DIST / "assets")), name="assets")

    @app.get("/{full_path:path}", include_in_schema=False)
    async def serve_spa(full_path: str) -> FileResponse:
        candidate = _FRONTEND_DIST / full_path
        if candidate.is_file():
            return FileResponse(str(candidate))
        return FileResponse(str(_FRONTEND_DIST / "index.html"))
