"""Allow reversing system-derived sandwich ledger rows.

leave_transactions is append-only for user-sourced entries, but SANDWICH rows are
system-computed deductions that must be removable when a gap ceases to be sandwiched
(a bounding day flips ABSENT -> non-ABSENT). Grant DELETE to apms_app so the
reversal can persist (raw_envelope/punch_event remain append-only per invariant 2).
"""

from alembic import op

revision = "032_leave_txn_delete_grant"
down_revision = "031_leave_txn_sandwich_source"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.execute("GRANT DELETE ON leave_transactions TO apms_app")


def downgrade() -> None:
    op.execute("REVOKE DELETE ON leave_transactions FROM apms_app")
