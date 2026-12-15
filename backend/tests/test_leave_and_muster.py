from datetime import UTC, date, datetime
from decimal import Decimal
from uuid import uuid4

import pytest

from app.modules.attendance.engine.pairing import DailyPairingResult, SessionPairingResult
from app.modules.attendance.engine.rollup import evaluate_daily_rollup
from app.modules.leave.ledger import (
    balance,
    choose_sandwich_leave_type,
    leave_session_target,
    request_span,
    sandwich_outstanding,
    sandwiched_dates,
    split_shortfall,
)
from app.modules.muster.rows import muster_lines


def test_balance_is_the_sum_of_the_ledger() -> None:
    entries = [
        ("ACCRUAL", Decimal("12")),
        ("DEBIT", Decimal("1.5")),
        ("LOP", Decimal("0.5")),
        ("LAPSE", Decimal("1")),
        ("CREDIT", Decimal("0.5")),
    ]
    assert balance(entries) == Decimal("10.0")


def test_shortfall_becomes_loss_of_pay_unless_advance_is_allowed() -> None:
    assert split_shortfall(Decimal("1"), Decimal("2.5"), False) == (Decimal("1"), Decimal("1.5"))
    assert split_shortfall(Decimal("0"), Decimal("1"), False) == (Decimal("0"), Decimal("1"))
    assert split_shortfall(Decimal("1"), Decimal("2.5"), True) == (Decimal("2.5"), Decimal("0"))


def test_half_day_is_one_session_and_a_full_span_counts_inclusive_dates() -> None:
    day = date(2026, 11, 24)
    assert request_span(day, day, "FIRST_HALF") == Decimal("0.5")
    assert request_span(day, date(2026, 11, 26), "FULL") == Decimal("3")
    with pytest.raises(ValueError):
        request_span(day, date(2026, 11, 25), "SECOND_HALF")


def _pairing(worked: int, punches: int, single: bool) -> DailyPairingResult:
    start = datetime(2026, 11, 24, 3, 30, tzinfo=UTC)
    end = datetime(2026, 11, 24, 11, 30, tzinfo=UTC)
    session = SessionPairingResult(
        session_order=1,
        session_name="Day",
        scheduled_start=start,
        scheduled_end=end,
        scheduled_minutes=480,
        window_start=start,
        window_end=end,
        worked_minutes=worked,
        is_single_punch=single,
    )
    return DailyPairingResult(
        calendar_date="2026-11-24",
        is_rest_day=False,
        is_cancelled_paid=False,
        sessions=[session],
        total_scheduled_minutes=480,
        total_worked_minutes=worked,
        total_punches_matched=punches,
        has_single_punch=single,
    )


def test_approved_leave_targets_one_session_and_a_full_day_covers_both() -> None:
    assert leave_session_target("FIRST_HALF", None) == "FIRST_HALF"
    assert leave_session_target("FULL", None) == "BOTH"
    assert leave_session_target("SECOND_HALF", "FIRST_HALF") == "FIRST_HALF"
    assert leave_session_target("FULL", "BOTH") == "BOTH"


def test_one_punch_does_not_wipe_an_approved_leave_credit() -> None:
    full_day = evaluate_daily_rollup(_pairing(0, 1, True), session_target="BOTH")
    assert full_day.status == "PRESENT"
    assert full_day.worked_minutes == 480
    assert full_day.anomaly_code is None

    half_day = evaluate_daily_rollup(_pairing(0, 1, True), session_target="FIRST_HALF")
    assert half_day.status == "NEEDS_REVIEW"
    assert half_day.worked_minutes == 240
    assert half_day.anomaly_code == "LONE_PUNCH_ANOMALY"

    plain = evaluate_daily_rollup(_pairing(100, 1, True), session_target=None)
    assert plain.status == "NEEDS_REVIEW"
    assert plain.worked_minutes == 0


def test_sandwich_uses_the_leave_type_that_can_cover_the_day() -> None:
    casual = "cl"
    privilege = "pl"
    assert choose_sandwich_leave_type([(casual, Decimal("0"), False), (privilege, Decimal("5"), False)]) == privilege
    assert choose_sandwich_leave_type([(casual, Decimal("2"), False), (privilege, Decimal("12"), False)]) == privilege
    assert choose_sandwich_leave_type([(casual, Decimal("0"), True), (privilege, Decimal("0"), False)]) == casual
    assert choose_sandwich_leave_type([]) is None


def test_sandwich_outstanding_keeps_the_debit_and_nets_the_credit() -> None:
    assert sandwich_outstanding([("DEBIT", Decimal("1"))]) == (Decimal("1"), Decimal("0"))
    assert sandwich_outstanding(
        [("DEBIT", Decimal("1")), ("CREDIT", Decimal("1"))]
    ) == (Decimal("0"), Decimal("0"))
    assert sandwich_outstanding(
        [("LOP", Decimal("1")), ("LOP_REVERSAL", Decimal("1"))]
    ) == (Decimal("0"), Decimal("0"))
    assert balance([("DEBIT", Decimal("1")), ("CREDIT", Decimal("1")), ("LOP_REVERSAL", Decimal("1"))]) == Decimal("0")


class _CapPolicy:
    full_day_work_duration_minutes = 480
    half_day_work_duration_minutes = 240
    max_ot_minutes_per_day = 120
    ot_minimum_minutes = 0
    allow_overtime = True


def test_daily_cap_leaves_the_qualifying_minutes_for_approval() -> None:
    pairing = DailyPairingResult(
        calendar_date="2026-11-06",
        is_rest_day=False,
        is_cancelled_paid=False,
        total_scheduled_minutes=480,
        total_worked_minutes=660,
        total_punches_matched=2,
    )
    decision = evaluate_daily_rollup(pairing, policy=_CapPolicy())
    assert decision.overtime_minutes == 120
    assert decision.raw_overtime_minutes == 180


def test_sandwich_converts_the_gap_only_when_both_workdays_are_absent() -> None:
    friday = date(2026, 11, 20)
    saturday = date(2026, 11, 21)
    sunday = date(2026, 11, 22)
    monday = date(2026, 11, 23)
    gap = [
        (friday, "WORK", "ABSENT"),
        (saturday, "WEEKLY_OFF", "PRESENT"),
        (sunday, "HOLIDAY", "PRESENT"),
        (monday, "WORK", "ABSENT"),
    ]
    assert sandwiched_dates(gap) == [saturday, sunday]
    worked = gap[:-1] + [(monday, "WORK", "PRESENT")]
    assert sandwiched_dates(worked) == []


def test_muster_joins_attendance_and_leave_without_wages() -> None:
    employee_id = uuid4()
    day = date(2026, 11, 24)
    lines = muster_lines(
        [(employee_id, "E-1")],
        [(employee_id, day, "HALF_DAY", 240, 0, None)],
        [(employee_id, day, "CL", Decimal("0.5"), "SECOND_HALF")],
    )
    assert lines == [
        {
            "employee_id": str(employee_id),
            "employee_code": "E-1",
            "calendar_date": "2026-11-24",
            "attendance_status": "HALF_DAY",
            "worked_minutes": 240,
            "overtime_minutes": 0,
            "anomaly_code": None,
            "leave_type_code": "CL",
            "leave_days": "0.5",
            "leave_portion": "SECOND_HALF",
        }
    ]
    assert "wage" not in lines[0]
    assert "salary" not in lines[0]


@pytest.mark.asyncio
async def test_leave_type_and_holiday_update_and_delete():
    from sqlalchemy import select

    from app.core.database import MigrateSession
    from app.models.branch import Branch
    from app.models.iam import Tenant
    from app.modules.leave.service import (
        create_holiday,
        create_leave_type,
        delete_holiday,
        delete_leave_type,
        update_holiday,
        update_leave_type,
    )

    async with MigrateSession() as session:
        tenant = await session.scalar(select(Tenant).where(Tenant.subdomain == "northmill"))
        assert tenant is not None
        branch = await session.scalar(select(Branch).where(Branch.tenant_id == tenant.id, Branch.is_active.is_(True)))
        assert branch is not None

        code = f"TST{uuid4().hex[:4].upper()}"
        lt = await create_leave_type(session, tenant.id, code, "Test Leave", False, False)
        updated_lt = await update_leave_type(
            session,
            tenant.id,
            lt.id,
            name="Test Leave Updated",
            allow_negative_balance=True,
            sandwich_enabled=True,
        )
        assert updated_lt.name == "Test Leave Updated"
        assert updated_lt.allow_negative_balance is True
        assert updated_lt.sandwich_enabled is True
        await delete_leave_type(session, tenant.id, lt.id)

        hol_date = date(2099, 12, 25)
        hol = await create_holiday(session, tenant.id, branch.id, hol_date, "Test Holiday")
        updated_hol = await update_holiday(session, tenant.id, hol.id, name="Test Holiday Updated")
        assert updated_hol.name == "Test Holiday Updated"
        await delete_holiday(session, tenant.id, hol.id)
        await session.rollback()


@pytest.mark.asyncio
async def test_bulk_leave_credit_endpoint():
    import httpx
    from httpx import ASGITransport
    from sqlalchemy import select

    from app.core.database import MigrateSession
    from app.core.security import create_access_token
    from app.main import app
    from app.models.employee import Employee
    from app.models.iam import Tenant, User
    from app.models.leave import LeaveTransaction, LeaveType
    from app.modules.leave.service import create_leave_type

    credit_day = date(2098, 3, 17)
    async with MigrateSession() as session:
        tenant = await session.scalar(select(Tenant).where(Tenant.subdomain == "northmill"))
        assert tenant is not None
        admin_user = await session.scalar(
            select(User).where(User.tenant_id == tenant.id, User.email == "admin@northmill.example")
        )
        assert admin_user is not None
        employees = (
            await session.scalars(
                select(Employee).where(Employee.tenant_id == tenant.id, Employee.is_active.is_(True)).limit(2)
            )
        ).all()
        assert employees, "northmill has no active employee to credit"
        lt = await session.scalar(select(LeaveType).where(LeaveType.tenant_id == tenant.id))
        if lt is None:
            lt = await create_leave_type(
                session,
                tenant.id,
                f"BLK_{uuid4().hex[:4].upper()}",
                "Bulk Credit Test",
                False,
                False,
            )
            await session.commit()
        prior_ids = set(
            (
                await session.scalars(
                    select(LeaveTransaction.id).where(
                        LeaveTransaction.tenant_id == tenant.id,
                        LeaveTransaction.leave_type_id == lt.id,
                        LeaveTransaction.calendar_date == credit_day,
                        LeaveTransaction.employee_id.in_([emp.id for emp in employees]),
                    )
                )
            ).all()
        )
        headers = {"Authorization": f"Bearer {create_access_token(admin_user.id, tenant.id)}"}
        employee_ids = [emp.id for emp in employees]
        leave_type_id = lt.id
        tenant_id = tenant.id

    transport = ASGITransport(app=app)
    async with httpx.AsyncClient(transport=transport, base_url="http://test") as client:
        resp = await client.post(
            "/api/v1/leave/credits/bulk",
            headers=headers,
            json={
                "employee_ids": [str(emp_id) for emp_id in employee_ids],
                "leave_type_id": str(leave_type_id),
                "days": "2.0",
                "calendar_date": credit_day.isoformat(),
                "entry_type": "CREDIT",
            },
        )
        assert resp.status_code == 201, resp.text
        assert resp.json()["credited_count"] == len(employee_ids)

    async with MigrateSession() as session:
        credited = (
            await session.scalars(
                select(LeaveTransaction).where(
                    LeaveTransaction.tenant_id == tenant_id,
                    LeaveTransaction.leave_type_id == leave_type_id,
                    LeaveTransaction.calendar_date == credit_day,
                    LeaveTransaction.employee_id.in_(employee_ids),
                )
            )
        ).all()
        fresh = [row for row in credited if row.id not in prior_ids]
        assert sorted(row.employee_id for row in fresh) == sorted(employee_ids)
        for row in fresh:
            assert row.entry_type == "CREDIT"
            assert Decimal(row.days) == Decimal("2.0")


@pytest.mark.asyncio
async def test_unpaid_leave_type_and_holiday_flags():
    from sqlalchemy import select

    from app.core.database import MigrateSession
    from app.models.branch import Branch
    from app.models.employee import Employee
    from app.models.iam import Tenant, User
    from app.models.leave import LeaveTransaction
    from app.modules.leave.service import (
        create_holiday,
        create_leave_request,
        create_leave_type,
        delete_holiday,
        review_leave_request,
        update_holiday,
        update_leave_type,
    )

    async with MigrateSession() as session:
        tenant = await session.scalar(select(Tenant).where(Tenant.subdomain == "northmill"))
        assert tenant is not None
        branch = await session.scalar(select(Branch).where(Branch.tenant_id == tenant.id, Branch.is_active.is_(True)))
        emp = await session.scalar(select(Employee).where(Employee.tenant_id == tenant.id, Employee.is_active.is_(True)))
        user = await session.scalar(select(User).where(User.tenant_id == tenant.id, User.is_active.is_(True)))
        assert branch is not None and emp is not None and user is not None

        lt = await create_leave_type(
            session, tenant.id, f"LWP_{uuid4().hex[:4].upper()}", "Leave Without Pay", False, False, is_paid=False
        )
        assert lt.is_paid is False
        req = await create_leave_request(
            session, tenant.id, emp.id, lt.id, date(2099, 1, 10), date(2099, 1, 10), "FULL", "Personal unpaid day"
        )
        reviewed = await review_leave_request(session, tenant.id, req.id, user.id, True, "Approved LOP")
        assert reviewed.status == "APPROVED"
        tx = await session.scalar(select(LeaveTransaction).where(LeaveTransaction.request_id == req.id))
        assert tx is not None and tx.entry_type == "LOP"

        lt_updated = await update_leave_type(session, tenant.id, lt.id, is_paid=True)
        assert lt_updated.is_paid is True

        hol = await create_holiday(session, tenant.id, branch.id, date(2099, 1, 20), "Optional Day", is_paid=False)
        assert hol.is_paid is False
        hol_updated = await update_holiday(session, tenant.id, hol.id, is_paid=True)
        assert hol_updated.is_paid is True
        await delete_holiday(session, tenant.id, hol.id)
        await session.rollback()


@pytest.mark.asyncio
async def test_get_holiday_by_id_endpoint():
    import httpx
    from httpx import ASGITransport
    from sqlalchemy import select

    from app.core.database import MigrateSession
    from app.core.security import create_access_token
    from app.main import app
    from app.models.branch import Branch
    from app.models.iam import Tenant, User

    async with MigrateSession() as session:
        tenant = await session.scalar(select(Tenant).where(Tenant.subdomain == "northmill"))
        assert tenant is not None
        branch = await session.scalar(select(Branch).where(Branch.tenant_id == tenant.id, Branch.is_active.is_(True)))
        admin_user = await session.scalar(
            select(User).where(User.tenant_id == tenant.id, User.email == "admin@northmill.example")
        )
        assert branch is not None and admin_user is not None
        token = create_access_token(admin_user.id, tenant.id)

    headers = {"Authorization": f"Bearer {token}"}
    async with httpx.AsyncClient(transport=ASGITransport(app=app), base_url="http://test") as client:
        create_resp = await client.post(
            "/api/v1/leave/holidays",
            headers=headers,
            json={
                "branch_id": str(branch.id),
                "calendar_date": "2099-11-14",
                "name": "API Get Holiday",
                "is_paid": True,
            },
        )
        assert create_resp.status_code == 201
        holiday_id = create_resp.json()["id"]

        get_resp = await client.get(f"/api/v1/leave/holidays/{holiday_id}", headers=headers)
        assert get_resp.status_code == 200
        assert get_resp.json()["id"] == holiday_id
        assert get_resp.json()["name"] == "API Get Holiday"

        patch_resp = await client.patch(
            f"/api/v1/leave/holidays/{holiday_id}",
            headers=headers,
            json={"calendar_date": "2099-11-15", "name": "API Edited Holiday"},
        )
        assert patch_resp.status_code == 200, patch_resp.text
        assert patch_resp.json()["calendar_date"] == "2099-11-15"
        assert patch_resp.json()["name"] == "API Edited Holiday"

        del_resp = await client.delete(f"/api/v1/leave/holidays/{holiday_id}", headers=headers)
        assert del_resp.status_code == 204

        missing_resp = await client.get(f"/api/v1/leave/holidays/{holiday_id}", headers=headers)
        assert missing_resp.status_code == 404

        lt_code = f"DLT_{uuid4().hex[:4].upper()}"
        lt_create = await client.post(
            "/api/v1/leave/types",
            headers=headers,
            json={"code": lt_code, "name": "Deletable Leave Type"},
        )
        assert lt_create.status_code == 201, lt_create.text
        lt_id = lt_create.json()["id"]

        lt_del = await client.delete(f"/api/v1/leave/types/{lt_id}", headers=headers)
        assert lt_del.status_code == 204
