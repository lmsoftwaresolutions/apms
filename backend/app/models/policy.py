from datetime import date, datetime
from decimal import Decimal
from uuid import UUID

from sqlalchemy import (
    Boolean,
    CheckConstraint,
    Date,
    DateTime,
    ForeignKey,
    ForeignKeyConstraint,
    Index,
    Integer,
    Numeric,
    String,
    Text,
    UniqueConstraint,
    desc,
)
from sqlalchemy.orm import Mapped, mapped_column, relationship

from app.models.base import Base


class PolicyMaster(Base):
    __tablename__ = "policy_master"
    __table_args__ = (
        UniqueConstraint("tenant_id", "id", name="uq_policy_master_tenant_id"),
        UniqueConstraint("tenant_id", "code", name="uq_policy_master_tenant_code"),
        ForeignKeyConstraint(
            ["tenant_id", "late_penalty_leave_type_id"],
            ["leave_types.tenant_id", "leave_types.id"],
            name="fk_policy_late_penalty_leave",
            ondelete="RESTRICT",
        ),
    )

    id: Mapped[UUID] = mapped_column(primary_key=True)
    tenant_id: Mapped[UUID] = mapped_column(ForeignKey("tenants.id"))
    code: Mapped[str] = mapped_column(String(30))
    name: Mapped[str] = mapped_column(String(120))
    description: Mapped[str | None] = mapped_column(Text, default=None)
    is_active: Mapped[bool] = mapped_column(Boolean, default=True)
    deleted_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), default=None)

    # Grace & Allowances (Minutes)
    late_arrival_allow_minutes: Mapped[int] = mapped_column(Integer, default=0)
    early_departure_allow_minutes: Mapped[int] = mapped_column(Integer, default=0)
    early_arrival_ignore_minutes: Mapped[int] = mapped_column(Integer, default=0)
    late_departure_ignore_minutes: Mapped[int] = mapped_column(Integer, default=0)
    half_day_late_cutoff_minutes: Mapped[int | None] = mapped_column(Integer, default=None)
    absent_late_cutoff_minutes: Mapped[int | None] = mapped_column(Integer, default=None)

    # Overtime Controls
    ot_minimum_minutes: Mapped[int] = mapped_column(Integer, default=30)
    ot_multiplier: Mapped[Decimal | None] = mapped_column(Numeric(3, 2), default=None)
    extra_hours_amount: Mapped[Decimal | None] = mapped_column(Numeric(12, 2), default=None)
    extra_hours_amount_unit: Mapped[str | None] = mapped_column(String(10), default=None)
    max_ot_minutes_per_day: Mapped[int | None] = mapped_column(Integer, default=None)

    # Punch Rules
    in_out_rule: Mapped[str] = mapped_column(String(30), default="FIRST_IN_LAST_OUT")

    # Work Modes & Mode-Gated Controls
    allow_wfh: Mapped[bool] = mapped_column(Boolean, default=False)
    wfh_auto_approval_enabled: Mapped[bool] = mapped_column(Boolean, default=False)
    wfh_weekly_auto_quota: Mapped[int | None] = mapped_column(Integer, default=None)
    wfh_monthly_auto_quota: Mapped[int | None] = mapped_column(Integer, default=None)
    wfh_week_start_day: Mapped[str] = mapped_column(String(12), default="MONDAY")
    wfh_require_location: Mapped[bool] = mapped_column(Boolean, default=False)
    allow_overtime: Mapped[bool] = mapped_column(Boolean, default=True)
    overtime_auto_approval_enabled: Mapped[bool] = mapped_column(Boolean, default=False)
    allow_wfh_overtime: Mapped[bool] = mapped_column(Boolean, default=False)
    wfh_ot_requires_approval: Mapped[bool] = mapped_column(Boolean, default=True)
    ot_approval_mode: Mapped[str] = mapped_column(String(30), default="ALWAYS_REQUIRE_APPROVAL")
    ot_auto_approve_threshold_minutes: Mapped[int | None] = mapped_column(Integer, default=None)
    quarterly_ot_cap_minutes: Mapped[int | None] = mapped_column(Integer, default=None)
    comp_off_minutes_per_day: Mapped[int | None] = mapped_column(Integer, default=None)
    max_free_lates_per_month: Mapped[int] = mapped_column(Integer, default=3)
    late_penalty_action: Mapped[str] = mapped_column(String(30), default="WARNING")
    late_penalty_leave_type_id: Mapped[UUID | None] = mapped_column(default=None)

    created_at: Mapped[datetime]
    updated_at: Mapped[datetime]

    scope_overrides: Mapped[list["PolicyScopeOverride"]] = relationship(
        back_populates="policy",
    )


class PolicyScopeOverride(Base):
    __tablename__ = "policy_scope_overrides"
    __table_args__ = (
        UniqueConstraint("tenant_id", "id", name="uq_policy_scope_overrides_tenant_id"),
        UniqueConstraint("tenant_id", "scope_type", "scope_id", name="uq_policy_scope_tenant_type_id"),
        ForeignKeyConstraint(
            ["tenant_id", "policy_id"],
            ["policy_master.tenant_id", "policy_master.id"],
            name="fk_policy_scope_policy",
            ondelete="RESTRICT",
        ),
    )

    id: Mapped[UUID] = mapped_column(primary_key=True)
    tenant_id: Mapped[UUID] = mapped_column(ForeignKey("tenants.id"))
    policy_id: Mapped[UUID | None] = mapped_column(default=None)
    scope_type: Mapped[str] = mapped_column(String(20))  # 'EMPLOYEE', 'DEPARTMENT', 'DESIGNATION'
    scope_id: Mapped[UUID]
    allow_wfh: Mapped[bool | None] = mapped_column(Boolean, default=None)
    wfh_auto_approval_enabled: Mapped[bool | None] = mapped_column(Boolean, default=None)
    wfh_weekly_quota: Mapped[int | None] = mapped_column(Integer, default=None)
    wfh_weekly_quota_mode: Mapped[str] = mapped_column(String(20), default="ABSOLUTE")
    wfh_monthly_quota: Mapped[int | None] = mapped_column(Integer, default=None)
    wfh_quota_mode: Mapped[str] = mapped_column(String(20), default="ABSOLUTE")  # 'ABSOLUTE', 'ADDITIVE'
    wfh_require_location: Mapped[bool | None] = mapped_column(Boolean, default=None)
    allow_overtime: Mapped[bool | None] = mapped_column(Boolean, default=None)
    ot_approval_mode: Mapped[str | None] = mapped_column(String(30), default=None)
    allow_wfh_overtime: Mapped[bool | None] = mapped_column(Boolean, default=None)
    wfh_ot_requires_approval: Mapped[bool | None] = mapped_column(Boolean, default=None)
    is_active: Mapped[bool] = mapped_column(Boolean, default=True)
    created_at: Mapped[datetime]
    updated_at: Mapped[datetime]

    policy: Mapped["PolicyMaster | None"] = relationship(back_populates="scope_overrides")


class EmployeePolicyAssignment(Base):
    __tablename__ = "employee_policy_assignments"
    __table_args__ = (
        UniqueConstraint("tenant_id", "id", name="uq_emp_policy_assign_tenant_id"),
        CheckConstraint(
            "effective_to IS NULL OR effective_to >= effective_from",
            name="ck_emp_policy_assign_date_range",
        ),
        ForeignKeyConstraint(
            ["tenant_id", "employee_id"],
            ["employees.tenant_id", "employees.id"],
            name="fk_emp_policy_assign_employee",
            ondelete="CASCADE",
        ),
        ForeignKeyConstraint(
            ["tenant_id", "policy_id"],
            ["policy_master.tenant_id", "policy_master.id"],
            name="fk_emp_policy_assign_policy",
            ondelete="RESTRICT",
        ),
        Index(
            "ix_emp_policy_assign_lookup",
            "tenant_id",
            "employee_id",
            desc("effective_from"),
        ),
    )

    id: Mapped[UUID] = mapped_column(primary_key=True)
    tenant_id: Mapped[UUID] = mapped_column(ForeignKey("tenants.id"))
    employee_id: Mapped[UUID]
    policy_id: Mapped[UUID]
    effective_from: Mapped[date] = mapped_column(Date)
    effective_to: Mapped[date | None] = mapped_column(Date, default=None)
    assigned_by_user_id: Mapped[UUID | None] = mapped_column(default=None)
    reason: Mapped[str | None] = mapped_column(Text, default=None)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True))
    updated_at: Mapped[datetime] = mapped_column(DateTime(timezone=True))


class PolicyVersion(Base):
    __tablename__ = "policy_versions"
    __table_args__ = (
        UniqueConstraint("tenant_id", "id", name="uq_policy_versions_tenant_id"),
        UniqueConstraint("tenant_id", "policy_id", "version_number", name="uq_policy_versions_number"),
        CheckConstraint(
            "effective_to IS NULL OR effective_to >= effective_from",
            name="ck_policy_versions_date_range",
        ),
        ForeignKeyConstraint(
            ["tenant_id", "policy_id"],
            ["policy_master.tenant_id", "policy_master.id"],
            name="fk_policy_versions_policy",
            ondelete="CASCADE",
        ),
        ForeignKeyConstraint(
            ["tenant_id", "late_penalty_leave_type_id"],
            ["leave_types.tenant_id", "leave_types.id"],
            name="fk_policy_versions_late_penalty_leave",
            ondelete="RESTRICT",
        ),
        Index(
            "ix_policy_versions_lookup",
            "tenant_id",
            "policy_id",
            desc("effective_from"),
        ),
    )

    id: Mapped[UUID] = mapped_column(primary_key=True)
    tenant_id: Mapped[UUID] = mapped_column(ForeignKey("tenants.id"))
    policy_id: Mapped[UUID]
    version_number: Mapped[int] = mapped_column(Integer)
    effective_from: Mapped[date] = mapped_column(Date)
    effective_to: Mapped[date | None] = mapped_column(Date, default=None)

    # Grace & Allowances (Minutes)
    late_arrival_allow_minutes: Mapped[int] = mapped_column(Integer, default=0)
    early_departure_allow_minutes: Mapped[int] = mapped_column(Integer, default=0)
    early_arrival_ignore_minutes: Mapped[int] = mapped_column(Integer, default=0)
    late_departure_ignore_minutes: Mapped[int] = mapped_column(Integer, default=0)
    half_day_late_cutoff_minutes: Mapped[int | None] = mapped_column(Integer, default=None)
    absent_late_cutoff_minutes: Mapped[int | None] = mapped_column(Integer, default=None)

    # Overtime Controls
    ot_minimum_minutes: Mapped[int] = mapped_column(Integer, default=30)
    ot_multiplier: Mapped[Decimal | None] = mapped_column(Numeric(3, 2), default=None)
    extra_hours_amount: Mapped[Decimal | None] = mapped_column(Numeric(12, 2), default=None)
    extra_hours_amount_unit: Mapped[str | None] = mapped_column(String(10), default=None)
    max_ot_minutes_per_day: Mapped[int | None] = mapped_column(Integer, default=None)

    # Punch Rules
    in_out_rule: Mapped[str] = mapped_column(String(30), default="FIRST_IN_LAST_OUT")

    # Work Modes & Mode-Gated Controls
    allow_wfh: Mapped[bool] = mapped_column(Boolean, default=False)
    wfh_auto_approval_enabled: Mapped[bool] = mapped_column(Boolean, default=False)
    wfh_weekly_auto_quota: Mapped[int | None] = mapped_column(Integer, default=None)
    wfh_monthly_auto_quota: Mapped[int | None] = mapped_column(Integer, default=None)
    wfh_week_start_day: Mapped[str] = mapped_column(String(12), default="MONDAY")
    wfh_require_location: Mapped[bool] = mapped_column(Boolean, default=False)
    allow_overtime: Mapped[bool] = mapped_column(Boolean, default=True)
    overtime_auto_approval_enabled: Mapped[bool] = mapped_column(Boolean, default=False)
    allow_wfh_overtime: Mapped[bool] = mapped_column(Boolean, default=False)
    wfh_ot_requires_approval: Mapped[bool] = mapped_column(Boolean, default=True)
    ot_approval_mode: Mapped[str] = mapped_column(String(30), default="ALWAYS_REQUIRE_APPROVAL")
    ot_auto_approve_threshold_minutes: Mapped[int | None] = mapped_column(Integer, default=None)
    quarterly_ot_cap_minutes: Mapped[int | None] = mapped_column(Integer, default=None)
    comp_off_minutes_per_day: Mapped[int | None] = mapped_column(Integer, default=None)
    max_free_lates_per_month: Mapped[int] = mapped_column(Integer, default=3)
    late_penalty_action: Mapped[str] = mapped_column(String(30), default="WARNING")
    late_penalty_leave_type_id: Mapped[UUID | None] = mapped_column(default=None)

    change_reason: Mapped[str | None] = mapped_column(Text, default=None)
    created_by_user_id: Mapped[UUID | None] = mapped_column(default=None)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True))
