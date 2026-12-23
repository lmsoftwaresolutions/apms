from datetime import UTC, date, datetime
from decimal import Decimal
from uuid import uuid4

import pytest
from sqlalchemy import select

from app.core.database import MigrateSession, SessionLocal, set_tenant
from app.models.attendance import AttendanceDailyRecord
from app.models.branch import Branch
from app.models.employee import Employee
from app.models.iam import Tenant
from app.models.policy import PolicyMaster
from app.modules.attendance.service import (
    list_daily_attendance_paged,
    list_employee_summary_paged,
)


@pytest.fixture
async def seeded_northmill() -> Tenant:
    async with MigrateSession() as session:
        tenant = await session.scalar(select(Tenant).where(Tenant.subdomain == "northmill"))
        assert tenant is not None, "Database must be seeded with northmill"
        return tenant


@pytest.mark.asyncio
async def test_list_employee_summary_paged_active_inactive_and_zero_days(
    seeded_northmill: Tenant,
) -> None:
    tenant = seeded_northmill
    tag = uuid4().hex[:6].upper()
    target_date = date(2026, 12, 15)

    async with SessionLocal() as session:
        await set_tenant(session, tenant.id)
        branch = await session.scalar(select(Branch).where(Branch.tenant_id == tenant.id))
        policy = await session.scalar(select(PolicyMaster).where(PolicyMaster.tenant_id == tenant.id))
        assert branch is not None and policy is not None

        now = datetime.now(UTC)
        active_with_rec = Employee(
            id=uuid4(),
            tenant_id=tenant.id,
            branch_id=branch.id,
            policy_id=policy.id,
            employee_code=f"SUM_A1_{tag}",
            full_name=f"Summary Active One {tag}",
            date_of_joining=date(2026, 1, 1),
            is_active=True,
            created_at=now,
            updated_at=now,
        )
        active_no_rec = Employee(
            id=uuid4(),
            tenant_id=tenant.id,
            branch_id=branch.id,
            policy_id=policy.id,
            employee_code=f"SUM_A2_{tag}",
            full_name=f"Summary Active Zero {tag}",
            date_of_joining=date(2026, 1, 1),
            is_active=True,
            created_at=now,
            updated_at=now,
        )
        inactive_with_rec = Employee(
            id=uuid4(),
            tenant_id=tenant.id,
            branch_id=branch.id,
            policy_id=policy.id,
            employee_code=f"SUM_I1_{tag}",
            full_name=f"Summary Inactive One {tag}",
            date_of_joining=date(2026, 1, 1),
            is_active=False,
            created_at=now,
            updated_at=now,
        )
        session.add_all([active_with_rec, active_no_rec, inactive_with_rec])
        await session.flush()

        session.add_all(
            [
                AttendanceDailyRecord(
                    id=uuid4(),
                    tenant_id=tenant.id,
                    employee_id=active_with_rec.id,
                    calendar_date=target_date,
                    status="PRESENT",
                    worked_duration_minutes=510,
                    scheduled_duration_minutes=480,
                    worked_ratio=Decimal("1.0625"),
                    overtime_minutes=30,
                    created_at=now,
                    updated_at=now,
                ),
                AttendanceDailyRecord(
                    id=uuid4(),
                    tenant_id=tenant.id,
                    employee_id=inactive_with_rec.id,
                    calendar_date=target_date,
                    status="NEEDS_REVIEW",
                    worked_duration_minutes=0,
                    scheduled_duration_minutes=480,
                    worked_ratio=Decimal("0.0000"),
                    is_single_punch=True,
                    anomaly_code="SINGLE_PUNCH",
                    created_at=now,
                    updated_at=now,
                ),
            ]
        )
        await session.flush()

        active_res = await list_employee_summary_paged(
            session=session,
            tenant_id=tenant.id,
            start_date=date(2026, 12, 1),
            end_date=date(2026, 12, 31),
            search=tag,
            employee_status="active",
            page=1,
            page_size=25,
        )
        assert active_res.total == 2
        assert {i.employee_code for i in active_res.items} == {
            f"SUM_A1_{tag}",
            f"SUM_A2_{tag}",
        }
        by_code = {i.employee_code: i for i in active_res.items}
        assert by_code[f"SUM_A1_{tag}"].present == 1
        assert by_code[f"SUM_A1_{tag}"].worked_minutes == 510
        assert by_code[f"SUM_A1_{tag}"].overtime_minutes == 30
        assert by_code[f"SUM_A2_{tag}"].days == 0
        assert active_res.last_calculated_at is not None

        inactive_res = await list_employee_summary_paged(
            session=session,
            tenant_id=tenant.id,
            start_date=date(2026, 12, 1),
            end_date=date(2026, 12, 31),
            search=tag,
            employee_status="inactive",
            page=1,
            page_size=25,
        )
        assert inactive_res.total == 1
        assert inactive_res.items[0].employee_code == f"SUM_I1_{tag}"
        assert inactive_res.items[0].is_active is False
        assert inactive_res.items[0].anomalies == 1

        all_res = await list_employee_summary_paged(
            session=session,
            tenant_id=tenant.id,
            start_date=date(2026, 12, 1),
            end_date=date(2026, 12, 31),
            search=tag,
            employee_status="all",
            page=1,
            page_size=2,
        )
        assert all_res.total == 3
        assert len(all_res.items) == 2

        await session.rollback()


@pytest.mark.asyncio
async def test_list_daily_attendance_paged_counts_filters_and_pagination(
    seeded_northmill: Tenant,
) -> None:
    tenant = seeded_northmill
    tag = uuid4().hex[:6].upper()

    async with SessionLocal() as session:
        await set_tenant(session, tenant.id)
        branch = await session.scalar(select(Branch).where(Branch.tenant_id == tenant.id))
        policy = await session.scalar(select(PolicyMaster).where(PolicyMaster.tenant_id == tenant.id))
        assert branch is not None and policy is not None

        now = datetime.now(UTC)
        emp = Employee(
            id=uuid4(),
            tenant_id=tenant.id,
            branch_id=branch.id,
            policy_id=policy.id,
            employee_code=f"DLY_{tag}",
            full_name=f"Daily Paged Worker {tag}",
            date_of_joining=date(2026, 1, 1),
            is_active=True,
            created_at=now,
            updated_at=now,
        )
        session.add(emp)
        await session.flush()

        session.add_all(
            [
                AttendanceDailyRecord(
                    id=uuid4(),
                    tenant_id=tenant.id,
                    employee_id=emp.id,
                    calendar_date=date(2026, 12, 10),
                    status="PRESENT",
                    worked_duration_minutes=480,
                    scheduled_duration_minutes=480,
                    worked_ratio=Decimal("1.0000"),
                    created_at=now,
                    updated_at=now,
                ),
                AttendanceDailyRecord(
                    id=uuid4(),
                    tenant_id=tenant.id,
                    employee_id=emp.id,
                    calendar_date=date(2026, 12, 11),
                    status="ABSENT",
                    worked_duration_minutes=0,
                    scheduled_duration_minutes=480,
                    worked_ratio=Decimal("0.0000"),
                    created_at=now,
                    updated_at=now,
                ),
                AttendanceDailyRecord(
                    id=uuid4(),
                    tenant_id=tenant.id,
                    employee_id=emp.id,
                    calendar_date=date(2026, 12, 12),
                    status="NEEDS_REVIEW",
                    worked_duration_minutes=0,
                    scheduled_duration_minutes=480,
                    worked_ratio=Decimal("0.0000"),
                    is_single_punch=True,
                    anomaly_code="SINGLE_PUNCH",
                    created_at=now,
                    updated_at=now,
                ),
            ]
        )
        await session.flush()

        page1 = await list_daily_attendance_paged(
            session=session,
            tenant_id=tenant.id,
            start_date=date(2026, 12, 10),
            end_date=date(2026, 12, 12),
            search=tag,
            page=1,
            page_size=2,
        )
        assert page1.total == 3
        assert len(page1.items) == 2
        assert page1.counts.present == 1
        assert page1.counts.absent == 1
        assert page1.counts.anomaly == 1
        assert page1.counts.total == 3
        assert page1.last_calculated_at is not None

        anom_page = await list_daily_attendance_paged(
            session=session,
            tenant_id=tenant.id,
            start_date=date(2026, 12, 10),
            end_date=date(2026, 12, 12),
            search=tag,
            exception_only=True,
            page=1,
            page_size=25,
        )
        assert anom_page.total == 1
        assert anom_page.items[0].anomaly_code == "SINGLE_PUNCH"
        # KPI counts remain based on base filters, not exception_only
        assert anom_page.counts.total == 3

        await session.rollback()
