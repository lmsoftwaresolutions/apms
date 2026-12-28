"""Add employee_policy_assignments and policy_versions for effective-dated policies.

Revision ID: 039_policy_effective_dates
Revises: 038_wfh_weekly_quota
Create Date: 2026-12-28
"""

from alembic import op
import sqlalchemy as sa
from sqlalchemy.dialects import postgresql

revision = "039_policy_effective_dates"
down_revision = "038_wfh_weekly_quota"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.create_table(
        "employee_policy_assignments",
        sa.Column("id", postgresql.UUID(as_uuid=True), primary_key=True),
        sa.Column("tenant_id", postgresql.UUID(as_uuid=True), sa.ForeignKey("tenants.id"), nullable=False),
        sa.Column("employee_id", postgresql.UUID(as_uuid=True), nullable=False),
        sa.Column("policy_id", postgresql.UUID(as_uuid=True), nullable=False),
        sa.Column("effective_from", sa.Date(), nullable=False),
        sa.Column("effective_to", sa.Date(), nullable=True),
        sa.Column("assigned_by_user_id", postgresql.UUID(as_uuid=True), nullable=True),
        sa.Column("reason", sa.Text(), nullable=True),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("updated_at", sa.DateTime(timezone=True), nullable=False),
        sa.UniqueConstraint("tenant_id", "id", name="uq_emp_policy_assign_tenant_id"),
        sa.CheckConstraint(
            "effective_to IS NULL OR effective_to >= effective_from",
            name="ck_emp_policy_assign_date_range",
        ),
        sa.ForeignKeyConstraint(
            ["tenant_id", "employee_id"],
            ["employees.tenant_id", "employees.id"],
            name="fk_emp_policy_assign_employee",
            ondelete="CASCADE",
        ),
        sa.ForeignKeyConstraint(
            ["tenant_id", "policy_id"],
            ["policy_master.tenant_id", "policy_master.id"],
            name="fk_emp_policy_assign_policy",
            ondelete="RESTRICT",
        ),
    )
    op.create_index(
        "ix_emp_policy_assign_lookup",
        "employee_policy_assignments",
        ["tenant_id", "employee_id", sa.text("effective_from DESC")],
    )

    op.create_table(
        "policy_versions",
        sa.Column("id", postgresql.UUID(as_uuid=True), primary_key=True),
        sa.Column("tenant_id", postgresql.UUID(as_uuid=True), sa.ForeignKey("tenants.id"), nullable=False),
        sa.Column("policy_id", postgresql.UUID(as_uuid=True), nullable=False),
        sa.Column("version_number", sa.Integer(), nullable=False),
        sa.Column("effective_from", sa.Date(), nullable=False),
        sa.Column("effective_to", sa.Date(), nullable=True),
        # Grace & Allowances (Minutes)
        sa.Column("late_arrival_allow_minutes", sa.Integer(), nullable=False, server_default="0"),
        sa.Column("early_departure_allow_minutes", sa.Integer(), nullable=False, server_default="0"),
        sa.Column("early_arrival_ignore_minutes", sa.Integer(), nullable=False, server_default="0"),
        sa.Column("late_departure_ignore_minutes", sa.Integer(), nullable=False, server_default="0"),
        sa.Column("half_day_late_cutoff_minutes", sa.Integer(), nullable=True),
        sa.Column("absent_late_cutoff_minutes", sa.Integer(), nullable=True),
        # Overtime Controls
        sa.Column("ot_minimum_minutes", sa.Integer(), nullable=False, server_default="30"),
        sa.Column("ot_multiplier", sa.Numeric(3, 2), nullable=True),
        sa.Column("extra_hours_amount", sa.Numeric(12, 2), nullable=True),
        sa.Column("extra_hours_amount_unit", sa.String(10), nullable=True),
        sa.Column("max_ot_minutes_per_day", sa.Integer(), nullable=True),
        # Punch Rules
        sa.Column("in_out_rule", sa.String(30), nullable=False, server_default="FIRST_IN_LAST_OUT"),
        # Work Modes & Mode-Gated Controls
        sa.Column("allow_wfh", sa.Boolean(), nullable=False, server_default=sa.text("false")),
        sa.Column("wfh_auto_approval_enabled", sa.Boolean(), nullable=False, server_default=sa.text("false")),
        sa.Column("wfh_weekly_auto_quota", sa.Integer(), nullable=True),
        sa.Column("wfh_monthly_auto_quota", sa.Integer(), nullable=True),
        sa.Column("wfh_week_start_day", sa.String(12), nullable=False, server_default="MONDAY"),
        sa.Column("wfh_require_location", sa.Boolean(), nullable=False, server_default=sa.text("false")),
        sa.Column("allow_overtime", sa.Boolean(), nullable=False, server_default=sa.text("true")),
        sa.Column("overtime_auto_approval_enabled", sa.Boolean(), nullable=False, server_default=sa.text("false")),
        sa.Column("allow_wfh_overtime", sa.Boolean(), nullable=False, server_default=sa.text("false")),
        sa.Column("wfh_ot_requires_approval", sa.Boolean(), nullable=False, server_default=sa.text("true")),
        sa.Column("ot_approval_mode", sa.String(30), nullable=False, server_default="ALWAYS_REQUIRE_APPROVAL"),
        sa.Column("ot_auto_approve_threshold_minutes", sa.Integer(), nullable=True),
        sa.Column("quarterly_ot_cap_minutes", sa.Integer(), nullable=True),
        sa.Column("comp_off_minutes_per_day", sa.Integer(), nullable=True),
        sa.Column("max_free_lates_per_month", sa.Integer(), nullable=False, server_default="3"),
        sa.Column("late_penalty_action", sa.String(30), nullable=False, server_default="WARNING"),
        sa.Column("late_penalty_leave_type_id", postgresql.UUID(as_uuid=True), nullable=True),
        sa.Column("change_reason", sa.Text(), nullable=True),
        sa.Column("created_by_user_id", postgresql.UUID(as_uuid=True), nullable=True),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
        sa.UniqueConstraint("tenant_id", "id", name="uq_policy_versions_tenant_id"),
        sa.UniqueConstraint("tenant_id", "policy_id", "version_number", name="uq_policy_versions_number"),
        sa.CheckConstraint(
            "effective_to IS NULL OR effective_to >= effective_from",
            name="ck_policy_versions_date_range",
        ),
        sa.ForeignKeyConstraint(
            ["tenant_id", "policy_id"],
            ["policy_master.tenant_id", "policy_master.id"],
            name="fk_policy_versions_policy",
            ondelete="CASCADE",
        ),
        sa.ForeignKeyConstraint(
            ["tenant_id", "late_penalty_leave_type_id"],
            ["leave_types.tenant_id", "leave_types.id"],
            name="fk_policy_versions_late_penalty_leave",
            ondelete="RESTRICT",
        ),
    )
    op.create_index(
        "ix_policy_versions_lookup",
        "policy_versions",
        ["tenant_id", "policy_id", sa.text("effective_from DESC")],
    )

    # Backfill v1 for every existing policy (epoch baseline so all historical dates resolve cleanly)
    op.execute(
        sa.text(
            """
            INSERT INTO policy_versions (
                id, tenant_id, policy_id, version_number, effective_from, effective_to,
                late_arrival_allow_minutes, early_departure_allow_minutes,
                early_arrival_ignore_minutes, late_departure_ignore_minutes,
                half_day_late_cutoff_minutes, absent_late_cutoff_minutes,
                ot_minimum_minutes, ot_multiplier, extra_hours_amount, extra_hours_amount_unit,
                max_ot_minutes_per_day, in_out_rule,
                allow_wfh, wfh_auto_approval_enabled, wfh_weekly_auto_quota, wfh_monthly_auto_quota,
                wfh_week_start_day, wfh_require_location,
                allow_overtime, overtime_auto_approval_enabled, allow_wfh_overtime,
                wfh_ot_requires_approval, ot_approval_mode, ot_auto_approve_threshold_minutes,
                quarterly_ot_cap_minutes, comp_off_minutes_per_day,
                max_free_lates_per_month, late_penalty_action, late_penalty_leave_type_id,
                change_reason, created_by_user_id, created_at
            )
            SELECT
                gen_random_uuid(), tenant_id, id, 1, DATE '2000-01-01', NULL,
                late_arrival_allow_minutes, early_departure_allow_minutes,
                early_arrival_ignore_minutes, late_departure_ignore_minutes,
                half_day_late_cutoff_minutes, absent_late_cutoff_minutes,
                ot_minimum_minutes, ot_multiplier, extra_hours_amount, extra_hours_amount_unit,
                max_ot_minutes_per_day, in_out_rule,
                allow_wfh, wfh_auto_approval_enabled, wfh_weekly_auto_quota, wfh_monthly_auto_quota,
                wfh_week_start_day, wfh_require_location,
                allow_overtime, overtime_auto_approval_enabled, allow_wfh_overtime,
                wfh_ot_requires_approval, ot_approval_mode, ot_auto_approve_threshold_minutes,
                quarterly_ot_cap_minutes, comp_off_minutes_per_day,
                max_free_lates_per_month, late_penalty_action, late_penalty_leave_type_id,
                'Initial version backfilled from policy_master', NULL, created_at
            FROM policy_master
            """
        )
    )

    # Backfill open-ended policy assignment for every employee with a linked policy_id
    op.execute(
        sa.text(
            """
            INSERT INTO employee_policy_assignments (
                id, tenant_id, employee_id, policy_id, effective_from, effective_to,
                assigned_by_user_id, reason, created_at, updated_at
            )
            SELECT
                gen_random_uuid(), tenant_id, id, policy_id,
                COALESCE(date_of_joining, created_at::date), NULL,
                NULL, 'Initial assignment backfilled from employees.policy_id',
                created_at, updated_at
            FROM employees
            WHERE policy_id IS NOT NULL
            """
        )
    )

    # Enable tenant RLS and grant access to apms_app (runtime role)
    for table_name in ("employee_policy_assignments", "policy_versions"):
        op.execute(f"ALTER TABLE {table_name} ENABLE ROW LEVEL SECURITY")
        op.execute(f"ALTER TABLE {table_name} FORCE ROW LEVEL SECURITY")
        op.execute(
            f"""
            CREATE POLICY tenant_isolation_{table_name} ON {table_name}
            FOR ALL
            USING (
              tenant_id = CASE
                WHEN current_setting('app.current_tenant_id', true) ~ '^[0-9a-fA-F-]{{36}}$'
                THEN current_setting('app.current_tenant_id', true)::uuid
                ELSE NULL
              END
            )
            WITH CHECK (
              tenant_id = CASE
                WHEN current_setting('app.current_tenant_id', true) ~ '^[0-9a-fA-F-]{{36}}$'
                THEN current_setting('app.current_tenant_id', true)::uuid
                ELSE NULL
              END
            )
            """
        )
        op.execute(f"GRANT SELECT, INSERT, UPDATE, DELETE ON {table_name} TO apms_app")


def downgrade() -> None:
    op.drop_index("ix_policy_versions_lookup", table_name="policy_versions")
    op.drop_table("policy_versions")
    op.drop_index("ix_emp_policy_assign_lookup", table_name="employee_policy_assignments")
    op.drop_table("employee_policy_assignments")

