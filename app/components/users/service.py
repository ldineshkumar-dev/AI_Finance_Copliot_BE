from __future__ import annotations

from sqlalchemy import func as sa_func
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.components.users.models import Role, User, UserRole
from app.core.errors import UnauthorizedError
from app.core.schema import Page
from app.core.security import create_access_token, verify_password


async def _load_role_assignments(db: AsyncSession, user_id) -> list[tuple[str, object | None]]:
    result = await db.execute(
        select(Role.code, UserRole.branch_id)
        .join(UserRole, UserRole.role_id == Role.id)
        .where(UserRole.user_id == user_id)
    )
    return list(result.all())


async def authenticate(db: AsyncSession, *, email: str, password: str) -> tuple[User, str]:
    result = await db.execute(select(User).where(User.email == email))
    user = result.scalar_one_or_none()
    if user is None or not user.is_active or not verify_password(password, user.password_hash):
        raise UnauthorizedError("Invalid email or password")

    role_rows = await _load_role_assignments(db, user.id)
    role_codes = sorted({code for code, _ in role_rows})
    branch_ids = [str(branch_id) for _, branch_id in role_rows if branch_id is not None]
    is_cross_branch = any(branch_id is None for _, branch_id in role_rows)

    token = create_access_token(
        subject=str(user.id),
        role_codes=role_codes,
        branch_ids=branch_ids,
        is_cross_branch=is_cross_branch,
    )
    return user, token


async def list_users(db: AsyncSession, *, page: int, page_size: int) -> Page[User]:
    stmt = select(User).order_by(User.email)
    total = (await db.execute(select(sa_func.count()).select_from(stmt.subquery()))).scalar_one()

    stmt = stmt.offset((page - 1) * page_size).limit(page_size)
    rows = (await db.execute(stmt)).scalars().all()

    return Page(items=rows, total=total, page=page, page_size=page_size)


async def list_roles(db: AsyncSession) -> list[Role]:
    result = await db.execute(select(Role).order_by(Role.code))
    return list(result.scalars().all())
