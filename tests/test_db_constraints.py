"""Direct tests of the Postgres-level trigger behavior the Alembic migrations establish.

These are DB invariants, not app-service logic -- the app-level test suite (test_vendors.py
etc.) exercises them only incidentally. Each one is a real constraint that must survive
independent of whatever the Python service layer does, so it gets direct coverage here.
"""
from __future__ import annotations

import uuid

import pytest
from sqlalchemy import select
from sqlalchemy.exc import DBAPIError

from app.components.audit.models import AuditEvent
from app.components.branches.models import Branch
from app.components.users.models import Role, User, UserRole
from app.components.vendors.models import Vendor


async def test_audit_events_reject_update(db_session):
    event = AuditEvent(actor_id=None, action="create", entity_type="vendor", entity_id=uuid.uuid4())
    db_session.add(event)
    await db_session.flush()

    event.action = "tampered"
    with pytest.raises(DBAPIError):
        await db_session.flush()


async def test_audit_events_reject_delete(db_session):
    event = AuditEvent(actor_id=None, action="create", entity_type="vendor", entity_id=uuid.uuid4())
    db_session.add(event)
    await db_session.flush()

    await db_session.delete(event)
    with pytest.raises(DBAPIError):
        await db_session.flush()


async def test_user_roles_requires_branch_for_non_cross_branch_role(db_session):
    role = (await db_session.execute(select(Role).where(Role.code == "AP_EXEC"))).scalar_one()
    user = User(
        email=f"trigger-test-{uuid.uuid4()}@pharmafin.dev",
        password_hash="x",
        full_name="Trigger Test",
    )
    db_session.add(user)
    await db_session.flush()

    db_session.add(UserRole(user_id=user.id, role_id=role.id, branch_id=None))
    with pytest.raises(DBAPIError):
        await db_session.flush()


async def test_user_roles_allows_null_branch_for_cross_branch_role(db_session):
    role = (await db_session.execute(select(Role).where(Role.code == "FIN_MGR"))).scalar_one()
    user = User(
        email=f"trigger-test-{uuid.uuid4()}@pharmafin.dev",
        password_hash="x",
        full_name="Trigger Test",
    )
    db_session.add(user)
    await db_session.flush()

    db_session.add(UserRole(user_id=user.id, role_id=role.id, branch_id=None))
    await db_session.flush()  # must not raise


async def test_vendor_updated_at_advances_on_update(db_session):
    branch = (await db_session.execute(select(Branch).limit(1))).scalar_one()
    vendor = Vendor(branch_id=branch.id, legal_name="Trigger Test Vendor", status="draft")
    db_session.add(vendor)
    await db_session.flush()
    await db_session.refresh(vendor)
    original_updated_at = vendor.updated_at

    vendor.status = "pending_approval"
    await db_session.flush()
    await db_session.refresh(vendor)

    assert vendor.updated_at > original_updated_at
