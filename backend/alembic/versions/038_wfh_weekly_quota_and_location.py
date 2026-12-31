"""Add WFH weekly quota, week start day, location requirement, and set allow_wfh default false.

Revision ID: 038_wfh_weekly_quota
Revises: 037_roster_publish_fields
Create Date: 2026-12-26
"""

from alembic import op
import sqlalchemy as sa

revision = "038_wfh_weekly_quota"
down_revision = "037_roster_publish_fields"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.alter_column(
        "policy_master",
        "allow_wfh",
        existing_type=sa.Boolean(),
        server_default=sa.text("false"),
        existing_nullable=False,
    )
    op.add_column(
        "policy_master",
        sa.Column("wfh_weekly_auto_quota", sa.Integer(), nullable=True),
    )
    op.add_column(
        "policy_master",
        sa.Column("wfh_week_start_day", sa.String(12), server_default="MONDAY", nullable=False),
    )
    op.add_column(
        "policy_master",
        sa.Column("wfh_require_location", sa.Boolean(), server_default=sa.text("false"), nullable=False),
    )

    op.add_column(
        "policy_scope_overrides",
        sa.Column("wfh_auto_approval_enabled", sa.Boolean(), nullable=True),
    )
    op.add_column(
        "policy_scope_overrides",
        sa.Column("wfh_weekly_quota", sa.Integer(), nullable=True),
    )
    op.add_column(
        "policy_scope_overrides",
        sa.Column("wfh_weekly_quota_mode", sa.String(20), server_default="ABSOLUTE", nullable=False),
    )
    op.add_column(
        "policy_scope_overrides",
        sa.Column("wfh_require_location", sa.Boolean(), nullable=True),
    )


def downgrade() -> None:
    op.drop_column("policy_scope_overrides", "wfh_require_location")
    op.drop_column("policy_scope_overrides", "wfh_weekly_quota_mode")
    op.drop_column("policy_scope_overrides", "wfh_weekly_quota")
    op.drop_column("policy_scope_overrides", "wfh_auto_approval_enabled")

    op.drop_column("policy_master", "wfh_require_location")
    op.drop_column("policy_master", "wfh_week_start_day")
    op.drop_column("policy_master", "wfh_weekly_auto_quota")
    op.alter_column(
        "policy_master",
        "allow_wfh",
        existing_type=sa.Boolean(),
        server_default=sa.text("true"),
        existing_nullable=False,
    )

