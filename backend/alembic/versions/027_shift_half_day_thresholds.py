"""Move day-length thresholds from the policy to the shift template.

The policy keeps allowances, cutoffs, and overtime controls. The shift template
now owns the half-day minutes, defaulting to half of its net scheduled minutes.

Revision ID: 027_shift_half_day_thresholds
Revises: 026_device_user_map
Create Date: 2026-12-10
"""

from alembic import op

revision = "027_shift_half_day_thresholds"
down_revision = "026_device_user_map"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.execute("ALTER TABLE shift_templates ADD COLUMN half_day_minutes integer")
    op.execute(
        "ALTER TABLE policy_master DROP COLUMN IF EXISTS half_day_work_duration_minutes"
    )
    op.execute(
        "ALTER TABLE policy_master DROP COLUMN IF EXISTS full_day_work_duration_minutes"
    )


def downgrade() -> None:
    op.execute(
        """
        ALTER TABLE policy_master
        ADD COLUMN half_day_work_duration_minutes integer NOT NULL DEFAULT 240,
        ADD COLUMN full_day_work_duration_minutes integer NOT NULL DEFAULT 480
        """
    )
    op.execute(
        "ALTER TABLE policy_master ALTER COLUMN half_day_work_duration_minutes DROP DEFAULT"
    )
    op.execute(
        "ALTER TABLE policy_master ALTER COLUMN full_day_work_duration_minutes DROP DEFAULT"
    )
    op.execute("ALTER TABLE shift_templates DROP COLUMN IF EXISTS half_day_minutes")
