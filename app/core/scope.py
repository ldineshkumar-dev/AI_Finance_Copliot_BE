from __future__ import annotations

import uuid
from dataclasses import dataclass

from sqlalchemy import Select


@dataclass(frozen=True)
class ScopeContext:
    """Who is calling and what branch(es) they can see -- resolved once per request from the
    caller's role/branch assignments (see components/users/service.py) and reused by every
    component's service for both query scoping and RBAC checks.

    Simplification for this increment: branch_ids is the union of branches across ALL of the
    caller's role assignments (not just the role relevant to a given endpoint), and
    is_cross_branch is true if ANY assignment is a cross-branch role. Good enough while a user
    holds at most one meaningful role; revisit if/when a user can hold conflicting roles across
    branches with different intended scopes per endpoint.
    """

    user_id: uuid.UUID
    role_codes: list[str]
    branch_ids: list[uuid.UUID]
    is_cross_branch: bool

    def has_role(self, *codes: str) -> bool:
        return any(code in self.role_codes for code in codes)


def apply_branch_scope(stmt: Select, model, scope: ScopeContext) -> Select:
    """Restricts a SELECT to the caller's branch(es) unless they hold a cross-branch role.

    This is the AUTHORITATIVE scoping gate today. The RLS policies (Alembic revision d79b14da96b5) mirror
    this at the database level but are defense-in-depth only (inert while the API connects as
    the table owner) -- do not rely on RLS alone; every list/read query in a service must call
    this.
    """
    if scope.is_cross_branch:
        return stmt
    return stmt.where(model.branch_id.in_(scope.branch_ids))
