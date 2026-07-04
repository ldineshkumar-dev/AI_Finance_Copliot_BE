"""FastAPI dependencies for authentication, scope resolution, and RBAC.

Auth is cross-cutting by nature, so this is the one deliberate exception to "core has no
domain logic": it reads the users component's models (User/Role/UserRole) to answer "who is
calling and what can they see". Every other component's router depends on `get_scope` /
`require_role` from here rather than reimplementing auth.
"""
from __future__ import annotations

import uuid
from collections.abc import Callable

from fastapi import Depends
from fastapi.security import HTTPAuthorizationCredentials, HTTPBearer
from jwt import PyJWTError
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.components.users.models import Role, User, UserRole
from app.core.database import apply_scope_guc, get_db
from app.core.errors import ForbiddenError, UnauthorizedError
from app.core.scope import ScopeContext
from app.core.security import decode_token

_bearer = HTTPBearer(auto_error=False)


async def get_current_user(
    credentials: HTTPAuthorizationCredentials | None = Depends(_bearer),
    db: AsyncSession = Depends(get_db),
) -> User:
    # Raises the shared AppError hierarchy (not fastapi.HTTPException) so every error response
    # -- auth failures included -- comes back in the same {"error": {...}} envelope.
    if credentials is None:
        raise UnauthorizedError("Not authenticated")

    try:
        payload = decode_token(credentials.credentials)
    except PyJWTError as exc:
        raise UnauthorizedError("Invalid or expired token") from exc

    try:
        user_id = uuid.UUID(payload["sub"])
    except (KeyError, ValueError) as exc:
        raise UnauthorizedError("Invalid token subject") from exc

    result = await db.execute(select(User).where(User.id == user_id))
    user = result.scalar_one_or_none()
    if user is None or not user.is_active:
        raise UnauthorizedError("User not found or inactive")
    return user


async def get_scope(
    user: User = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
) -> ScopeContext:
    result = await db.execute(
        select(Role.code, UserRole.branch_id)
        .join(UserRole, UserRole.role_id == Role.id)
        .where(UserRole.user_id == user.id)
    )
    rows = result.all()

    role_codes = sorted({code for code, _ in rows})
    branch_ids = [branch_id for _, branch_id in rows if branch_id is not None]
    is_cross_branch = any(branch_id is None for _, branch_id in rows)

    scope = ScopeContext(
        user_id=user.id,
        role_codes=role_codes,
        branch_ids=branch_ids,
        is_cross_branch=is_cross_branch,
    )
    await apply_scope_guc(db, branch_ids=scope.branch_ids, is_cross_branch=scope.is_cross_branch)
    return scope


def require_role(*allowed_codes: str) -> Callable:
    """Dependency factory: 403s unless the caller holds at least one of `allowed_codes`."""

    async def _dependency(scope: ScopeContext = Depends(get_scope)) -> ScopeContext:
        if not scope.has_role(*allowed_codes):
            raise ForbiddenError("Insufficient role for this action")
        return scope

    return _dependency
