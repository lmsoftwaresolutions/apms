"""Tenant switch for the Android face terminal

Revision ID: 022_android_face_terminal
Revises: 021_leave_approver_comment
Create Date: 2026-12-02
"""

from alembic import op

revision = "022_android_face_terminal"
down_revision = "021_leave_approver_comment"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.execute(
        "ALTER TABLE tenants ADD COLUMN IF NOT EXISTS "
        "android_face_terminal_enabled boolean NOT NULL DEFAULT false"
    )


def downgrade() -> None:
    op.execute("ALTER TABLE tenants DROP COLUMN IF EXISTS android_face_terminal_enabled")
