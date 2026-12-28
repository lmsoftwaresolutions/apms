from datetime import UTC, date, datetime, timedelta
from uuid import uuid4

import pytest
from sqlalchemy import select

from app.core.database import MigrateSession, SessionLocal, set_tenant
from app.models.branch import Branch
from app.models.employee import Employee
from app.models.iam import Tenant
from app.modules.policies.repository import (
    get_policy_assignment_for_date,
    get_policy_version_for_date,
    list_policy_assignments,
    list_policy_versions,
)
from app.modules.policies.schemas import PolicyCreate, PolicyUpdate
from app.modules.policies.service import (
    assign_policy_with_effective_date,
    create_policy,
    update_policy,
)


@pytest.mark.asyncio
async def test_policy_versions_and_assignments_grants_and_rls() -> None:
    """Verify runtime apms_app grants and tenant RLS on policy_versions and employee_policy_assignments."""
    async with MigrateSession() as session:
        tenant_a = await session.scalar(select(Tenant).where(Tenant.subdomain == "northmill"))
        tenant_b = await session.scalar(select(Tenant).where(Tenant.subdomain == "southmill"))
        assert tenant_a and tenant_b, "Database must be seeded with northmill and southmill"
        branch = await session.scalar(select(Branch).where(Branch.tenant_id == tenant_a.id))
        assert branch is not None

    suffix = uuid4().hex[:6].upper()
    today = date.today()
    future = today + timedelta(days=10)

    # All operations below run under SessionLocal (runtime apms_app role) + RLS
    async with SessionLocal() as session:
        await set_tenant(session, tenant_a.id)
        policy_a = await create_policy(
            session,
            tenant_a.id,
            PolicyCreate(code=f"EFA_{suffix}", name="Effective A", ot_minimum_minutes=20),
        )
        policy_b = await create_policy(
            session,
            tenant_a.id,
            PolicyCreate(code=f"EFB_{suffix}", name="Effective B", ot_minimum_minutes=45),
        )
        emp = Employee(
            id=uuid4(),
            tenant_id=tenant_a.id,
            branch_id=branch.id,
            employee_code=f"EFEMP_{suffix}",
            full_name="Effective Date RLS Test",
            date_of_joining=date(2026, 1, 1),
            policy_id=policy_a.id,
            is_active=True,
            created_at=datetime.now(UTC),
            updated_at=datetime.now(UTC),
        )
        session.add(emp)
        await session.flush()

        # Assign initial policy A and future policy B
        await assign_policy_with_effective_date(
            session, tenant_a.id, emp, policy_a.id, effective_from=date(2026, 1, 1), reason="Initial"
        )
        await assign_policy_with_effective_date(
            session, tenant_a.id, emp, policy_b.id, effective_from=future, reason="Future switch"
        )

        # Edit policy_a rules from future date -> creates v2, closes v1 on future - 1
        await update_policy(
            session,
            tenant_a.id,
            policy_a.id,
            PolicyUpdate(ot_minimum_minutes=35, effective_from=future, change_reason="Raise OT min"),
        )

        assignments = await list_policy_assignments(session, tenant_a.id, emp.id)
        assert len(assignments) == 2
        assert assignments[0].effective_to == future - timedelta(days=1)
        assert assignments[1].policy_id == policy_b.id

        versions = await list_policy_versions(session, tenant_a.id, policy_a.id)
        assert len(versions) == 2
        assert versions[0].effective_to == future - timedelta(days=1)
        assert versions[1].ot_minimum_minutes == 35

        assert (await get_policy_assignment_for_date(session, tenant_a.id, emp.id, today)).policy_id == policy_a.id
        assert (await get_policy_assignment_for_date(session, tenant_a.id, emp.id, future)).policy_id == policy_b.id
        assert (await get_policy_version_for_date(session, tenant_a.id, policy_a.id, today)).ot_minimum_minutes == 20
        assert (await get_policy_version_for_date(session, tenant_a.id, policy_a.id, future)).ot_minimum_minutes == 35

        # Roll back so we leave the seeded DB untouched
        await session.rollback()

    # Cross-tenant RLS isolation check
    async with SessionLocal() as session:
        await set_tenant(session, tenant_b.id)
        assert await list_policy_versions(session, tenant_b.id, policy_a.id) == []
        assert await list_policy_assignments(session, tenant_b.id, emp.id) == []

