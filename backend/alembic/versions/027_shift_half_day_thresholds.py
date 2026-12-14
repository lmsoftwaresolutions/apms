"""Add an optional half-day minute field on the shift template.

Policy full-day and half-day hours stay on the policy. A day with no policy
uses 100 percent and 50 percent of the scheduled minutes.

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


def downgrade() -> None:
    op.execute("ALTER TABLE shift_templates DROP COLUMN IF EXISTS half_day_minutes")
