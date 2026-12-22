"""Add draft/publish fields to dated shift instances.

Revision ID: 037_roster_publish_fields
Revises: 036_remove_policy_day_minutes
Create Date: 2026-12-16
"""

from typing import Sequence, Union

from alembic import op
import sqlalchemy as sa
from sqlalchemy.dialects import postgresql

revision = "037_roster_publish_fields"
down_revision = "036_remove_policy_day_minutes"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.add_column(
        "dated_shift_instances",
        sa.Column("is_published", sa.Boolean(), server_default="false", nullable=False),
    )
    op.add_column(
        "dated_shift_instances",
        sa.Column("published_at", sa.DateTime(timezone=True), nullable=True),
    )
    op.add_column(
        "dated_shift_instances",
        sa.Column(
            "published_by_user_id",
            postgresql.UUID(as_uuid=True),
            nullable=True,
        ),
    )
    # Backfill existing live schedules so they remain visible after the flag is introduced.
    op.execute("UPDATE dated_shift_instances SET is_published = true")
    op.create_foreign_key(
        "fk_dated_shift_published_by",
        "dated_shift_instances",
        "users",
        ["published_by_user_id"],
        ["id"],
        ondelete="SET NULL",
    )


def downgrade() -> None:
    op.drop_constraint("fk_dated_shift_published_by", "dated_shift_instances", type_="foreignkey")
    op.drop_column("dated_shift_instances", "published_by_user_id")
    op.drop_column("dated_shift_instances", "published_at")
    op.drop_column("dated_shift_instances", "is_published")
