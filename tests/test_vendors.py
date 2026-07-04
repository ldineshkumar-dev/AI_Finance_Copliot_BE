from __future__ import annotations

import uuid

import bcrypt
import pytest
from sqlalchemy import select

from app.components.approvals import service as approvals_service
from app.components.branches.models import Branch
from app.components.users.models import Role, User, UserRole
from app.core.errors import ForbiddenError
from app.core.scope import ScopeContext
from tests.conftest import login


async def _create_user(db_session, *, email: str, password: str, role_assignments) -> User:
    """role_assignments: list of (role_code, branch_id_or_None) pairs."""
    password_hash = bcrypt.hashpw(password.encode(), bcrypt.gensalt()).decode()
    user = User(email=email, password_hash=password_hash, full_name=email)
    db_session.add(user)
    await db_session.flush()

    for role_code, branch_id in role_assignments:
        role_id = (
            await db_session.execute(select(Role.id).where(Role.code == role_code))
        ).scalar_one()
        db_session.add(UserRole(user_id=user.id, role_id=role_id, branch_id=branch_id))
    await db_session.flush()
    return user


async def _branch_ids(db_session) -> list:
    result = await db_session.execute(select(Branch.id).order_by(Branch.code))
    return list(result.scalars().all())


async def test_vendor_create_submit_approve_flow(client):
    ap_headers = await login(client, "ap_exec@pharmafin.dev")

    create_resp = await client.post(
        "/api/v1/vendors",
        json={"legal_name": "Test Flow Pharma Distributors", "category": "manufacturer"},
        headers=ap_headers,
    )
    assert create_resp.status_code == 201
    vendor = create_resp.json()
    assert vendor["status"] == "draft"

    submit_resp = await client.post(f"/api/v1/vendors/{vendor['id']}/submit", headers=ap_headers)
    assert submit_resp.status_code == 200
    assert submit_resp.json()["status"] == "pending_approval"

    fin_headers = await login(client, "fin_mgr@pharmafin.dev")
    approve_resp = await client.post(
        f"/api/v1/vendors/{vendor['id']}/approve",
        json={"comment": "looks good"},
        headers=fin_headers,
    )
    assert approve_resp.status_code == 200
    assert approve_resp.json()["status"] == "active"


async def test_vendor_reject_flow(client):
    ap_headers = await login(client, "ap_exec@pharmafin.dev")
    create_resp = await client.post(
        "/api/v1/vendors", json={"legal_name": "Reject Me Pharma"}, headers=ap_headers
    )
    vendor_id = create_resp.json()["id"]
    await client.post(f"/api/v1/vendors/{vendor_id}/submit", headers=ap_headers)

    fin_headers = await login(client, "fin_mgr@pharmafin.dev")
    reject_resp = await client.post(
        f"/api/v1/vendors/{vendor_id}/reject",
        json={"comment": "duplicate of existing vendor"},
        headers=fin_headers,
    )
    assert reject_resp.status_code == 200
    assert reject_resp.json()["status"] == "rejected"


async def test_approval_self_decision_blocked(db_session):
    # Exercised at the service level rather than through the HTTP vendor flow: a user holding
    # both AP_EXEC and FIN_MGR is, by ScopeContext's own rules, cross-branch overall -- and
    # create_vendor correctly refuses cross-branch callers (no single "own branch" to assign),
    # so that combination can never legitimately reach vendors/{id}/approve as its own maker via
    # the API. The maker-checker guard itself (approvals.service.decide) is still directly
    # testable and is the thing this test verifies.
    branch_id = (await _branch_ids(db_session))[0]
    maker = await _create_user(
        db_session,
        email="maker@pharmafin.dev",
        password="Maker@123",
        role_assignments=[("AP_EXEC", branch_id), ("FIN_MGR", None)],
    )

    approval = await approvals_service.create_pending_approval(
        db_session,
        branch_id=branch_id,
        entity_type="vendor",
        entity_id=uuid.uuid4(),
        approver_role="FIN_MGR",
        created_by=maker.id,
    )

    scope = ScopeContext(
        user_id=maker.id,
        role_codes=["AP_EXEC", "FIN_MGR"],
        branch_ids=[branch_id],
        is_cross_branch=True,
    )

    with pytest.raises(ForbiddenError):
        await approvals_service.decide(
            db_session,
            approval,
            decided_by=maker.id,
            maker_id=maker.id,
            scope=scope,
            approve=True,
        )


async def test_vendor_not_visible_across_branches(client, db_session):
    branch_ids = await _branch_ids(db_session)
    assert len(branch_ids) >= 2

    ap_headers = await login(client, "ap_exec@pharmafin.dev")  # seeded against branch_ids[0]
    create_resp = await client.post(
        "/api/v1/vendors", json={"legal_name": "Branch Scoped Vendor"}, headers=ap_headers
    )
    vendor_id = create_resp.json()["id"]

    await _create_user(
        db_session,
        email="other-branch@pharmafin.dev",
        password="OtherBranch@123",
        role_assignments=[("AP_EXEC", branch_ids[1])],
    )
    other_headers = await login(client, "other-branch@pharmafin.dev", password="OtherBranch@123")

    get_resp = await client.get(f"/api/v1/vendors/{vendor_id}", headers=other_headers)
    assert get_resp.status_code == 404

    list_resp = await client.get("/api/v1/vendors", headers=other_headers)
    assert all(v["id"] != vendor_id for v in list_resp.json()["items"])
