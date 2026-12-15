"""Tests for the three high-severity correctness fixes:

1. Sandwich gap UNKNOWN handling + reversal when a day flips ABSENT -> non-ABSENT.
2. Overtime daily/quarterly caps enforced for auto-approval (shared with manual).
3. Regularization punch_direction ('IN' for requested_in, 'OUT' for requested_out).
"""

from datetime import UTC, date, datetime
from decimal import Decimal
from uuid import uuid4

import pytest
from sqlalchemy import select

from app.core.database import MigrateSession, SessionLocal, set_tenant
from app.core.errors import ProblemError
from app.models.attendance import AttendanceDailyRecord
from app.models.employee import Employee
from app.models.iam import Tenant, User
from app.models.leave import LeaveTransaction, LeaveType
from app.models.overtime import OvertimeRecord
from app.models.policy import PolicyMaster
from app.models.punch import PunchEvent, RawEnvelope
from app.models.roster import DatedShiftInstance
from app.models.shift import ShiftTemplate
from app.modules.attendance.service import calculate_and_save_daily_attendance
from app.modules.leave.ledger import sandwiched_dates
from app.modules.leave.service import reverse_sandwich_gap
from app.modules.overtime.service import approve_overtime
from app.modules.regularizations.service import create_request, review_request


# ---------------------------------------------------------------------------
# helpers
# ---------------------------------------------------------------------------

async def _tenant() -> Tenant:
    async with MigrateSession() as session:
        row = await session.scalar(select(Tenant).where(Tenant.subdomain == "northmill"))
    assert row is not None, "northmill tenant must be seeded"
    return row


async def _branch(session, tenant_id) -> object:
    from app.models.branch import Branch

    row = await session.scalar(select(Branch).where(Branch.tenant_id == tenant_id, Branch.is_active.is_(True)))
    assert row is not None
    return row


async def _make_employee(session, tenant_id, code: str) -> Employee:
    branch = await _branch(session, tenant_id)
    emp = Employee(
        id=uuid4(),
        tenant_id=tenant_id,
        branch_id=branch.id,
        employee_code=code,
        full_name="Test Employee",
        date_of_joining=date(2026, 1, 1),
        is_active=True,
        created_at=datetime.now(UTC),
        updated_at=datetime.now(UTC),
    )
    session.add(emp)
    await session.flush()
    return emp


async def _create_policy_row(session, tenant_id, **kwargs) -> PolicyMaster:
    now = datetime.now(UTC)
    defaults = dict(
        code=f"POL_{uuid4().hex[:8].upper()}",
        name="Test Policy",
        half_day_work_duration_minutes=240,
        full_day_work_duration_minutes=480,
        is_active=True,
        allow_overtime=True,
        ot_multiplier=Decimal("1.50"),
        ot_minimum_minutes=30,
        overtime_auto_approval_enabled=True,
        ot_approval_mode="AUTO_APPROVE_ALL",
        max_ot_minutes_per_day=None,
        quarterly_ot_cap_minutes=None,
        comp_off_minutes_per_day=None,
        late_penalty_action="WARNING",
        max_free_lates_per_month=3,
    )
    defaults.update(kwargs)
    pol = PolicyMaster(id=uuid4(), tenant_id=tenant_id, created_at=now, updated_at=now, **defaults)
    session.add(pol)
    await session.flush()
    return pol


async def _create_shift_template(session, tenant_id, code: str) -> ShiftTemplate:
    now = datetime.now(UTC)
    tpl = ShiftTemplate(
        id=uuid4(),
        tenant_id=tenant_id,
        code=code,
        name="Test Shift",
        shift_type="FIXED",
        created_at=now,
        updated_at=now,
    )
    session.add(tpl)
    await session.flush()
    return tpl


async def _create_shift_instance(
    session, tenant_id, employee_id, template: ShiftTemplate, day: date, is_rest: bool = False
) -> DatedShiftInstance:
    now = datetime.now(UTC)
    sessions = [] if is_rest else [
        {
            "session_order": 1,
            "start_time": "09:00:00",
            "end_time": "18:00:00",
            "pre_window_minutes": 60,
            "post_window_minutes": 120,
            "min_presence_ratio": 0.5,
            "break_duration_minutes": 0,
            "is_overnight": False,
            "name": "Day",
        }
    ]
    inst = DatedShiftInstance(
        id=uuid4(),
        tenant_id=tenant_id,
        employee_id=employee_id,
        calendar_date=day,
        shift_template_id=template.id,
        status="SCHEDULED",
        resolution_mode="DIRECT_ASSIGNMENT",
        sessions=sessions,
        is_rest_day=is_rest,
        created_at=now,
        updated_at=now,
    )
    session.add(inst)
    await session.flush()
    return inst


async def _create_punches(session, tenant_id, employee_id, times: list[datetime]) -> RawEnvelope:
    env = RawEnvelope(
        id=uuid4(),
        tenant_id=tenant_id,
        source="TEST",
        raw_payload={},
        payload_hash=f"hash_{uuid4().hex[:8]}",
        received_at=datetime.now(UTC),
    )
    session.add(env)
    await session.flush()
    for p in times:
        session.add(
            PunchEvent(
                id=uuid4(),
                tenant_id=tenant_id,
                raw_envelope_id=env.id,
                employee_id=employee_id,
                punch_time=p,
                source="TEST",
                status="ACTIVE",
                created_at=datetime.now(UTC),
            )
        )
    await session.flush()
    return env


async def _sandwich_txns(session, tenant_id, employee_id):
    return (
        await session.scalars(
            select(LeaveTransaction).where(
                LeaveTransaction.tenant_id == tenant_id,
                LeaveTransaction.employee_id == employee_id,
                LeaveTransaction.source == "SANDWICH",
            )
        )
    ).all()


async def _sandwich_balance(session, tenant_id, employee_id, leave_type_id: str) -> Decimal:
    txns = (
        await session.scalars(
            select(LeaveTransaction).where(
                LeaveTransaction.tenant_id == tenant_id,
                LeaveTransaction.employee_id == employee_id,
                LeaveTransaction.leave_type_id == leave_type_id,
            )
        )
    ).all()
    from app.modules.leave.ledger import balance

    return balance([(t.entry_type, t.days) for t in txns])


# ---------------------------------------------------------------------------
# Fix 1: sandwich UNKNOWN handling + reversal
# ---------------------------------------------------------------------------


def test_sandwich_unknown_workday_never_bounds_a_gap() -> None:
    """UNKNOWN (no attendance record) workdays never bracket a sandwich gap."""
    fri = date(2026, 11, 6)
    sat = date(2026, 11, 7)
    mon = date(2026, 11, 9)
    # Saturday weekly-off flanked by Friday ABSENT and Monday UNKNOWN (no record).
    days = [
        (fri, "WORK", "ABSENT"),
        (sat, "WEEKLY_OFF", ""),
        (mon, "WORK", "UNKNOWN"),
    ]
    assert sandwiched_dates(days) == []

    # Monday ABSENT -> Saturday becomes sandwiched.
    days[2] = (mon, "WORK", "ABSENT")
    assert sandwiched_dates(days) == [sat]


@pytest.mark.asyncio
async def test_sandwich_reverse_when_absent_becomes_present():
    """Posting a sandwich debit on a weekly off, then flipping the bounding day
    ABSENT -> PRESENT, posts a CREDIT. The debit stays and the balance returns to zero."""
    async with SessionLocal() as session:
        await set_tenant(session, tenant_id := (await _tenant()).id)
        emp = await _make_employee(session, tenant_id, f"SW_{uuid4().hex[:6].upper()}")
        lt = await session.scalar(
            select(LeaveType).where(LeaveType.tenant_id == tenant_id, LeaveType.code == "SWCL")
        )
        if lt is None:
            lt = LeaveType(
                id=uuid4(),
                tenant_id=tenant_id,
                code="SWCL",
                name="Sandwich Casual Leave",
                allow_negative_balance=True,
                sandwich_enabled=True,
            )
            session.add(lt)
            await session.flush()
        tpl = await _create_shift_template(session, tenant_id, f"SWSH_{uuid4().hex[:4].upper()}")
        d_fri = date(2026, 11, 6)
        d_sat = date(2026, 11, 7)
        d_sun = date(2026, 11, 8)
        d_mon = date(2026, 11, 9)
        await _create_shift_instance(session, tenant_id, emp.id, tpl, d_fri, is_rest=False)
        await _create_shift_instance(session, tenant_id, emp.id, tpl, d_sat, is_rest=True)
        await _create_shift_instance(session, tenant_id, emp.id, tpl, d_sun, is_rest=True)
        await _create_shift_instance(session, tenant_id, emp.id, tpl, d_mon, is_rest=False)
        await session.commit()

        # Friday ABSENT (no punches): Monday has no record yet, so the weekend is not sandwiched.
        await set_tenant(session, tenant_id)
        rec1, _ = await calculate_and_save_daily_attendance(
            session=session, tenant_id=tenant_id, employee_id=emp.id, calendar_date=d_fri
        )
        assert rec1.status == "ABSENT"
        await session.commit()

        # Monday ABSENT: now Sat+Sun are sandwiched between two ABSENT workdays -> debits posted.
        await set_tenant(session, tenant_id)
        rec2, _ = await calculate_and_save_daily_attendance(
            session=session, tenant_id=tenant_id, employee_id=emp.id, calendar_date=d_mon
        )
        assert rec2.status == "ABSENT"
        await session.commit()

        await set_tenant(session, tenant_id)
        debit_before = [
            t
            for t in await _sandwich_txns(session, tenant_id, emp.id)
            if t.calendar_date in (d_sat, d_sun)
        ]
        assert len(debit_before) == 2, "expected sandwich debits on both weekend days"
        assert all(t.entry_type == "DEBIT" for t in debit_before)

        # Recalculate Friday WITH punches -> PRESENT. The previous ABSENT record must
        # trigger reversal of the weekend sandwich debits (no longer sandwiched).
        await _create_punches(
            session,
            tenant_id,
            emp.id,
            [datetime(2026, 11, 6, 3, 30, tzinfo=UTC), datetime(2026, 11, 6, 13, 30, tzinfo=UTC)],
        )
        await session.commit()
        await set_tenant(session, tenant_id)
        rec3, _ = await calculate_and_save_daily_attendance(
            session=session, tenant_id=tenant_id, employee_id=emp.id, calendar_date=d_fri
        )
        assert rec3.status == "PRESENT"
        await session.commit()

        await set_tenant(session, tenant_id)
        weekend_after = [
            t
            for t in await _sandwich_txns(session, tenant_id, emp.id)
            if t.calendar_date in (d_sat, d_sun)
        ]
        debits = [t for t in weekend_after if t.entry_type == "DEBIT"]
        credits = [t for t in weekend_after if t.entry_type == "CREDIT"]
        assert len(debits) == 2, "the original sandwich debits stay in the ledger"
        assert {t.calendar_date for t in credits} == {d_sat, d_sun}
        assert await _sandwich_balance(session, tenant_id, emp.id, str(lt.id)) == Decimal("0")


@pytest.mark.asyncio
async def test_reverse_sandwich_gap_directly():
    """reverse_sandwich_gap posts a CREDIT for each sandwich debit that is no longer sandwiched."""
    async with SessionLocal() as session:
        await set_tenant(session, tenant_id := (await _tenant()).id)
        emp = await _make_employee(session, tenant_id, f"SW2_{uuid4().hex[:6].upper()}")
        lt = await session.scalar(
            select(LeaveType).where(LeaveType.tenant_id == tenant_id, LeaveType.code == "SW2L")
        )
        if lt is None:
            lt = LeaveType(
                id=uuid4(),
                tenant_id=tenant_id,
                code="SW2L",
                name="Sandwich Leave 2",
                allow_negative_balance=True,
                sandwich_enabled=True,
            )
            session.add(lt)
            await session.flush()
        tpl = await _create_shift_template(session, tenant_id, f"SW2SH_{uuid4().hex[:4].upper()}")
        d_fri = date(2026, 11, 6)
        d_sat = date(2026, 11, 7)
        d_sun = date(2026, 11, 8)
        d_mon = date(2026, 11, 9)
        await _create_shift_instance(session, tenant_id, emp.id, tpl, d_fri, is_rest=False)
        await _create_shift_instance(session, tenant_id, emp.id, tpl, d_sat, is_rest=True)
        await _create_shift_instance(session, tenant_id, emp.id, tpl, d_sun, is_rest=True)
        await _create_shift_instance(session, tenant_id, emp.id, tpl, d_mon, is_rest=False)
        await session.commit()

        await set_tenant(session, tenant_id)
        await calculate_and_save_daily_attendance(
            session=session, tenant_id=tenant_id, employee_id=emp.id, calendar_date=d_fri
        )
        await set_tenant(session, tenant_id)
        await calculate_and_save_daily_attendance(
            session=session, tenant_id=tenant_id, employee_id=emp.id, calendar_date=d_mon
        )
        await session.commit()

        await set_tenant(session, tenant_id)
        weekend = (d_sat, d_sun)
        await set_tenant(session, tenant_id)
        assert (
            len(
                [
                    t
                    for t in await _sandwich_txns(session, tenant_id, emp.id)
                    if t.calendar_date in weekend
                ]
            )
            == 2
        )

        # Mark Friday PRESENT directly (bypassing the auto-reversal in the rollup) so we
        # can exercise reverse_sandwich_gap in isolation.
        friday_rec = await session.scalar(
            select(AttendanceDailyRecord).where(
                AttendanceDailyRecord.tenant_id == tenant_id,
                AttendanceDailyRecord.employee_id == emp.id,
                AttendanceDailyRecord.calendar_date == d_fri,
            )
        )
        assert friday_rec is not None
        friday_rec.status = "PRESENT"
        await session.flush()
        await session.commit()

        # Friday is no longer absent -> the weekend is no longer sandwiched -> reverse.
        await set_tenant(session, tenant_id)
        reversed_dates = await reverse_sandwich_gap(session, tenant_id, emp.id, d_fri)
        await session.commit()
        assert d_sat in reversed_dates and d_sun in reversed_dates
        # commit clears the transaction-local tenant, so the ledger read needs it again.
        await set_tenant(session, tenant_id)
        remaining = [
            t for t in await _sandwich_txns(session, tenant_id, emp.id) if t.calendar_date in weekend
        ]
        assert len([t for t in remaining if t.entry_type == "DEBIT"]) == 2
        assert {t.calendar_date for t in remaining if t.entry_type == "CREDIT"} == set(weekend)
        await set_tenant(session, tenant_id)
        again = await reverse_sandwich_gap(session, tenant_id, emp.id, d_fri)
        await session.commit()
        assert again == []
        await set_tenant(session, tenant_id)
        after_second = [
            t for t in await _sandwich_txns(session, tenant_id, emp.id) if t.calendar_date in weekend
        ]
        assert len([t for t in after_second if t.entry_type == "CREDIT"]) == 2


# ---------------------------------------------------------------------------
# Fix 2: overtime daily/quarterly caps for auto-approval
# ---------------------------------------------------------------------------


@pytest.mark.asyncio
async def test_auto_approval_respects_daily_cap():
    """Auto-approved overtime exceeding max_ot_minutes_per_day stays UNREVIEWED."""
    async with SessionLocal() as session:
        await set_tenant(session, tenant_id := (await _tenant()).id)
        emp = await _make_employee(session, tenant_id, f"OTC_{uuid4().hex[:6].upper()}")
        pol = await _create_policy_row(
            session,
            tenant_id,
            code=f"OTC_{uuid4().hex[:6].upper()}",
            max_ot_minutes_per_day=60,
            quarterly_ot_cap_minutes=None,
        )
        from app.modules.employees.repository import get_employee_by_id

        emp = await get_employee_by_id(session, tenant_id, emp.id)
        emp.policy_id = pol.id
        await session.flush()
        tpl = await _create_shift_template(session, tenant_id, f"OTCSH_{uuid4().hex[:4].upper()}")
        d = date(2026, 11, 6)
        await _create_shift_instance(session, tenant_id, emp.id, tpl, d, is_rest=False)
        # 09:00 -> 20:00 on a 09:00-18:00 shift is 660m worked vs 540m scheduled.
        # That is 120m of overtime, over the 60m daily cap.
        await _create_punches(
            session,
            tenant_id,
            emp.id,
            [datetime(2026, 11, 6, 3, 30, tzinfo=UTC), datetime(2026, 11, 6, 14, 30, tzinfo=UTC)],
        )
        await session.commit()
        await set_tenant(session, tenant_id)
        rec, _trace = await calculate_and_save_daily_attendance(
            session=session, tenant_id=tenant_id, employee_id=emp.id, calendar_date=d
        )
        await session.commit()
        # The attendance row stores the capped payable minutes. The ledger still
        # sees the 120 minutes that qualified, which is over the 60 minute cap.
        assert rec.overtime_minutes == 60
        await set_tenant(session, tenant_id)
        ot = await session.scalar(
            select(OvertimeRecord).where(OvertimeRecord.attendance_record_id == rec.id)
        )
        assert ot is not None
        assert ot.raw_overtime_minutes == 120
        assert ot.status == "UNREVIEWED"
        assert ot.approved_overtime_minutes == 0


@pytest.mark.asyncio
async def test_auto_approval_respects_quarterly_cap():
    """Auto-approved overtime exceeding the quarterly cap stays UNREVIEWED."""
    async with SessionLocal() as session:
        await set_tenant(session, tenant_id := (await _tenant()).id)
        emp = await _make_employee(session, tenant_id, f"OTQ_{uuid4().hex[:6].upper()}")
        pol = await _create_policy_row(
            session,
            tenant_id,
            code=f"OTQ_{uuid4().hex[:6].upper()}",
            max_ot_minutes_per_day=None,
            quarterly_ot_cap_minutes=600,
        )
        from app.modules.employees.repository import get_employee_by_id

        emp = await get_employee_by_id(session, tenant_id, emp.id)
        emp.policy_id = pol.id
        await session.flush()
        tpl = await _create_shift_template(session, tenant_id, f"OTQSH_{uuid4().hex[:4].upper()}")
        d1 = date(2026, 11, 2)
        d2 = date(2026, 11, 3)
        await _create_shift_instance(session, tenant_id, emp.id, tpl, d1, is_rest=False)
        await _create_shift_instance(session, tenant_id, emp.id, tpl, d2, is_rest=False)
        await session.commit()

        # Existing approved OT in Q4: 540m (leaves 60m of the 600m cap).
        existing_id = uuid4()
        att_existing_id = uuid4()
        att_existing = AttendanceDailyRecord(
            id=att_existing_id,
            tenant_id=tenant_id,
            employee_id=emp.id,
            calendar_date=d1,
            status="PRESENT",
            worked_duration_minutes=540,
            scheduled_duration_minutes=480,
            worked_ratio=Decimal("1.125"),
            late_minutes=0,
            early_departure_minutes=0,
            overtime_minutes=540,
            is_single_punch=False,
            anomaly_code=None,
            created_at=datetime.now(UTC),
            updated_at=datetime.now(UTC),
        )
        await set_tenant(session, tenant_id)
        session.add(att_existing)
        await session.flush()
        ot_existing = OvertimeRecord(
            id=existing_id,
            tenant_id=tenant_id,
            employee_id=emp.id,
            attendance_record_id=att_existing_id,
            overtime_date=d1,
            raw_overtime_minutes=540,
            approved_overtime_minutes=540,
            status="APPROVED_FOR_PAY",
            rate_multiplier=Decimal("1.50"),
            created_at=datetime.now(UTC),
            updated_at=datetime.now(UTC),
        )
        await set_tenant(session, tenant_id)
        session.add(ot_existing)
        await session.commit()
        await set_tenant(session, tenant_id)

        # d2: 660m worked vs 480m scheduled => 180m OT; 540 + 180 = 720 > 600 cap.
        await _create_punches(
            session,
            tenant_id,
            emp.id,
            [datetime(2026, 11, 3, 3, 30, tzinfo=UTC), datetime(2026, 11, 3, 14, 30, tzinfo=UTC)],
        )
        await session.commit()
        await set_tenant(session, tenant_id)
        rec, _trace = await calculate_and_save_daily_attendance(
            session=session, tenant_id=tenant_id, employee_id=emp.id, calendar_date=d2
        )
        await session.commit()
        await set_tenant(session, tenant_id)
        ot = await session.scalar(
            select(OvertimeRecord).where(OvertimeRecord.attendance_record_id == rec.id)
        )
        assert ot is not None
        assert ot.status == "UNREVIEWED"
        assert ot.approved_overtime_minutes == 0


@pytest.mark.asyncio
async def test_manual_approve_overtime_uses_shared_cap_helper():
    """validate_ot_caps is the shared helper used by approve_overtime (manual)."""
    async with SessionLocal() as session:
        await set_tenant(session, tenant_id := (await _tenant()).id)
        emp = await _make_employee(session, tenant_id, f"OTM_{uuid4().hex[:6].upper()}")
        pol = await _create_policy_row(
            session,
            tenant_id,
            code=f"OTM_{uuid4().hex[:6].upper()}",
            max_ot_minutes_per_day=60,
        )
        from app.modules.employees.repository import get_employee_by_id

        emp = await get_employee_by_id(session, tenant_id, emp.id)
        emp.policy_id = pol.id
        await session.flush()
        d = date(2026, 11, 6)
        att = AttendanceDailyRecord(
            id=uuid4(),
            tenant_id=tenant_id,
            employee_id=emp.id,
            calendar_date=d,
            status="PRESENT",
            worked_duration_minutes=540,
            scheduled_duration_minutes=480,
            worked_ratio=Decimal("1.0"),
            late_minutes=0,
            early_departure_minutes=0,
            overtime_minutes=120,
            is_single_punch=False,
            anomaly_code=None,
            created_at=datetime.now(UTC),
            updated_at=datetime.now(UTC),
        )
        session.add(att)
        await session.flush()
        ot = OvertimeRecord(
            id=uuid4(),
            tenant_id=tenant_id,
            employee_id=emp.id,
            attendance_record_id=att.id,
            overtime_date=d,
            raw_overtime_minutes=120,
            approved_overtime_minutes=0,
            status="UNREVIEWED",
            rate_multiplier=Decimal("1.50"),
            created_at=datetime.now(UTC),
            updated_at=datetime.now(UTC),
        )
        session.add(ot)
        await session.commit()
        await set_tenant(session, tenant_id)
        admin_user = await session.scalar(select(User).where(User.tenant_id == tenant_id).limit(1))
        assert admin_user is not None

        # 120 > daily cap 60 -> manual approval must be rejected by the shared helper.
        with pytest.raises(ProblemError) as exc:
            await approve_overtime(
                session, tenant_id, ot.id, approved_minutes=120, supervisor_id=admin_user.id
            )
        assert exc.value.status == 422
        assert "daily overtime cap" in exc.value.detail

        # Within cap -> succeeds.
        approved = await approve_overtime(
            session, tenant_id, ot.id, approved_minutes=60, supervisor_id=admin_user.id
        )
        assert approved.status == "APPROVED_FOR_PAY"
        assert approved.approved_overtime_minutes == 60


# ---------------------------------------------------------------------------
# Fix 3: regularization punch_direction
# ---------------------------------------------------------------------------


@pytest.mark.asyncio
async def test_regularization_punch_direction_in_and_out():
    """requested_in -> punch_direction IN, requested_out -> punch_direction OUT."""
    async with SessionLocal() as session:
        await set_tenant(session, tenant_id := (await _tenant()).id)
        emp = await _make_employee(session, tenant_id, f"REG_{uuid4().hex[:6].upper()}")
        tpl = await _create_shift_template(session, tenant_id, f"REGSH_{uuid4().hex[:4].upper()}")
        d = date(2026, 11, 6)
        await _create_shift_instance(session, tenant_id, emp.id, tpl, d, is_rest=False)
        await session.commit()

        await set_tenant(session, tenant_id)
        req_in = datetime(2026, 11, 6, 3, 30, tzinfo=UTC)   # 09:30
        req_out = datetime(2026, 11, 6, 11, 30, tzinfo=UTC)  # 17:30
        req = await create_request(
            session,
            tenant_id,
            emp.id,
            d,
            request_type="BOTH",
            requested_in=req_in,
            requested_out=req_out,
            reason="Missed punches",
        )
        await session.commit()
        await set_tenant(session, tenant_id)
        admin_user = await session.scalar(select(User).where(User.tenant_id == tenant_id).limit(1))
        assert admin_user is not None

        reviewed = await review_request(
            session, tenant_id, req.id, approver_user_id=admin_user.id, approve=True, comment="ok"
        )
        assert reviewed.status == "APPROVED"
        await session.commit()

        await set_tenant(session, tenant_id)
        events = (
            await session.scalars(
                select(PunchEvent).where(
                    PunchEvent.tenant_id == tenant_id,
                    PunchEvent.employee_id == emp.id,
                    PunchEvent.source == "REGULARIZATION",
                )
            )
        ).all()
        by_time = {e.punch_time: e.punch_direction for e in events}
        assert by_time[req_in] == "IN"
        assert by_time[req_out] == "OUT"
