"""Drop policy day-length minute columns; thresholds resolve from shift duration.

Revision ID: 036_remove_policy_day_minutes
Revises: 035_device_heartbeats
Create Date: 2026-12-16
"""

from alembic import op

revision = "036_remove_policy_day_minutes"
down_revision = "035_device_heartbeats"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.execute("ALTER TABLE policy_master DROP COLUMN IF EXISTS half_day_work_duration_minutes")
    op.execute("ALTER TABLE policy_master DROP COLUMN IF EXISTS full_day_work_duration_minutes")


def downgrade() -> None:
    # Defaults only. Tenant-specific values that were dropped are not recovered.
    op.execute(
        "ALTER TABLE policy_master ADD COLUMN half_day_work_duration_minutes integer NOT NULL DEFAULT 240"
    )
    op.execute(
        "ALTER TABLE policy_master ADD COLUMN full_day_work_duration_minutes integer NOT NULL DEFAULT 480"
    )
