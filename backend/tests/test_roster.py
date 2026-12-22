from datetime import UTC, date, datetime
from uuid import UUID, uuid4

import httpx
import pytest
from httpx import ASGITransport
from sqlalchemy import select

from app.core.database import MigrateSession, SessionLocal, set_tenant
from app.core.errors import ProblemError
from app.main import app
from app.modules.attendance.service import calculate_and_save_daily_attendance
from app.models.attendance import AttendanceDailyRecord
from app.models.branch import Branch
from app.models.employee import Employee
from app.models.iam import Tenant
from app.models.roster import DatedShiftInstance


@pytest.fixture
async def seeded_tenants() -> tuple[Tenant, Tenant]:
    async with MigrateSession() as session:
        tenant_a = await session.scalar(select(Tenant).where(Tenant.subdomain == "northmill"))
        tenant_b = await session.scalar(select(Tenant).where(Tenant.subdomain == "southmill"))
        assert tenant_a and tenant_b
        return tenant_a, tenant_b


@pytest.mark.asyncio
async def test_roster_pattern_creation_and_listing() -> None:
    transport = ASGITransport(app=app)
    async with httpx.AsyncClient(transport=transport, base_url="http://test") as client:
        login_resp = await client.post(
            "/api/v1/auth/login",
            json={"email": "admin@northmill.example", "password": "ChangeMe-Admin-1"},
        )
        headers = {"Authorization": f"Bearer {login_resp.json()['access_token']}"}

        # 1. Create a shift template first
        shift_resp = await client.post(
            "/api/v1/shifts/templates",
            headers={**headers, "Idempotency-Key": str(uuid4())},
            json={
                "code": f"SHF_{uuid4().hex[:6].upper()}",
                "name": "Standard Day Shift",
                "sessions": [
                    {"session_order": 1, "start_time": "09:00:00", "end_time": "18:00:00"}
                ],
            },
        )
        assert shift_resp.status_code == 201
        template_id = shift_resp.json()["id"]

        # 2. Create 7-day weekly rotation pattern
        pat_code = f"PAT_{uuid4().hex[:6].upper()}"
        pat_payload = {
            "code": pat_code,
            "name": "Standard Mon-Sat Pattern",
            "cycle_length_days": 7,
            "cycle_anchor_date": "2026-01-05",
            "day_shift_mapping": [
                {"day_index": i, "shift_template_id": template_id, "is_rest_day": False}
                for i in range(6)
            ]
            + [{"day_index": 6, "shift_template_id": None, "is_rest_day": True}],
        }

        resp = await client.post("/api/v1/roster/patterns", headers=headers, json=pat_payload)
        assert resp.status_code == 201, resp.text
        data = resp.json()
        assert data["code"] == pat_code
        assert data["cycle_length_days"] == 7
        assert len(data["day_shift_mapping"]) == 7
        pattern_id = data["id"]

        # 3. Get pattern by ID
        get_resp = await client.get(f"/api/v1/roster/patterns/{pattern_id}", headers=headers)
        assert get_resp.status_code == 200
        assert get_resp.json()["id"] == pattern_id

        # 4. List patterns
        list_resp = await client.get("/api/v1/roster/patterns", headers=headers)
        assert list_resp.status_code == 200
        assert any(p["id"] == pattern_id for p in list_resp.json())


@pytest.mark.asyncio
async def test_forward_materialization_30_days(seeded_tenants: tuple[Tenant, Tenant]) -> None:
    tenant_a, _ = seeded_tenants
    transport = ASGITransport(app=app)

    async with httpx.AsyncClient(transport=transport, base_url="http://test") as client:
        login_resp = await client.post(
            "/api/v1/auth/login",
            json={"email": "admin@northmill.example", "password": "ChangeMe-Admin-1"},
        )
        headers = {"Authorization": f"Bearer {login_resp.json()['access_token']}"}

        # 1. Create employee in Tenant A
        async with SessionLocal() as session:
            await set_tenant(session, tenant_a.id)
            branch = await session.scalar(select(Branch).where(Branch.tenant_id == tenant_a.id))
            assert branch is not None
            emp_id = uuid4()
            session.add(
                Employee(
                    id=emp_id,
                    tenant_id=tenant_a.id,
                    branch_id=branch.id,
                    employee_code=f"ROS_{uuid4().hex[:6].upper()}",
                    full_name="Roster Employee",
                    date_of_joining=date(2026, 1, 1),
                    is_active=True,
                    created_at=datetime.now(UTC),
                    updated_at=datetime.now(UTC),
                )
            )
            await session.commit()

        # 2. Create template
        shift_resp = await client.post(
            "/api/v1/shifts/templates",
            headers={**headers, "Idempotency-Key": str(uuid4())},
            json={
                "code": f"MAT_{uuid4().hex[:6].upper()}",
                "name": "Materialize Template",
                "sessions": [
                    {"session_order": 1, "start_time": "08:30:00", "end_time": "17:30:00"}
                ],
            },
        )
        template_id = shift_resp.json()["id"]

        # 3. Materialize 30 days forward (ADR-15)
        mat_resp = await client.post(
            "/api/v1/roster/materialize",
            headers=headers,
            json={
                "employee_ids": [str(emp_id)],
                "start_date": "2026-12-01",
                "days": 30,
                "shift_template_id": template_id,
            },
        )
        assert mat_resp.status_code == 201, mat_resp.text
        assert mat_resp.json()["total_materialized"] == 30

        # 4. Query instances
        inst_resp = await client.get(
            f"/api/v1/roster/instances?employee_id={emp_id}&start_date=2026-12-01&end_date=2026-12-30",
            headers=headers,
        )
        assert inst_resp.status_code == 200
        instances = inst_resp.json()
        assert len(instances) == 30

        # Verify session snapshot in materialized row
        first_inst = instances[0]
        assert first_inst["calendar_date"] == "2026-12-01"
        assert first_inst["status"] == "SCHEDULED"
        assert len(first_inst["sessions"]) == 1
        assert first_inst["sessions"][0]["start_time"] == "08:30:00"
        assert first_inst["sessions"][0]["end_time"] == "17:30:00"


@pytest.mark.asyncio
async def test_n67_supervisor_ad_hoc_override(seeded_tenants: tuple[Tenant, Tenant]) -> None:
    tenant_a, _ = seeded_tenants
    transport = ASGITransport(app=app)

    async with httpx.AsyncClient(transport=transport, base_url="http://test") as client:
        login_resp = await client.post(
            "/api/v1/auth/login",
            json={"email": "admin@northmill.example", "password": "ChangeMe-Admin-1"},
        )
        headers = {"Authorization": f"Bearer {login_resp.json()['access_token']}"}

        # Setup employee
        async with SessionLocal() as session:
            await set_tenant(session, tenant_a.id)
            branch = await session.scalar(select(Branch).where(Branch.tenant_id == tenant_a.id))
            emp_id = uuid4()
            session.add(
                Employee(
                    id=emp_id,
                    tenant_id=tenant_a.id,
                    branch_id=branch.id,
                    employee_code=f"N67_{uuid4().hex[:6].upper()}",
                    full_name="Override Employee",
                    date_of_joining=date(2026, 1, 1),
                    is_active=True,
                    created_at=datetime.now(UTC),
                    updated_at=datetime.now(UTC),
                )
            )
            await session.commit()

        # Shift A & Shift B
        s_a = await client.post(
            "/api/v1/shifts/templates",
            headers={**headers, "Idempotency-Key": str(uuid4())},
            json={
                "code": f"SA_{uuid4().hex[:6].upper()}",
                "name": "Shift A Regular",
                "sessions": [
                    {"session_order": 1, "start_time": "09:00:00", "end_time": "18:00:00"}
                ],
            },
        )
        s_b = await client.post(
            "/api/v1/shifts/templates",
            headers={**headers, "Idempotency-Key": str(uuid4())},
            json={
                "code": f"SB_{uuid4().hex[:6].upper()}",
                "name": "Shift B Emergency",
                "sessions": [
                    {"session_order": 1, "start_time": "14:00:00", "end_time": "22:00:00"}
                ],
            },
        )
        tid_a = s_a.json()["id"]
        tid_b = s_b.json()["id"]

        # Materialize 5 days with Shift A
        await client.post(
            "/api/v1/roster/materialize",
            headers=headers,
            json={
                "employee_ids": [str(emp_id)],
                "start_date": "2026-12-10",
                "days": 5,
                "shift_template_id": tid_a,
            },
        )

        # Get instance for 2026-12-12
        list_resp = await client.get(
            f"/api/v1/roster/instances?employee_id={emp_id}&start_date=2026-12-12&end_date=2026-12-12",
            headers=headers,
        )
        inst_12 = list_resp.json()[0]
        inst_id = inst_12["id"]
        assert inst_12["is_adhoc_modified"] is False
        assert inst_12["shift_template_id"] == tid_a

        # 1. Perform N67 Supervisor Ad-Hoc Override
        override_resp = await client.put(
            f"/api/v1/roster/instances/{inst_id}/override",
            headers=headers,
            json={
                "shift_template_id": tid_b,
                "is_rest_day": False,
                "reason": "Emergency night coverage for client site",
            },
        )
        assert override_resp.status_code == 200, override_resp.text
        overridden = override_resp.json()
        assert overridden["is_adhoc_modified"] is True
        assert overridden["resolution_mode"] == "ADHOC_OVERRIDE"
        assert overridden["shift_template_id"] == tid_b
        assert overridden["modification_reason"] == "Emergency night coverage for client site"
        assert overridden["sessions"][0]["start_time"] == "14:00:00"

        # 2. Invariant Check: Master recurring templates A and B remain UNCHANGED!
        get_sa = await client.get(f"/api/v1/shifts/templates/{tid_a}", headers=headers)
        assert get_sa.json()["sessions"][0]["start_time"] == "09:00:00"

        # 3. Invariant Check: Re-running materialization DOES NOT overwrite ad-hoc override
        mat_again = await client.post(
            "/api/v1/roster/materialize",
            headers=headers,
            json={
                "employee_ids": [str(emp_id)],
                "start_date": "2026-12-10",
                "days": 5,
                "shift_template_id": tid_a,
            },
        )
        assert mat_again.status_code == 201

        check_again = await client.get(f"/api/v1/roster/instances/{inst_id}", headers=headers)
        assert check_again.json()["is_adhoc_modified"] is True
        assert check_again.json()["shift_template_id"] == tid_b


@pytest.mark.asyncio
async def test_n66d_employer_cancellation_attendance_credit(seeded_tenants: tuple[Tenant, Tenant]) -> None:
    tenant_a, _ = seeded_tenants
    transport = ASGITransport(app=app)

    async with httpx.AsyncClient(transport=transport, base_url="http://test") as client:
        login_resp = await client.post(
            "/api/v1/auth/login",
            json={"email": "admin@northmill.example", "password": "ChangeMe-Admin-1"},
        )
        headers = {"Authorization": f"Bearer {login_resp.json()['access_token']}"}

        # Setup employee
        async with SessionLocal() as session:
            await set_tenant(session, tenant_a.id)
            branch = await session.scalar(select(Branch).where(Branch.tenant_id == tenant_a.id))
            emp_id = uuid4()
            session.add(
                Employee(
                    id=emp_id,
                    tenant_id=tenant_a.id,
                    branch_id=branch.id,
                    employee_code=f"N66D_{uuid4().hex[:6].upper()}",
                    full_name="Cancelled Session Employee",
                    date_of_joining=date(2026, 1, 1),
                    is_active=True,
                    created_at=datetime.now(UTC),
                    updated_at=datetime.now(UTC),
                )
            )
            await session.commit()

        # Create template & materialize 1 day for 2026-12-25
        s_resp = await client.post(
            "/api/v1/shifts/templates",
            headers={**headers, "Idempotency-Key": str(uuid4())},
            json={
                "code": f"CAN_{uuid4().hex[:6].upper()}",
                "name": "Regular Day",
                "sessions": [
                    {"session_order": 1, "start_time": "09:00:00", "end_time": "18:00:00"}
                ],
            },
        )
        tid = s_resp.json()["id"]

        await client.post(
            "/api/v1/roster/materialize",
            headers=headers,
            json={
                "employee_ids": [str(emp_id)],
                "start_date": "2026-12-25",
                "days": 1,
                "shift_template_id": tid,
            },
        )

        inst_resp = await client.get(
            f"/api/v1/roster/instances?employee_id={emp_id}&start_date=2026-12-25&end_date=2026-12-25",
            headers=headers,
        )
        inst_id = inst_resp.json()[0]["id"]

        # Cancel shift per N66d
        cancel_resp = await client.put(
            f"/api/v1/roster/instances/{inst_id}/cancel",
            headers=headers,
            json={"reason": "Severe weather factory shutdown (N66d)"},
        )
        assert cancel_resp.status_code == 200
        assert cancel_resp.json()["status"] == "CANCELLED_PAID"
        assert cancel_resp.json()["is_adhoc_modified"] is False  # DESIGN-01: Employer cancellation is not supervisor override

        re_mat = await client.post(
            "/api/v1/roster/materialize",
            headers=headers,
            json={
                "employee_ids": [str(emp_id)],
                "start_date": "2026-12-25",
                "days": 1,
                "shift_template_id": tid,
            },
        )
        assert re_mat.status_code == 201
        re_check = await client.get(f"/api/v1/roster/instances/{inst_id}", headers=headers)
        assert re_check.json()["status"] == "CANCELLED_PAID"


@pytest.mark.asyncio
async def test_roster_negative_rls(seeded_tenants: tuple[Tenant, Tenant]) -> None:
    tenant_a, tenant_b = seeded_tenants
    transport = ASGITransport(app=app)

    async with httpx.AsyncClient(transport=transport, base_url="http://test") as client:
        # Tenant A setup
        login_a = await client.post(
            "/api/v1/auth/login",
            json={"email": "admin@northmill.example", "password": "ChangeMe-Admin-1"},
        )
        headers_a = {"Authorization": f"Bearer {login_a.json()['access_token']}"}

        pat_resp = await client.post(
            "/api/v1/roster/patterns",
            headers=headers_a,
            json={
                "code": f"RLS_P_{uuid4().hex[:6].upper()}",
                "name": "Tenant A Confidential Pattern",
                "cycle_length_days": 7,
                "cycle_anchor_date": "2026-01-05",
                "day_shift_mapping": [{"day_index": i, "is_rest_day": True} for i in range(7)],
            },
        )
        assert pat_resp.status_code == 201
        pattern_id = pat_resp.json()["id"]

        # Tenant B login
        login_b = await client.post(
            "/api/v1/auth/login",
            json={"email": "admin@southmill.example", "password": "ChangeMe-Admin-1"},
        )
        headers_b = {"Authorization": f"Bearer {login_b.json()['access_token']}"}

        # 1. Tenant B cannot get Tenant A pattern
        get_b = await client.get(f"/api/v1/roster/patterns/{pattern_id}", headers=headers_b)
        assert get_b.status_code == 404

        # 2. Direct SQL in Tenant B context returns None
        async with SessionLocal() as session_b:
            await set_tenant(session_b, tenant_b.id)
            inst = await session_b.scalar(
                select(DatedShiftInstance).where(DatedShiftInstance.tenant_id == tenant_a.id)
            )
            assert inst is None


@pytest.mark.asyncio
async def test_materialize_roster_mutual_exclusivity_422() -> None:
    """DESIGN-04: Enforce mutual exclusivity of shift_template_id and roster_pattern_id."""
    transport = ASGITransport(app=app)
    async with httpx.AsyncClient(transport=transport, base_url="http://test") as client:
        login_resp = await client.post(
            "/api/v1/auth/login",
            json={"email": "admin@northmill.example", "password": "ChangeMe-Admin-1"},
        )
        headers = {"Authorization": f"Bearer {login_resp.json()['access_token']}"}

        resp = await client.post(
            "/api/v1/roster/materialize",
            headers=headers,
            json={
                "employee_ids": [str(uuid4())],
                "start_date": "2026-12-01",
                "days": 7,
                "shift_template_id": str(uuid4()),
                "roster_pattern_id": str(uuid4()),
            },
        )
        assert resp.status_code == 422


@pytest.mark.asyncio
async def test_materialize_roster_missing_employee_404() -> None:
    """DESIGN-06: Pre-validate that all employee_ids belong to the tenant before materialization."""
    transport = ASGITransport(app=app)
    async with httpx.AsyncClient(transport=transport, base_url="http://test") as client:
        login_resp = await client.post(
            "/api/v1/auth/login",
            json={"email": "admin@northmill.example", "password": "ChangeMe-Admin-1"},
        )
        headers = {"Authorization": f"Bearer {login_resp.json()['access_token']}"}

        # Create template first
        t_resp = await client.post(
            "/api/v1/shifts/templates",
            headers={**headers, "Idempotency-Key": str(uuid4())},
            json={
                "code": f"T404_{uuid4().hex[:6].upper()}",
                "name": "Template 404",
                "sessions": [
                    {"session_order": 1, "start_time": "09:00:00", "end_time": "18:00:00"}
                ],
            },
        )
        tid = t_resp.json()["id"]

        fake_emp_id = uuid4()
        resp = await client.post(
            "/api/v1/roster/materialize",
            headers=headers,
            json={
                "employee_ids": [str(fake_emp_id)],
                "start_date": "2026-12-01",
                "days": 7,
                "shift_template_id": tid,
            },
        )
        assert resp.status_code == 404
        assert "not found" in resp.json()["detail"].lower()


@pytest.mark.asyncio
async def test_roster_pattern_invalid_day_index_422() -> None:
    """DESIGN-05: Server-side validation of day_index vs cycle_length_days."""
    transport = ASGITransport(app=app)
    async with httpx.AsyncClient(transport=transport, base_url="http://test") as client:
        login_resp = await client.post(
            "/api/v1/auth/login",
            json={"email": "admin@northmill.example", "password": "ChangeMe-Admin-1"},
        )
        headers = {"Authorization": f"Bearer {login_resp.json()['access_token']}"}

        resp = await client.post(
            "/api/v1/roster/patterns",
            headers=headers,
            json={
                "code": f"BAD_P_{uuid4().hex[:6].upper()}",
                "name": "Invalid Day Index Pattern",
                "cycle_length_days": 7,
                "cycle_anchor_date": "2026-01-05",
                "day_shift_mapping": [
                    {"day_index": 15, "is_rest_day": True}  # 15 >= 7!
                ],
            },
        )
        assert resp.status_code == 422
        assert "cycle_length_days" in resp.json()["detail"].lower()


@pytest.mark.asyncio
async def test_materialize_fixed_with_rest_weekdays() -> None:
    """Fixed shift materialization with rest_weekdays marks weekly off days as clean REST_DAY."""
    transport = ASGITransport(app=app)
    async with httpx.AsyncClient(transport=transport, base_url="http://test") as client:
        login_resp = await client.post(
            "/api/v1/auth/login",
            json={"email": "admin@northmill.example", "password": "ChangeMe-Admin-1"},
        )
        headers = {"Authorization": f"Bearer {login_resp.json()['access_token']}"}

        branches_resp = await client.get("/api/v1/branches", headers=headers)
        branch_id = branches_resp.json()[0]["id"]

        emp_resp = await client.post(
            "/api/v1/employees",
            headers={**headers, "Idempotency-Key": str(uuid4())},
            json={
                "employee_code": f"FXW_{uuid4().hex[:6].upper()}",
                "full_name": "Fixed Weekly Off Worker",
                "branch_id": branch_id,
                "date_of_joining": "2026-01-01",
            },
        )
        assert emp_resp.status_code == 201
        emp_id = emp_resp.json()["id"]

        tpl_resp = await client.post(
            "/api/v1/shifts/templates",
            headers={**headers, "Idempotency-Key": str(uuid4())},
            json={
                "code": f"FXW_{uuid4().hex[:6].upper()}",
                "name": "Fixed Day Shift",
                "shift_type": "FIXED",
                "sessions": [
                    {"session_order": 1, "name": "Day", "start_time": "09:00:00", "end_time": "18:00:00"}
                ],
            },
        )
        assert tpl_resp.status_code == 201
        tid = tpl_resp.json()["id"]

        # 2026-11-01 is Sunday (weekday=6); materialize 7 days with rest_weekdays=[6]
        mat_resp = await client.post(
            "/api/v1/roster/materialize",
            headers=headers,
            json={
                "employee_ids": [emp_id],
                "start_date": "2026-11-01",
                "days": 7,
                "shift_template_id": tid,
                "rest_weekdays": [6],
            },
        )
        assert mat_resp.status_code == 201

        inst_resp = await client.get(
            f"/api/v1/roster/instances?employee_id={emp_id}&start_date=2026-11-01&end_date=2026-11-07",
            headers=headers,
        )
        assert inst_resp.status_code == 200
        rows = {r["calendar_date"]: r for r in inst_resp.json()}
        assert rows["2026-11-01"]["is_rest_day"] is True
        assert rows["2026-11-01"]["status"] == "REST_DAY"
        assert rows["2026-11-01"]["is_adhoc_modified"] is False
        assert rows["2026-11-02"]["is_rest_day"] is False
        assert rows["2026-11-02"]["status"] == "SCHEDULED"


def test_rest_weekdays_rejected_with_roster_pattern() -> None:
    from pydantic import ValidationError

    from app.modules.roster.schemas import MaterializeRosterRequest

    with pytest.raises(ValidationError, match="rest_weekdays"):
        MaterializeRosterRequest(
            employee_ids=[uuid4()],
            start_date=date(2026, 11, 1),
            days=7,
            roster_pattern_id=uuid4(),
            rest_weekdays=[6],
        )


@pytest.mark.asyncio
async def test_materialize_uses_department_over_branch_weekly_off() -> None:
    """When rest_weekdays is omitted, department weekly_off_days overrides branch weekly_off_days."""
    from datetime import datetime, timezone

    from app.core.security import create_access_token
    from app.models.branch import Branch
    from app.models.department import Department
    from app.models.employee import Employee
    from app.models.iam import Tenant, User

    async with MigrateSession() as session:
        tenant = await session.scalar(select(Tenant).where(Tenant.subdomain == "northmill"))
        assert tenant is not None
        branch = await session.scalar(select(Branch).where(Branch.tenant_id == tenant.id, Branch.is_active.is_(True)))
        admin_user = await session.scalar(
            select(User).where(User.tenant_id == tenant.id, User.email == "admin@northmill.example")
        )
        if admin_user is None:
            admin_user = await session.scalar(select(User).where(User.tenant_id == tenant.id, User.is_active.is_(True)))
        assert branch is not None and admin_user is not None

        dept = Department(
            id=uuid4(),
            tenant_id=tenant.id,
            branch_id=branch.id,
            name="Friday Off Dept",
            code=f"FRI_{uuid4().hex[:4].upper()}",
            weekly_off_days=[4],
            is_active=True,
            created_at=datetime.now(timezone.utc),
        )
        session.add(dept)
        await session.flush()

        emp = Employee(
            id=uuid4(),
            tenant_id=tenant.id,
            employee_code=f"WO_{uuid4().hex[:4].upper()}",
            full_name="Weekly Off Tester",
            date_of_joining=date(2026, 1, 1),
            branch_id=branch.id,
            department_id=dept.id,
            is_active=True,
            created_at=datetime.now(timezone.utc),
            updated_at=datetime.now(timezone.utc),
        )
        session.add(emp)
        await session.commit()
        tenant_id, emp_id = tenant.id, emp.id
        headers = {"Authorization": f"Bearer {create_access_token(admin_user.id, tenant_id)}"}

    transport = ASGITransport(app=app)
    async with httpx.AsyncClient(transport=transport, base_url="http://test") as client:
        shift_resp = await client.post(
            "/api/v1/shifts/templates",
            headers={**headers, "Idempotency-Key": str(uuid4())},
            json={
                "code": f"WO_{uuid4().hex[:4].upper()}",
                "name": "Weekly Off Shift",
                "sessions": [{"session_order": 1, "start_time": "09:00:00", "end_time": "18:00:00"}],
            },
        )
        assert shift_resp.status_code == 201, shift_resp.text
        template_id = shift_resp.json()["id"]

        # 2026-11-06 is Friday (weekday=4); 2026-11-08 is Sunday (weekday=6)
        mat_resp = await client.post(
            "/api/v1/roster/materialize",
            headers=headers,
            json={
                "employee_ids": [str(emp_id)],
                "start_date": "2026-11-06",
                "days": 3,
                "shift_template_id": template_id,
            },
        )
        assert mat_resp.status_code == 201, mat_resp.text

        inst_resp = await client.get(
            f"/api/v1/roster/instances?employee_id={emp_id}&start_date=2026-11-06&end_date=2026-11-08",
            headers=headers,
        )
        assert inst_resp.status_code == 200
        rows = {row["calendar_date"]: row for row in inst_resp.json()}
        assert rows["2026-11-06"]["status"] == "REST_DAY"
        assert rows["2026-11-06"]["is_rest_day"] is True
        assert rows["2026-11-08"]["status"] == "SCHEDULED"
        assert rows["2026-11-08"]["is_rest_day"] is False


@pytest.mark.asyncio
async def test_updating_department_weekly_off_syncs_materialized_roster() -> None:
    """Changing department weekly_off_days updates non-adhoc DIRECT_ASSIGNMENT instances."""
    from datetime import datetime, timezone

    from app.core.security import create_access_token
    from app.models.branch import Branch
    from app.models.department import Department
    from app.models.employee import Employee
    from app.models.iam import Tenant, User

    async with MigrateSession() as session:
        tenant = await session.scalar(select(Tenant).where(Tenant.subdomain == "northmill"))
        assert tenant is not None
        branch = await session.scalar(select(Branch).where(Branch.tenant_id == tenant.id, Branch.is_active.is_(True)))
        admin_user = await session.scalar(
            select(User).where(User.tenant_id == tenant.id, User.email == "admin@northmill.example")
        )
        if admin_user is None:
            admin_user = await session.scalar(select(User).where(User.tenant_id == tenant.id, User.is_active.is_(True)))
        assert branch is not None and admin_user is not None

        dept = Department(
            id=uuid4(),
            tenant_id=tenant.id,
            branch_id=branch.id,
            name="Sync Weekly Off Dept",
            code=f"SWO_{uuid4().hex[:4].upper()}",
            weekly_off_days=[6],
            is_active=True,
            created_at=datetime.now(timezone.utc),
        )
        session.add(dept)
        await session.flush()

        emp = Employee(
            id=uuid4(),
            tenant_id=tenant.id,
            employee_code=f"SWO_{uuid4().hex[:4].upper()}",
            full_name="Weekly Off Sync Tester",
            date_of_joining=date(2026, 1, 1),
            branch_id=branch.id,
            department_id=dept.id,
            is_active=True,
            created_at=datetime.now(timezone.utc),
            updated_at=datetime.now(timezone.utc),
        )
        session.add(emp)
        await session.commit()
        tenant_id, dept_id, emp_id = tenant.id, dept.id, emp.id
        headers = {"Authorization": f"Bearer {create_access_token(admin_user.id, tenant_id)}"}

    transport = ASGITransport(app=app)
    async with httpx.AsyncClient(transport=transport, base_url="http://test") as client:
        shift_resp = await client.post(
            "/api/v1/shifts/templates",
            headers={**headers, "Idempotency-Key": str(uuid4())},
            json={
                "code": f"SWO_{uuid4().hex[:4].upper()}",
                "name": "Sync Weekly Off Shift",
                "sessions": [{"session_order": 1, "start_time": "09:00:00", "end_time": "18:00:00"}],
            },
        )
        assert shift_resp.status_code == 201, shift_resp.text
        template_id = shift_resp.json()["id"]

        # 2026-11-06 Fri (4), 2026-11-07 Sat (5), 2026-11-08 Sun (6)
        mat_resp = await client.post(
            "/api/v1/roster/materialize",
            headers=headers,
            json={
                "employee_ids": [str(emp_id)],
                "start_date": "2026-11-06",
                "days": 3,
                "shift_template_id": template_id,
            },
        )
        assert mat_resp.status_code == 201, mat_resp.text

        # Change department weekly off from Sunday [6] to Saturday [5]
        patch_resp = await client.patch(
            f"/api/v1/departments/{dept_id}",
            headers=headers,
            json={"weekly_off_days": [5]},
        )
        assert patch_resp.status_code == 200, patch_resp.text

        inst_resp = await client.get(
            f"/api/v1/roster/instances?employee_id={emp_id}&start_date=2026-11-06&end_date=2026-11-08",
            headers=headers,
        )
        assert inst_resp.status_code == 200
        rows = {row["calendar_date"]: row for row in inst_resp.json()}
        assert rows["2026-11-06"]["status"] == "SCHEDULED"
        assert rows["2026-11-07"]["status"] == "REST_DAY"
        assert rows["2026-11-07"]["is_rest_day"] is True
        assert rows["2026-11-08"]["status"] == "SCHEDULED"
        assert rows["2026-11-08"]["is_rest_day"] is False


@pytest.mark.asyncio
async def test_roster_publish_unpublish_workflow(seeded_tenants: tuple[Tenant, Tenant]) -> None:
    """Draft -> ESS hidden -> publish -> ESS visible -> edit allowed -> unpublish -> ESS hidden."""
    tenant_a, _ = seeded_tenants
    transport = ASGITransport(app=app)

    async with httpx.AsyncClient(transport=transport, base_url="http://test") as client:
        login_resp = await client.post(
            "/api/v1/auth/login",
            json={"email": "admin@northmill.example", "password": "ChangeMe-Admin-1"},
        )
        headers = {"Authorization": f"Bearer {login_resp.json()['access_token']}"}

        # Setup employee
        async with SessionLocal() as session:
            await set_tenant(session, tenant_a.id)
            branch = await session.scalar(select(Branch).where(Branch.tenant_id == tenant_a.id))
            emp_id = uuid4()
            session.add(
                Employee(
                    id=emp_id,
                    tenant_id=tenant_a.id,
                    branch_id=branch.id,
                    employee_code=f"PUB_{uuid4().hex[:6].upper()}",
                    full_name="Publish Workflow Employee",
                    date_of_joining=date(2026, 1, 1),
                    is_active=True,
                    created_at=datetime.now(UTC),
                    updated_at=datetime.now(UTC),
                )
            )
            await session.commit()

        # Create template
        tpl_resp = await client.post(
            "/api/v1/shifts/templates",
            headers={**headers, "Idempotency-Key": str(uuid4())},
            json={
                "code": f"PUB_{uuid4().hex[:6].upper()}",
                "name": "Publish Template",
                "sessions": [{"session_order": 1, "start_time": "09:00:00", "end_time": "17:00:00"}],
            },
        )
        assert tpl_resp.status_code == 201
        template_id = tpl_resp.json()["id"]

        # Materialize 3 days -> draft (is_published=False)
        mat_resp = await client.post(
            "/api/v1/roster/materialize",
            headers=headers,
            json={
                "employee_ids": [str(emp_id)],
                "start_date": "2026-12-01",
                "days": 3,
                "shift_template_id": template_id,
            },
        )
        assert mat_resp.status_code == 201, mat_resp.text

        inst_resp = await client.get(
            f"/api/v1/roster/instances?employee_id={emp_id}&start_date=2026-12-01&end_date=2026-12-03",
            headers=headers,
        )
        assert inst_resp.status_code == 200
        draft_instances = inst_resp.json()
        assert len(draft_instances) == 3
        # New instances are drafts: not visible to ESS
        assert all(inst["is_published"] is False for inst in draft_instances)
        assert all(inst["published_at"] is None for inst in draft_instances)

        # ESS gating: published_only=True hides draft shifts
        ess_hidden = await client.get(
            f"/api/v1/roster/instances?employee_id={emp_id}&start_date=2026-12-01&end_date=2026-12-03&published_only=true",
            headers=headers,
        )
        assert ess_hidden.status_code == 200
        assert ess_hidden.json() == []

        async with SessionLocal() as session:
            await set_tenant(session, tenant_a.id)
            with pytest.raises(ProblemError) as draft_calc:
                await calculate_and_save_daily_attendance(
                    session, tenant_a.id, emp_id, date(2026, 12, 1)
                )
            assert draft_calc.value.status == 422
            assert "No scheduled shift found" in draft_calc.value.detail

        wide = await client.post(
            "/api/v1/roster/publish",
            headers=headers,
            json={
                "start_date": "2026-01-01",
                "end_date": "2026-04-01",
                "employee_ids": [str(emp_id)],
            },
        )
        assert wide.status_code == 422

        # Publish the roster for the visible month
        pub_resp = await client.post(
            "/api/v1/roster/publish",
            headers=headers,
            json={
                "start_date": "2026-12-01",
                "end_date": "2026-12-03",
                "employee_ids": [str(emp_id)],
            },
        )
        assert pub_resp.status_code == 200, pub_resp.text
        pub_body = pub_resp.json()
        assert pub_body["updated_count"] == 3
        assert pub_body["is_published"] is True
        assert pub_body["published_by_user_id"] is not None
        assert pub_body["published_by_name"] is not None

        # ESS gating: published_only=True now shows the shifts
        ess_visible = await client.get(
            f"/api/v1/roster/instances?employee_id={emp_id}&start_date=2026-12-01&end_date=2026-12-03&published_only=true",
            headers=headers,
        )
        assert ess_visible.status_code == 200
        visible = ess_visible.json()
        assert len(visible) == 3
        assert all(inst["is_published"] is True for inst in visible)
        assert all(inst["published_by_name"] is not None for inst in visible)

        # Editing remains allowed on a published roster (no gating block)
        inst_id = visible[0]["id"]
        ovr_resp = await client.put(
            f"/api/v1/roster/instances/{inst_id}/override",
            headers=headers,
            json={
                "shift_template_id": template_id,
                "is_rest_day": True,
                "reason": "Published roster still editable (N67)",
            },
        )
        assert ovr_resp.status_code == 200, ovr_resp.text
        assert ovr_resp.json()["is_rest_day"] is True
        assert ovr_resp.json()["modified_by_name"] is not None

        # Unpublish the roster
        unp_resp = await client.post(
            "/api/v1/roster/unpublish",
            headers=headers,
            json={
                "start_date": "2026-12-01",
                "end_date": "2026-12-03",
                "employee_ids": [str(emp_id)],
            },
        )
        assert unp_resp.status_code == 200, unp_resp.text
        unp_body = unp_resp.json()
        assert unp_body["updated_count"] == 3
        assert unp_body["is_published"] is False
        assert unp_body["published_at"] == pub_body["published_at"]
        assert unp_body["published_by_user_id"] == pub_body["published_by_user_id"]

        # ESS gating: published_only=True hides shifts again after unpublish
        ess_hidden_again = await client.get(
            f"/api/v1/roster/instances?employee_id={emp_id}&start_date=2026-12-01&end_date=2026-12-03&published_only=true",
            headers=headers,
        )
        assert ess_hidden_again.status_code == 200
        assert ess_hidden_again.json() == []

        # All instances are back to draft
        after = await client.get(
            f"/api/v1/roster/instances?employee_id={emp_id}&start_date=2026-12-01&end_date=2026-12-03",
            headers=headers,
        )
        assert all(inst["is_published"] is False for inst in after.json())
        assert all(inst["published_at"] == pub_body["published_at"] for inst in after.json())

        async with SessionLocal() as session:
            await set_tenant(session, tenant_a.id)
            with pytest.raises(ProblemError) as hidden_calc:
                await calculate_and_save_daily_attendance(
                    session, tenant_a.id, emp_id, date(2026, 12, 1)
                )
            assert hidden_calc.value.status == 422

        people = await client.get("/api/v1/employees", headers=headers)
        assert people.status_code == 200
        emp001 = next(row for row in people.json() if row["employee_code"] == "EMP001")
        ess_day = "2027-03-02"
        mat_ess = await client.post(
            "/api/v1/roster/materialize",
            headers=headers,
            json={
                "employee_ids": [emp001["id"]],
                "start_date": ess_day,
                "days": 1,
                "shift_template_id": template_id,
            },
        )
        assert mat_ess.status_code == 201, mat_ess.text
        worker_login = await client.post(
            "/api/v1/auth/login",
            json={"email": "worker1@northmill.example", "password": "ChangeMe-Worker-1"},
        )
        assert worker_login.status_code == 200, worker_login.text
        worker_headers = {"Authorization": f"Bearer {worker_login.json()['access_token']}"}
        hidden_shifts = await client.get(
            f"/api/v1/ess/shifts?start_date={ess_day}&end_date={ess_day}",
            headers=worker_headers,
        )
        assert hidden_shifts.status_code == 200, hidden_shifts.text
        assert hidden_shifts.json() == []
        publish_ess = await client.post(
            "/api/v1/roster/publish",
            headers=headers,
            json={
                "start_date": ess_day,
                "end_date": ess_day,
                "employee_ids": [emp001["id"]],
            },
        )
        assert publish_ess.status_code == 200, publish_ess.text
        shown_shifts = await client.get(
            f"/api/v1/ess/shifts?start_date={ess_day}&end_date={ess_day}",
            headers=worker_headers,
        )
        assert shown_shifts.status_code == 200, shown_shifts.text
        assert len(shown_shifts.json()) == 1


@pytest.mark.asyncio
async def test_override_cancel_draft_shift_no_422(seeded_tenants: tuple[Tenant, Tenant]) -> None:
    """Overriding or cancelling a draft (unpublished) shift must succeed, not 422."""
    tenant_a, _ = seeded_tenants
    transport = ASGITransport(app=app)
    async with httpx.AsyncClient(transport=transport, base_url="http://test") as client:
        login_resp = await client.post(
            "/api/v1/auth/login",
            json={"email": "admin@northmill.example", "password": "ChangeMe-Admin-1"},
        )
        headers = {"Authorization": f"Bearer {login_resp.json()['access_token']}"}

        async with SessionLocal() as session:
            await set_tenant(session, tenant_a.id)
            branch = await session.scalar(select(Branch).where(Branch.tenant_id == tenant_a.id))
            assert branch is not None
            emp_id = uuid4()
            session.add(
                Employee(
                    id=emp_id,
                    tenant_id=tenant_a.id,
                    branch_id=branch.id,
                    employee_code=f"DRAFT_{uuid4().hex[:6].upper()}",
                    full_name="Draft Shift Employee",
                    date_of_joining=date(2026, 1, 1),
                    is_active=True,
                    created_at=datetime.now(UTC),
                    updated_at=datetime.now(UTC),
                )
            )
            await session.commit()

        tpl_resp = await client.post(
            "/api/v1/shifts/templates",
            headers={**headers, "Idempotency-Key": str(uuid4())},
            json={
                "code": f"DRAFT_{uuid4().hex[:6].upper()}",
                "name": "Draft Template",
                "sessions": [{"session_order": 1, "start_time": "09:00:00", "end_time": "18:00:00"}],
            },
        )
        assert tpl_resp.status_code == 201
        template_id = tpl_resp.json()["id"]

        # Materialize a single day as a draft (is_published=False).
        cal = date(2026, 12, 20)
        mat_resp = await client.post(
            "/api/v1/roster/materialize",
            headers=headers,
            json={
                "employee_ids": [str(emp_id)],
                "start_date": cal.isoformat(),
                "days": 1,
                "shift_template_id": template_id,
            },
        )
        assert mat_resp.status_code == 201, mat_resp.text

        inst_resp = await client.get(
            f"/api/v1/roster/instances?employee_id={emp_id}&start_date={cal.isoformat()}&end_date={cal.isoformat()}",
            headers=headers,
        )
        assert inst_resp.status_code == 200
        inst_id = inst_resp.json()[0]["id"]
        assert inst_resp.json()[0]["is_published"] is False

        # Override the draft -> must succeed (no 422 from calculate_and_save_daily_attendance).
        ovr_resp = await client.put(
            f"/api/v1/roster/instances/{inst_id}/override",
            headers=headers,
            json={
                "shift_template_id": template_id,
                "is_rest_day": True,
                "reason": "Draft override must not 422",
            },
        )
        assert ovr_resp.status_code == 200, ovr_resp.text
        assert ovr_resp.json()["is_adhoc_modified"] is True

        # Cancel the draft -> must succeed (no 422).
        canc_resp = await client.put(
            f"/api/v1/roster/instances/{inst_id}/cancel",
            headers=headers,
            json={"reason": "Draft cancel must not 422"},
        )
        assert canc_resp.status_code == 200, canc_resp.text
        assert canc_resp.json()["status"] == "CANCELLED_PAID"


@pytest.mark.asyncio
async def test_override_future_published_shift_no_attendance_record(
    seeded_tenants: tuple[Tenant, Tenant],
) -> None:
    """Overriding a future published shift must not create an AttendanceDailyRecord."""
    tenant_a, _ = seeded_tenants
    transport = ASGITransport(app=app)
    async with httpx.AsyncClient(transport=transport, base_url="http://test") as client:
        login_resp = await client.post(
            "/api/v1/auth/login",
            json={"email": "admin@northmill.example", "password": "ChangeMe-Admin-1"},
        )
        headers = {"Authorization": f"Bearer {login_resp.json()['access_token']}"}

        async with SessionLocal() as session:
            await set_tenant(session, tenant_a.id)
            branch = await session.scalar(select(Branch).where(Branch.tenant_id == tenant_a.id))
            assert branch is not None
            emp_id = uuid4()
            session.add(
                Employee(
                    id=emp_id,
                    tenant_id=tenant_a.id,
                    branch_id=branch.id,
                    employee_code=f"FUT_{uuid4().hex[:6].upper()}",
                    full_name="Future Shift Employee",
                    date_of_joining=date(2026, 1, 1),
                    is_active=True,
                    created_at=datetime.now(UTC),
                    updated_at=datetime.now(UTC),
                )
            )
            await session.commit()

        tpl_resp = await client.post(
            "/api/v1/shifts/templates",
            headers={**headers, "Idempotency-Key": str(uuid4())},
            json={
                "code": f"FUT_{uuid4().hex[:6].upper()}",
                "name": "Future Template",
                "sessions": [{"session_order": 1, "start_time": "09:00:00", "end_time": "18:00:00"}],
            },
        )
        assert tpl_resp.status_code == 201
        template_id = tpl_resp.json()["id"]

        # Materialize a FUTURE day (after ist_today) and publish it.
        future = date(2027, 1, 15)
        mat_resp = await client.post(
            "/api/v1/roster/materialize",
            headers=headers,
            json={
                "employee_ids": [str(emp_id)],
                "start_date": future.isoformat(),
                "days": 1,
                "shift_template_id": template_id,
            },
        )
        assert mat_resp.status_code == 201, mat_resp.text

        inst_resp = await client.get(
            f"/api/v1/roster/instances?employee_id={emp_id}&start_date={future.isoformat()}&end_date={future.isoformat()}",
            headers=headers,
        )
        assert inst_resp.status_code == 200
        inst_id = inst_resp.json()[0]["id"]

        pub_resp = await client.post(
            "/api/v1/roster/publish",
            headers=headers,
            json={
                "start_date": future.isoformat(),
                "end_date": future.isoformat(),
                "employee_ids": [str(emp_id)],
            },
        )
        assert pub_resp.status_code == 200, pub_resp.text

        # Override the future published shift -> 200, but no attendance record may be created.
        ovr_resp = await client.put(
            f"/api/v1/roster/instances/{inst_id}/override",
            headers=headers,
            json={
                "shift_template_id": template_id,
                "is_rest_day": True,
                "reason": "Future override should not create attendance",
            },
        )
        assert ovr_resp.status_code == 200, ovr_resp.text

        async with SessionLocal() as session:
            await set_tenant(session, tenant_a.id)
            record = await session.scalar(
                select(AttendanceDailyRecord).where(
                    AttendanceDailyRecord.tenant_id == tenant_a.id,
                    AttendanceDailyRecord.employee_id == emp_id,
                    AttendanceDailyRecord.calendar_date == future,
                )
            )
            assert record is None


@pytest.mark.asyncio
async def test_unpublish_hides_attendance_from_ess_calendar(
    seeded_tenants: tuple[Tenant, Tenant],
) -> None:
    """Unpublishing a roster hides its attendance records from /api/v1/ess/calendar."""
    tenant_a, _ = seeded_tenants
    transport = ASGITransport(app=app)
    async with httpx.AsyncClient(transport=transport, base_url="http://test") as client:
        login_resp = await client.post(
            "/api/v1/auth/login",
            json={"email": "admin@northmill.example", "password": "ChangeMe-Admin-1"},
        )
        headers = {"Authorization": f"Bearer {login_resp.json()['access_token']}"}

        # Use the seeded EMP001, which worker1 is linked to for ESS access.
        people = await client.get("/api/v1/employees", headers=headers)
        assert people.status_code == 200
        emp001 = next(row for row in people.json() if row["employee_code"] == "EMP001")
        emp_id = emp001["id"]

        tpl_resp = await client.post(
            "/api/v1/shifts/templates",
            headers={**headers, "Idempotency-Key": str(uuid4())},
            json={
                "code": f"ESSCAL_{uuid4().hex[:6].upper()}",
                "name": "ESS Calendar Template",
                "sessions": [{"session_order": 1, "start_time": "09:00:00", "end_time": "17:00:00"}],
            },
        )
        assert tpl_resp.status_code == 201
        template_id = tpl_resp.json()["id"]

        # A date at-or-before IST today so the override will evaluate attendance.
        cal = date(2026, 12, 20)
        mat_resp = await client.post(
            "/api/v1/roster/materialize",
            headers=headers,
            json={
                "employee_ids": [emp_id],
                "start_date": cal.isoformat(),
                "days": 1,
                "shift_template_id": template_id,
            },
        )
        assert mat_resp.status_code == 201, mat_resp.text

        inst_resp = await client.get(
            f"/api/v1/roster/instances?employee_id={emp_id}&start_date={cal.isoformat()}&end_date={cal.isoformat()}",
            headers=headers,
        )
        assert inst_resp.status_code == 200
        inst_id = inst_resp.json()[0]["id"]

        # Publish -> the instance becomes visible to ESS.
        pub_resp = await client.post(
            "/api/v1/roster/publish",
            headers=headers,
            json={
                "start_date": cal.isoformat(),
                "end_date": cal.isoformat(),
                "employee_ids": [emp_id],
            },
        )
        assert pub_resp.status_code == 200, pub_resp.text

        # Override (published and <= today) -> creates an AttendanceDailyRecord.
        ovr_resp = await client.put(
            f"/api/v1/roster/instances/{inst_id}/override",
            headers=headers,
            json={
                "shift_template_id": template_id,
                "is_rest_day": True,
                "reason": "Create attendance record for ESS calendar",
            },
        )
        assert ovr_resp.status_code == 200, ovr_resp.text

        async with SessionLocal() as session:
            await set_tenant(session, tenant_a.id)
            record = await session.scalar(
                select(AttendanceDailyRecord).where(
                    AttendanceDailyRecord.tenant_id == tenant_a.id,
                    AttendanceDailyRecord.employee_id == UUID(emp_id),
                    AttendanceDailyRecord.calendar_date == cal,
                )
            )
            assert record is not None

        # Worker (ESS) calendar shows the record while the roster is published.
        worker_login = await client.post(
            "/api/v1/auth/login",
            json={"email": "worker1@northmill.example", "password": "ChangeMe-Worker-1"},
        )
        assert worker_login.status_code == 200, worker_login.text
        worker_headers = {"Authorization": f"Bearer {worker_login.json()['access_token']}"}

        cal_resp = await client.get(
            f"/api/v1/ess/calendar?start_date={cal.isoformat()}&end_date={cal.isoformat()}",
            headers=worker_headers,
        )
        assert cal_resp.status_code == 200, cal_resp.text
        assert any(row["calendar_date"] == cal.isoformat() for row in cal_resp.json())

        # Unpublish -> the attendance record must be hidden from ESS calendar.
        unp_resp = await client.post(
            "/api/v1/roster/unpublish",
            headers=headers,
            json={
                "start_date": cal.isoformat(),
                "end_date": cal.isoformat(),
                "employee_ids": [emp_id],
            },
        )
        assert unp_resp.status_code == 200, unp_resp.text
        assert unp_resp.json()["is_published"] is False

        cal_resp2 = await client.get(
            f"/api/v1/ess/calendar?start_date={cal.isoformat()}&end_date={cal.isoformat()}",
            headers=worker_headers,
        )
        assert cal_resp2.status_code == 200, cal_resp2.text
        assert all(row["calendar_date"] != cal.isoformat() for row in cal_resp2.json())

