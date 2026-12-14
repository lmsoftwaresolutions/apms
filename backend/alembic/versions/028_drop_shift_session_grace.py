"""Drop shift-session grace columns; Policy owns grace (Option A).

late_arrival_allow_minutes and early_departure_allow_minutes now live on the
linked attendance policy and suppress per-session late and early-exit
minutes. They do not change the day's present bar. The shift template no longer
stores per-session grace.

Revision ID: 028_drop_shift_session_grace
Revises: 027_shift_half_day_thresholds
Create Date: 2026-12-11
"""

from alembic import op

revision = "028_drop_shift_session_grace"
down_revision = "027_shift_half_day_thresholds"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.execute("ALTER TABLE shift_sessions DROP COLUMN IF EXISTS grace_period_late_minutes")
    op.execute("ALTER TABLE shift_sessions DROP COLUMN IF EXISTS grace_period_early_minutes")


def downgrade() -> None:
    op.execute(
        "ALTER TABLE shift_sessions ADD COLUMN grace_period_late_minutes integer NOT NULL DEFAULT 15"
    )
    op.execute(
        "ALTER TABLE shift_sessions ADD COLUMN grace_period_early_minutes integer NOT NULL DEFAULT 15"
    )
