from __future__ import annotations

from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.components.branches.models import Branch


async def list_branches(db: AsyncSession, *, include_inactive: bool = False) -> list[Branch]:
    stmt = select(Branch).order_by(Branch.code)
    if not include_inactive:
        stmt = stmt.where(Branch.is_active.is_(True))
    result = await db.execute(stmt)
    return list(result.scalars().all())
