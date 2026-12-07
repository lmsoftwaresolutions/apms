"""Branch default weekly-off weekdays

Revision ID: 023_branch_weekly_off
Revises: 022_android_face_terminal
Create Date: 2026-12-03
"""

from alembic import op

revision = "023_branch_weekly_off"
down_revision = "022_android_face_terminal"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.execute(
        "ALTER TABLE branches ADD COLUMN IF NOT EXISTS "
        "weekly_off_days jsonb NOT NULL DEFAULT '[6]'::jsonb"
    )
    op.execute(
        "ALTER TABLE branches ADD COLUMN IF NOT EXISTS "
        "weekly_off_paid boolean NOT NULL DEFAULT true"
    )
    op.execute(
        "ALTER TABLE departments ADD COLUMN IF NOT EXISTS "
        "weekly_off_days jsonb DEFAULT NULL"
    )
    op.execute(
        "ALTER TABLE departments ADD COLUMN IF NOT EXISTS "
        "weekly_off_paid boolean DEFAULT NULL"
    )
    op.execute(
        "ALTER TABLE leave_types ADD COLUMN IF NOT EXISTS "
        "is_paid boolean NOT NULL DEFAULT true"
    )
    op.execute(
        "ALTER TABLE holidays ADD COLUMN IF NOT EXISTS "
        "is_paid boolean NOT NULL DEFAULT true"
    )


def downgrade() -> None:
    op.execute("ALTER TABLE holidays DROP COLUMN IF EXISTS is_paid")
    op.execute("ALTER TABLE leave_types DROP COLUMN IF EXISTS is_paid")
    op.execute("ALTER TABLE departments DROP COLUMN IF EXISTS weekly_off_paid")
    op.execute("ALTER TABLE departments DROP COLUMN IF EXISTS weekly_off_days")
    op.execute("ALTER TABLE branches DROP COLUMN IF EXISTS weekly_off_paid")
    op.execute("ALTER TABLE branches DROP COLUMN IF EXISTS weekly_off_days")

