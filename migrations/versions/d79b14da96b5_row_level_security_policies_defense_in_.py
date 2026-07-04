"""row level security policies (defense in depth)

Revision ID: d79b14da96b5
Revises: 22e488141b5b
Create Date: 2026-07-04 19:17:31.346753

"""
from typing import Sequence, Union

from alembic import op
import sqlalchemy as sa


# revision identifiers, used by Alembic.
revision: str = 'd79b14da96b5'
down_revision: Union[str, Sequence[str], None] = '22e488141b5b'
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    """Row-Level Security policies: a DB-level mirror of the app-layer branch/role scoping
    applied in app/core/scope.py (apply_branch_scope). These are DEFENSE IN DEPTH, not yet the
    primary gate: the single DATABASE_URL role the API connects with today is the table owner,
    and Postgres table owners bypass RLS by default. App-layer scoping is authoritative until a
    dedicated non-owner DB role is provisioned for the API connection (see CLAUDE.md), at which
    point these policies activate with no further migration needed.

    The GUCs referenced below (app.current_branch_ids, app.is_cross_branch) are set per-request
    via set_config(...) in app/core/database.py:apply_scope_guc, sourced from the caller's
    JWT-derived scope.
    """
    op.execute("ALTER TABLE vendors ENABLE ROW LEVEL SECURITY")
    op.execute("ALTER TABLE approvals ENABLE ROW LEVEL SECURITY")
    op.execute("ALTER TABLE audit_events ENABLE ROW LEVEL SECURITY")

    branch_scope_expr = (
        "current_setting('app.is_cross_branch', true) = 'true' "
        "OR branch_id = ANY (string_to_array("
        "nullif(current_setting('app.current_branch_ids', true), ''), ','"
        ")::uuid[])"
    )

    op.execute(
        f"""
        CREATE POLICY vendors_branch_scope ON vendors
            USING ({branch_scope_expr})
            WITH CHECK ({branch_scope_expr});
        """
    )
    op.execute(
        f"""
        CREATE POLICY approvals_branch_scope ON approvals
            USING ({branch_scope_expr})
            WITH CHECK ({branch_scope_expr});
        """
    )
    # audit_events has no WITH CHECK: rows are only ever inserted by write_audit() and the
    # table is append-only (see the previous revision's triggers), so there is nothing to
    # protect beyond read visibility. branch_id IS NULL (global/system events) is always
    # visible, matching components/audit/service.py's own scoping logic.
    op.execute(
        f"""
        CREATE POLICY audit_events_branch_scope ON audit_events
            USING (
                {branch_scope_expr}
                OR branch_id IS NULL
            );
        """
    )


def downgrade() -> None:
    op.execute("DROP POLICY IF EXISTS audit_events_branch_scope ON audit_events")
    op.execute("DROP POLICY IF EXISTS approvals_branch_scope ON approvals")
    op.execute("DROP POLICY IF EXISTS vendors_branch_scope ON vendors")

    op.execute("ALTER TABLE audit_events DISABLE ROW LEVEL SECURITY")
    op.execute("ALTER TABLE approvals DISABLE ROW LEVEL SECURITY")
    op.execute("ALTER TABLE vendors DISABLE ROW LEVEL SECURITY")
