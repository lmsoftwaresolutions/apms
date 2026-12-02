"""Store the supervisor remark on a leave request

Revision ID: 021_leave_approver_comment
Revises: 020_employee_portal_auth
Create Date: 2026-12-02
"""

from alembic import op

revision = "021_leave_approver_comment"
down_revision = "020_employee_portal_auth"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.execute("ALTER TABLE leave_requests ADD COLUMN IF NOT EXISTS approver_comment text")


def downgrade() -> None:
    op.execute("ALTER TABLE leave_requests DROP COLUMN IF EXISTS approver_comment")
