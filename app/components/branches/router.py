from __future__ import annotations

from fastapi import APIRouter, Depends
from sqlalchemy.ext.asyncio import AsyncSession

from app.components.branches import service
from app.components.branches.schema import BranchRead
from app.core.database import get_db
from app.core.dependencies import get_scope
from app.core.scope import ScopeContext

router = APIRouter(prefix="/branches", tags=["branches"])


@router.get("", response_model=list[BranchRead])
async def list_branches(
    _scope: ScopeContext = Depends(get_scope),
    db: AsyncSession = Depends(get_db),
) -> list[BranchRead]:
    """Any authenticated user can list branches -- this is reference/master data (needed e.g.
    to pick a branch while onboarding a vendor), not itself branch-scoped.
    """
    return await service.list_branches(db)
