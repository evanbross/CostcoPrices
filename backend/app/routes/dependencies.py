# =============================================================================
# Copyright (c) 2026 ZombieTech LLC. All rights reserved.
#
# SPDX-License-Identifier: PolyForm-Strict-1.0.0
# See LICENSE in the project root for the full terms.
#
# Licensing inquiries: license@zombietech.biz
# =============================================================================
# ai: claude-opus-5-5 | 2026-09-29
"""FastAPI dependencies that hand each request a service bound to its DB session."""
import secrets
from typing import Annotated

from fastapi import Depends, HTTPException, status
from fastapi.security import HTTPAuthorizationCredentials, HTTPBearer
from sqlalchemy.ext.asyncio import AsyncSession

from app.config import settings
from app.database.database import get_db
from app.services.item_service import ItemService
from app.services.receipt_service import ReceiptService
from app.services.shopping_list_service import ShoppingListService


async def get_item_service(db: AsyncSession = Depends(get_db)) -> ItemService:
    return ItemService(db)


async def get_receipt_service(db: AsyncSession = Depends(get_db)) -> ReceiptService:
    return ReceiptService(db)


async def get_shopping_list_service(db: AsyncSession = Depends(get_db)) -> ShoppingListService:
    return ShoppingListService(db)


# ai: claude-sonnet-5-5 | 2026-12-20
_bearer = HTTPBearer(auto_error=False)


async def require_access_token(
    credentials: Annotated[HTTPAuthorizationCredentials | None, Depends(_bearer)],
) -> None:
    """Reject the request unless it carries the configured shared secret.

    A no-op when APP_ACCESS_TOKEN is unset (local development). The comparison is
    constant-time so response timing doesn't reveal how much of a guess was right.
    """
    expected = settings.app_access_token
    if not expected:
        return
    supplied = credentials.credentials if credentials is not None else ""
    if not secrets.compare_digest(supplied.encode("utf-8"), expected.encode("utf-8")):
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="Invalid or missing access token",
            headers={"WWW-Authenticate": "Bearer"},
        )


ItemServiceDep = Annotated[ItemService, Depends(get_item_service)]
ReceiptServiceDep = Annotated[ReceiptService, Depends(get_receipt_service)]
ShoppingListServiceDep = Annotated[ShoppingListService, Depends(get_shopping_list_service)]
