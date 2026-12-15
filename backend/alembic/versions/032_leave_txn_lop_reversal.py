"""Allow an append-only reversal of a sandwich loss-of-pay row.

A sandwich debit is reversed by a new CREDIT. A sandwich LOP row does not
change the balance, so its reversal is a LOP_REVERSAL row with the same number
of days. leave_transactions stays insert-only for the application role.
"""

from alembic import op

revision = "032_leave_txn_lop_reversal"
down_revision = "031_leave_txn_sandwich_source"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.execute("ALTER TABLE leave_transactions DROP CONSTRAINT IF EXISTS ck_leave_txn_type")
    op.execute(
        "ALTER TABLE leave_transactions "
        "ADD CONSTRAINT ck_leave_txn_type "
        "CHECK (entry_type IN ('ACCRUAL', 'CREDIT', 'DEBIT', 'LAPSE', 'LOP', 'LOP_REVERSAL'))"
    )


def downgrade() -> None:
    op.execute("ALTER TABLE leave_transactions DROP CONSTRAINT IF EXISTS ck_leave_txn_type")
    op.execute(
        "ALTER TABLE leave_transactions "
        "ADD CONSTRAINT ck_leave_txn_type "
        "CHECK (entry_type IN ('ACCRUAL', 'CREDIT', 'DEBIT', 'LAPSE', 'LOP'))"
    )
