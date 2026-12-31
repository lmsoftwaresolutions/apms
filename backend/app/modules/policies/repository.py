from datetime import date
from uuid import UUID

from sqlalchemy import func, or_, select
from sqlalchemy.ext.asyncio import AsyncSession

from app.models.employee import Employee
from app.models.policy import (
    EmployeePolicyAssignment,
    PolicyMaster,
    PolicyScopeOverride,
    PolicyVersion,
)


async def insert_policy(session: AsyncSession, row: PolicyMaster) -> PolicyMaster:
    session.add(row)
    await session.flush()
    return row


async def list_policies(
    session: AsyncSession,
    tenant_id: UUID,
    is_active: bool | None = None,
) -> list[PolicyMaster]:
    stmt = select(PolicyMaster).where(PolicyMaster.tenant_id == tenant_id)
    if is_active is not None:
        stmt = stmt.where(PolicyMaster.is_active == is_active)
    stmt = stmt.order_by(PolicyMaster.code)
    return list((await session.scalars(stmt)).all())


async def get_policy(session: AsyncSession, tenant_id: UUID, policy_id: UUID) -> PolicyMaster | None:
    stmt = select(PolicyMaster).where(PolicyMaster.tenant_id == tenant_id, PolicyMaster.id == policy_id)
    return await session.scalar(stmt)


async def get_policy_by_code(session: AsyncSession, tenant_id: UUID, code: str) -> PolicyMaster | None:
    stmt = select(PolicyMaster).where(PolicyMaster.tenant_id == tenant_id, PolicyMaster.code == code)
    return await session.scalar(stmt)


async def count_employees_using_policy(session: AsyncSession, tenant_id: UUID, policy_id: UUID) -> int:
    stmt = select(func.count(Employee.id)).where(
        Employee.tenant_id == tenant_id,
        Employee.policy_id == policy_id,
    )
    result = await session.scalar(stmt)
    return result or 0


async def count_policy_assignment_history(
    session: AsyncSession, tenant_id: UUID, policy_id: UUID
) -> int:
    stmt = select(func.count(EmployeePolicyAssignment.id)).where(
        EmployeePolicyAssignment.tenant_id == tenant_id,
        EmployeePolicyAssignment.policy_id == policy_id,
    )
    result = await session.scalar(stmt)
    return result or 0


async def count_overrides_using_policy(
    session: AsyncSession, tenant_id: UUID, policy_id: UUID
) -> int:
    stmt = select(func.count(PolicyScopeOverride.id)).where(
        PolicyScopeOverride.tenant_id == tenant_id,
        PolicyScopeOverride.policy_id == policy_id,
    )
    result = await session.scalar(stmt)
    return result or 0


async def list_policy_ids_with_history(session: AsyncSession, tenant_id: UUID) -> set[UUID]:
    emp_stmt = select(Employee.policy_id).where(
        Employee.tenant_id == tenant_id,
        Employee.policy_id.is_not(None),
    )
    hist_stmt = select(EmployeePolicyAssignment.policy_id).where(
        EmployeePolicyAssignment.tenant_id == tenant_id,
    )
    emp_ids = set((await session.scalars(emp_stmt)).all())
    hist_ids = set((await session.scalars(hist_stmt)).all())
    return {pid for pid in (emp_ids | hist_ids) if pid is not None}


async def insert_override(session: AsyncSession, row: PolicyScopeOverride) -> PolicyScopeOverride:
    session.add(row)
    await session.flush()
    return row


async def get_override(
    session: AsyncSession, tenant_id: UUID, override_id: UUID
) -> PolicyScopeOverride | None:
    stmt = select(PolicyScopeOverride).where(
        PolicyScopeOverride.tenant_id == tenant_id, PolicyScopeOverride.id == override_id
    )
    return await session.scalar(stmt)


async def get_override_by_scope(
    session: AsyncSession,
    tenant_id: UUID,
    scope_type: str,
    scope_id: UUID,
) -> PolicyScopeOverride | None:
    stmt = select(PolicyScopeOverride).where(
        PolicyScopeOverride.tenant_id == tenant_id,
        PolicyScopeOverride.scope_type == scope_type,
        PolicyScopeOverride.scope_id == scope_id,
    )
    return await session.scalar(stmt)


async def list_overrides(
    session: AsyncSession,
    tenant_id: UUID,
    scope_type: str | None = None,
    scope_id: UUID | None = None,
) -> list[PolicyScopeOverride]:
    stmt = select(PolicyScopeOverride).where(PolicyScopeOverride.tenant_id == tenant_id)
    if scope_type:
        stmt = stmt.where(PolicyScopeOverride.scope_type == scope_type)
    if scope_id:
        stmt = stmt.where(PolicyScopeOverride.scope_id == scope_id)
    stmt = stmt.order_by(PolicyScopeOverride.created_at.desc())
    return list((await session.scalars(stmt)).all())


async def delete_override(session: AsyncSession, row: PolicyScopeOverride) -> None:
    await session.delete(row)
    await session.flush()


async def get_policy_assignment_for_date(
    session: AsyncSession,
    tenant_id: UUID,
    employee_id: UUID,
    as_of_date: date,
) -> EmployeePolicyAssignment | None:
    stmt = (
        select(EmployeePolicyAssignment)
        .where(
            EmployeePolicyAssignment.tenant_id == tenant_id,
            EmployeePolicyAssignment.employee_id == employee_id,
            EmployeePolicyAssignment.effective_from <= as_of_date,
            or_(
                EmployeePolicyAssignment.effective_to.is_(None),
                EmployeePolicyAssignment.effective_to >= as_of_date,
            ),
        )
        .order_by(
            EmployeePolicyAssignment.effective_from.desc(),
            EmployeePolicyAssignment.created_at.desc(),
        )
        .limit(1)
    )
    return await session.scalar(stmt)


async def list_policy_assignments(
    session: AsyncSession,
    tenant_id: UUID,
    employee_id: UUID,
    *,
    for_update: bool = False,
) -> list[EmployeePolicyAssignment]:
    stmt = (
        select(EmployeePolicyAssignment)
        .where(
            EmployeePolicyAssignment.tenant_id == tenant_id,
            EmployeePolicyAssignment.employee_id == employee_id,
        )
        .order_by(
            EmployeePolicyAssignment.effective_from.asc(),
            EmployeePolicyAssignment.created_at.asc(),
        )
    )
    if for_update:
        stmt = stmt.with_for_update()
    return list((await session.scalars(stmt)).all())


async def get_policy_version_for_date(
    session: AsyncSession,
    tenant_id: UUID,
    policy_id: UUID,
    as_of_date: date,
) -> PolicyVersion | None:
    stmt = (
        select(PolicyVersion)
        .where(
            PolicyVersion.tenant_id == tenant_id,
            PolicyVersion.policy_id == policy_id,
            PolicyVersion.effective_from <= as_of_date,
            or_(
                PolicyVersion.effective_to.is_(None),
                PolicyVersion.effective_to >= as_of_date,
            ),
        )
        .order_by(
            PolicyVersion.effective_from.desc(),
            PolicyVersion.version_number.desc(),
        )
        .limit(1)
    )
    return await session.scalar(stmt)


async def list_policy_versions(
    session: AsyncSession,
    tenant_id: UUID,
    policy_id: UUID,
    *,
    for_update: bool = False,
) -> list[PolicyVersion]:
    stmt = (
        select(PolicyVersion)
        .where(
            PolicyVersion.tenant_id == tenant_id,
            PolicyVersion.policy_id == policy_id,
        )
        .order_by(
            PolicyVersion.effective_from.asc(),
            PolicyVersion.version_number.asc(),
        )
    )
    if for_update:
        stmt = stmt.with_for_update()
    return list((await session.scalars(stmt)).all())
