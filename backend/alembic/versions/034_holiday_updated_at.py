"""Record when a holiday last changed so a stored muster file can go stale.

A removed holiday stays in the table with deleted_at set. The branch-date
uniqueness applies only to holidays that are still on the calendar, so the
same date can be added again. Existing rows get an old timestamp; the next
edit, move, or removal stamps the real time.

Revision ID: 034_holiday_updated_at
Revises: 033_muster_export_jobs
Create Date: 2026-12-15
"""

from alembic import op

revision = "034_holiday_updated_at"
down_revision = "033_muster_export_jobs"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.execute(
        "ALTER TABLE holidays ADD COLUMN IF NOT EXISTS updated_at timestamptz "
        "NOT NULL DEFAULT TIMESTAMPTZ '1970-01-01 00:00:00+00'"
    )
    op.execute("ALTER TABLE holidays ALTER COLUMN updated_at SET DEFAULT now()")
    op.execute("ALTER TABLE holidays ADD COLUMN IF NOT EXISTS deleted_at timestamptz")
    op.execute("ALTER TABLE holidays DROP CONSTRAINT IF EXISTS uq_holidays_branch_date")
    op.execute(
        "CREATE UNIQUE INDEX IF NOT EXISTS uq_holidays_branch_date "
        "ON holidays (tenant_id, branch_id, calendar_date) "
        "WHERE deleted_at IS NULL"
    )


def downgrade() -> None:
    op.execute("DROP INDEX IF EXISTS uq_holidays_branch_date")
    op.execute("DELETE FROM holidays WHERE deleted_at IS NOT NULL")
    op.execute(
        "ALTER TABLE holidays ADD CONSTRAINT uq_holidays_branch_date "
        "UNIQUE (tenant_id, branch_id, calendar_date)"
    )
    op.execute("ALTER TABLE holidays DROP COLUMN IF EXISTS deleted_at")
    op.execute("ALTER TABLE holidays DROP COLUMN IF EXISTS updated_at")
