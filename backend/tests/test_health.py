# =============================================================================
# Copyright (c) 2026 ZombieTech LLC. All rights reserved.
#
# SPDX-License-Identifier: PolyForm-Strict-1.0.0
# See LICENSE in the project root for the full terms.
#
# Licensing inquiries: license@zombietech.biz
# =============================================================================
# ai: claude-sonnet-5-5 | 2026-12-20
"""/api/health reports the version that deploy.ps1 compares against pyproject.toml."""
import re
import tomllib
from pathlib import Path

from httpx import ASGITransport, AsyncClient

from app.main import app

_PYPROJECT = Path(__file__).resolve().parent.parent / "pyproject.toml"


async def test_health_reports_the_pyproject_version() -> None:
    declared = tomllib.loads(_PYPROJECT.read_text(encoding="utf-8"))["project"]["version"]

    async with AsyncClient(transport=ASGITransport(app=app), base_url="http://test") as client:
        response = await client.get("/api/health")

    assert response.status_code == 200
    assert response.json() == {"status": "ok", "version": declared}
    # deploy.ps1 and remote_deploy.sh parse this exact shape, so keep it a plain x.y.z.
    assert re.fullmatch(r"\d+\.\d+\.\d+", declared)
