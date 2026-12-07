"""Optional department and employee targets for a branch geofence.

Revision ID: 024_geofence_targets
Revises: 023_branch_weekly_off
Create Date: 2026-12-07
"""

from alembic import op

revision = "024_geofence_targets"
down_revision = "023_branch_weekly_off"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.execute("ALTER TABLE branches ADD COLUMN IF NOT EXISTS geofence_department_ids jsonb")
    op.execute("ALTER TABLE branches ADD COLUMN IF NOT EXISTS geofence_employee_ids jsonb")


def downgrade() -> None:
    op.execute("ALTER TABLE branches DROP COLUMN IF EXISTS geofence_employee_ids")
    op.execute("ALTER TABLE branches DROP COLUMN IF EXISTS geofence_department_ids")
