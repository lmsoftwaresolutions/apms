"""Allow the SANDWICH source on leave transactions.

The leave_transactions.source check constraint only admitted LATE_PENALTY, but the
sandwich-gap ledger posts rows with source='SANDWICH' (and muster reads them back by
that source). Widen the constraint so the sandwich feature can persist.
"""

from alembic import op

revision = "031_leave_txn_sandwich_source"
down_revision = "030_policy_soft_delete"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.execute(
        "ALTER TABLE leave_transactions DROP CONSTRAINT IF EXISTS ck_leave_txn_source"
    )
    op.execute(
        "ALTER TABLE leave_transactions "
        "ADD CONSTRAINT ck_leave_txn_source "
        "CHECK (source IS NULL OR source IN ('LATE_PENALTY', 'SANDWICH'))"
    )


def downgrade() -> None:
    op.execute(
        "ALTER TABLE leave_transactions DROP CONSTRAINT IF EXISTS ck_leave_txn_source"
    )
    op.execute(
        "ALTER TABLE leave_transactions "
        "ADD CONSTRAINT ck_leave_txn_source "
        "CHECK (source IS NULL OR source IN ('LATE_PENALTY'))"
    )
