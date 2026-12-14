"""Keep deleted attendance policies in the database.

A deleted policy stays on policy_master so employee links and attendance
audit traces can still point at it. deleted_at marks the retirement.
The row is not removed.

Revision ID: 030_policy_soft_delete
Revises: 029_employee_policy
Create Date: 2026-12-14
"""

from alembic import op

revision = "030_policy_soft_delete"
down_revision = "029_employee_policy"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.execute("ALTER TABLE policy_master ADD COLUMN deleted_at timestamptz")


def downgrade() -> None:
    op.execute("ALTER TABLE policy_master DROP COLUMN IF EXISTS deleted_at")
