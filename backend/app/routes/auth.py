# =============================================================================
# Copyright (c) 2026 ZombieTech LLC. All rights reserved.
#
# SPDX-License-Identifier: PolyForm-Strict-1.0.0
# See LICENSE in the project root for the full terms.
#
# Licensing inquiries: license@zombietech.biz
# =============================================================================
# ai: claude-sonnet-5-5 | 2026-12-20
"""Auth endpoints the frontend uses to decide whether to show the login screen."""
from fastapi import APIRouter, Depends

from app.config import settings
from app.database.schemas import AuthStatus
from app.routes.dependencies import require_access_token

router = APIRouter(prefix="/api/auth", tags=["auth"])


@router.get("/status", response_model=AuthStatus)
async def auth_status() -> AuthStatus:
    """Open endpoint: tells the SPA whether it must ask for a token at all."""
    return AuthStatus(required=bool(settings.app_access_token))


@router.get("/verify", response_model=AuthStatus, dependencies=[Depends(require_access_token)])
async def verify_token() -> AuthStatus:
    """200 when the supplied token is valid (or none is required), 401 otherwise."""
    return AuthStatus(required=bool(settings.app_access_token))
