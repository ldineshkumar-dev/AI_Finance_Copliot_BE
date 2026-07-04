from __future__ import annotations

from fastapi import APIRouter, Depends, Query
from sqlalchemy.ext.asyncio import AsyncSession

from app.components.users import service
from app.components.users.models import User
from app.components.users.schema import LoginRequest, MeResponse, RoleRead, TokenResponse, UserRead
from app.core.database import get_db
from app.core.dependencies import get_current_user, get_scope, require_role
from app.core.schema import Page
from app.core.scope import ScopeContext

# Login lives on this router (not a standalone "auth" component) per the PRD's own grouping of
# "auth/users" -- see CLAUDE.md's API surface section.
router = APIRouter(tags=["users"])


@router.post("/auth/login", response_model=TokenResponse)
async def login(payload: LoginRequest, db: AsyncSession = Depends(get_db)) -> TokenResponse:
    _, token = await service.authenticate(db, email=payload.email, password=payload.password)
    return TokenResponse(access_token=token)


@router.get("/me", response_model=MeResponse)
async def read_current_user(
    user: User = Depends(get_current_user),
    scope: ScopeContext = Depends(get_scope),
) -> MeResponse:
    return MeResponse(
        id=user.id,
        email=user.email,
        full_name=user.full_name,
        is_active=user.is_active,
        role_codes=scope.role_codes,
        branch_ids=scope.branch_ids,
        is_cross_branch=scope.is_cross_branch,
    )


@router.get("/users", response_model=Page[UserRead])
async def list_users(
    page: int = Query(default=1, ge=1),
    page_size: int = Query(default=25, ge=1, le=200),
    _scope: ScopeContext = Depends(require_role("ADMIN")),
    db: AsyncSession = Depends(get_db),
) -> Page[UserRead]:
    return await service.list_users(db, page=page, page_size=page_size)


@router.get("/roles", response_model=list[RoleRead])
async def list_roles(
    _scope: ScopeContext = Depends(require_role("ADMIN")),
    db: AsyncSession = Depends(get_db),
) -> list[RoleRead]:
    return await service.list_roles(db)
