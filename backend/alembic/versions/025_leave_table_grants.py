"""Grant UPDATE on holidays and DELETE on leave_types to apms_app.

Revision ID: 025_leave_table_grants
Revises: 024_geofence_targets
Create Date: 2026-12-07
"""

from alembic import op

revision = "025_leave_table_grants"
down_revision = "024_geofence_targets"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.execute("GRANT UPDATE ON holidays TO apms_app")
    op.execute("GRANT DELETE ON leave_types TO apms_app")


def downgrade() -> None:
    op.execute("REVOKE DELETE ON leave_types FROM apms_app")
    op.execute("REVOKE UPDATE ON holidays FROM apms_app")

