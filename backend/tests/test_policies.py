from datetime import UTC, date, datetime, time, timedelta
from decimal import Decimal
from uuid import uuid4

import httpx
import pytest
from httpx import ASGITransport
from sqlalchemy import select

from app.core.database import MigrateSession, SessionLocal, set_tenant
from app.core.errors import ProblemError
from app.main import app
from app.models.iam import Tenant
from app.models.policy import PolicyMaster
from app.models.punch import PunchEvent
from app.modules.attendance.engine.contracts import SessionWindow, ShiftInstanceContract
from app.modules.attendance.engine.pairing import pair_punches_for_shift
from app.modules.attendance.engine.rollup import evaluate_daily_rollup
from app.modules.policies.schemas import PolicyCreate, PolicyUpdate
from app.modules.policies.service import (
    create_policy,
    delete_policy,
    get_policy,
    list_policies,
    update_policy,
)


@pytest.fixture
async def seeded_tenants() -> tuple[Tenant, Tenant]:
    async with MigrateSession() as session:
        tenant_a = await session.scalar(select(Tenant).where(Tenant.subdomain == "northmill"))
        tenant_b = await session.scalar(select(Tenant).where(Tenant.subdomain == "southmill"))
        assert tenant_a and tenant_b, "Database must be seeded with northmill and southmill"
        return tenant_a, tenant_b


@pytest.mark.asyncio
async def test_policy_crud_and_validation(seeded_tenants: tuple[Tenant, Tenant]):
    """1. Policy CRUD & Validation: Verify creating, reading, updating, and deleting policies."""
    tenant_a, _ = seeded_tenants

    async with SessionLocal() as session:
        await set_tenant(session, tenant_a.id)

        # 1. Validation error: half_cutoff >= absent_cutoff
        with pytest.raises(ValueError, match="half_day_late_cutoff_minutes must be strictly less"):
            PolicyCreate(
                code="INVALID_CUTOFF",
                name="Invalid Cutoff",
                half_day_late_cutoff_minutes=120,
                absent_late_cutoff_minutes=120,
            )

        # 3. Create valid policy
        pol = await create_policy(
            session,
            tenant_a.id,
            PolicyCreate(
                code=f"POL_{uuid4().hex[:6].upper()}",
                name="Engineering Attendance Policy",
                description="Engineering unit attendance policy",
                late_arrival_allow_minutes=15,
                early_departure_allow_minutes=10,
                half_day_late_cutoff_minutes=90,
                absent_late_cutoff_minutes=180,
                ot_minimum_minutes=30,
                ot_multiplier=Decimal("1.50"),
                max_ot_minutes_per_day=120,
            ),
        )
        await session.commit()
        pol_id = pol.id

    async with SessionLocal() as session:
        await set_tenant(session, tenant_a.id)

        # 4. Read policy
        fetched = await get_policy(session, tenant_a.id, pol_id)
        assert fetched.name == "Engineering Attendance Policy"
        assert fetched.late_arrival_allow_minutes == 15
        assert fetched.ot_multiplier == Decimal("1.50")

        # 5. List policies
        all_pols = await list_policies(session, tenant_a.id)
        assert any(p.id == pol_id for p in all_pols)

        # 6. Update policy
        updated = await update_policy(
            session,
            tenant_a.id,
            pol_id,
            PolicyUpdate(name="Engineering Policy Updated", late_arrival_allow_minutes=20),
        )
        await session.commit()
        await set_tenant(session, tenant_a.id)
        assert updated.name == "Engineering Policy Updated"
        assert updated.late_arrival_allow_minutes == 20

        # 7. Delete unused policy (hard delete). It should no longer exist.
        await delete_policy(session, tenant_a.id, pol_id)
        await session.commit()
        await set_tenant(session, tenant_a.id)

        with pytest.raises(ProblemError) as exc_info:
            await get_policy(session, tenant_a.id, pol_id)
        assert exc_info.value.status == 404


@pytest.mark.asyncio
async def test_shift_template_linkage_and_delete_protection(seeded_tenants: tuple[Tenant, Tenant]):
    """2. Shift Template Linkage & Delete Protection:

    Verify shift template foreign key linkage, and policy deletion is prevented while in use.
    """
    tenant_a, _ = seeded_tenants

    async with SessionLocal() as session:
        await set_tenant(session, tenant_a.id)

        # Create policy
        pol = await create_policy(
            session,
            tenant_a.id,
            PolicyCreate(
                code=f"POL_LINK_{uuid4().hex[:6].upper()}",
                name="Linkage Test Policy",
                late_arrival_allow_minutes=19,
                early_departure_allow_minutes=7,
            ),
        )
        await session.commit()
        await set_tenant(session, tenant_a.id)
        pol_id = pol.id

        # Create employee referencing policy
        from app.models.branch import Branch
        from app.models.department import Department
        from app.models.employee import Employee
        from app.modules.employees.schemas import EmployeeCreate
        from app.modules.employees.service import create_employee
        branch = await session.scalar(select(Branch).where(Branch.tenant_id == tenant_a.id))
        dept = await session.scalar(
            select(Department).where(
                Department.tenant_id == tenant_a.id,
                Department.branch_id == branch.id,
            )
        )
        emp = await create_employee(
            session,
            tenant_a.id,
            EmployeeCreate(
                employee_code=f"EMP_POL_{uuid4().hex[:6].upper()}",
                full_name="Policy Linked Employee",
                branch_id=branch.id,
                department_id=dept.id if dept else None,
                date_of_joining=date(2026, 1, 1),
                policy_id=pol_id,
            ),
        )
        await session.commit()
        await set_tenant(session, tenant_a.id)
        assert emp.policy_id == pol_id

        # A linked policy cannot be deleted (409). The employee link and the policy row stay.
        with pytest.raises(ProblemError) as exc_del:
            await delete_policy(session, tenant_a.id, pol_id)
        assert exc_del.value.status == 409
        await session.rollback()
        await set_tenant(session, tenant_a.id)
        still_there = await get_policy(session, tenant_a.id, pol_id)
        assert still_there.id == pol_id
        linked = await session.get(Employee, emp.id)
        assert linked is not None
        assert linked.policy_id == pol_id


@pytest.mark.asyncio
async def test_negative_rls_isolation(seeded_tenants: tuple[Tenant, Tenant]):
    """3. Negative RLS Isolation: Tenant A cannot read, update, or link Tenant B's policies."""
    tenant_a, tenant_b = seeded_tenants

    # Step 1: Create policy in Tenant A
    async with SessionLocal() as session_a:
        await set_tenant(session_a, tenant_a.id)
        pol_a = await create_policy(
            session_a,
            tenant_a.id,
            PolicyCreate(
                code=f"POL_A_{uuid4().hex[:6].upper()}",
                name="Secret Policy A",
                late_arrival_allow_minutes=7,
                early_arrival_ignore_minutes=1,
            ),
        )
        await session_a.commit()
        pol_a_id = pol_a.id

    # Step 2: In Tenant B context, verify total isolation
    async with SessionLocal() as session_b:
        await set_tenant(session_b, tenant_b.id)

        # Cannot get Tenant A's policy -> 404
        with pytest.raises(ProblemError) as exc_info:
            await get_policy(session_b, tenant_b.id, pol_a_id)
        assert exc_info.value.status == 404

        # Cannot list Tenant A's policy
        b_pols = await list_policies(session_b, tenant_b.id)
        assert all(p.id != pol_a_id for p in b_pols)

        # Cannot update Tenant A's policy
        with pytest.raises(ProblemError) as exc_up:
            await update_policy(session_b, tenant_b.id, pol_a_id, PolicyUpdate(name="Hacked"))
        assert exc_up.value.status == 404

        # Cannot delete Tenant A's policy
        with pytest.raises(ProblemError) as exc_del:
            await delete_policy(session_b, tenant_b.id, pol_a_id)
        assert exc_del.value.status == 404

        # Cannot link Tenant A's policy to a shift in Tenant B -> 404
        # Cannot assign Tenant A's policy to an employee in Tenant B -> 404
        from app.models.branch import Branch
        from app.modules.employees.schemas import EmployeeCreate
        from app.modules.employees.service import create_employee
        branch_b = await session_b.scalar(select(Branch).where(Branch.tenant_id == tenant_b.id))
        with pytest.raises(ProblemError) as exc_link:
            await create_employee(
                session_b,
                tenant_b.id,
                EmployeeCreate(
                    employee_code=f"EMP_B_{uuid4().hex[:6].upper()}",
                    full_name="Tenant B Employee",
                    branch_id=branch_b.id,
                    date_of_joining=date(2026, 1, 1),
                    policy_id=pol_a_id,
                ),
            )
        assert exc_link.value.status == 404


@pytest.mark.asyncio
async def test_employee_out_exposes_policy_id(seeded_tenants: tuple[Tenant, Tenant]):
    """EmployeeOut returned by create_employee must include policy_id (frontend badge depends on it)."""
    tenant_a, _ = seeded_tenants
    from app.models.branch import Branch
    from app.models.department import Department
    from app.modules.employees.schemas import EmployeeCreate
    from app.modules.employees.service import create_employee

    async with SessionLocal() as session:
        await set_tenant(session, tenant_a.id)
        now = datetime.now(UTC)
        pol = PolicyMaster(
            id=uuid4(),
            tenant_id=tenant_a.id,
            code=f"POL_EO_{uuid4().hex[:6].upper()}",
            name="Employee Out Policy",
            late_arrival_allow_minutes=73,
            early_departure_allow_minutes=41,
            ot_minimum_minutes=999,
            is_active=True,
            created_at=now,
            updated_at=now,
        )
        session.add(pol)
        await session.flush()
        branch = await session.scalar(select(Branch).where(Branch.tenant_id == tenant_a.id))
        dept = await session.scalar(
            select(Department).where(
                Department.tenant_id == tenant_a.id,
                Department.branch_id == branch.id,
            )
        )
        assert branch is not None, "Tenant must be seeded with a branch"
        emp = await create_employee(
            session,
            tenant_a.id,
            EmployeeCreate(
                employee_code=f"EMP_EO_{uuid4().hex[:6].upper()}",
                full_name="Employee Out Employee",
                branch_id=branch.id,
                department_id=dept.id if dept else None,
                date_of_joining=date(2026, 1, 1),
                policy_id=pol.id,
            ),
        )
        await session.commit()

    assert emp.policy_id == pol.id
    assert "policy_id" in emp.model_dump()
    assert emp.model_dump()["policy_id"] == pol.id


def test_golden_vector_late_grace():
    """4. Golden Vector — Late Grace:

    09:00 shift with 15-minute late grace and 10-minute early departure grace. A 09:12 punch has late_minutes 0.
    Only those 12 minutes lower the present bar (528m). The unused early allowance does not.
    """
    cal_date = date(2026, 11, 20)
    shift = ShiftInstanceContract(
        calendar_date=cal_date,
        shift_type="FIXED",
        sessions=[
            SessionWindow(
                session_order=1,
                start_time=time(9, 0),
                end_time=time(18, 0),
                pre_window_minutes=60,
                post_window_minutes=120,
            )
        ],
    )

    # 15-min late grace policy (no day-length fields; thresholds come from the shift)
    policy = PolicyMaster(
        id=uuid4(),
        tenant_id=uuid4(),
        code="POL_GRACE",
        name="15 Min Grace Policy",
        late_arrival_allow_minutes=15,
        early_departure_allow_minutes=10,
    )

    # Punches: In at 09:12 IST (03:42 UTC), Out at 18:00 IST (12:30 UTC)
    p_in = datetime(2026, 11, 20, 3, 42, 0, tzinfo=UTC)
    p_out = datetime(2026, 11, 20, 12, 30, 0, tzinfo=UTC)
    punches = [
        PunchEvent(id=uuid4(), tenant_id=policy.tenant_id, raw_envelope_id=uuid4(), employee_id=uuid4(), punch_time=p_in, status="ACTIVE"),
        PunchEvent(id=uuid4(), tenant_id=policy.tenant_id, raw_envelope_id=uuid4(), employee_id=uuid4(), punch_time=p_out, status="ACTIVE"),
    ]

    pairing = pair_punches_for_shift(shift, punches, policy=policy)
    assert pairing.total_late_minutes == 0, "Arrival at 09:12 with 15m grace must produce late_minutes == 0"

    decision = evaluate_daily_rollup(pairing, policy=policy)
    assert decision.late_minutes == 0
    assert decision.status == "PRESENT"
    assert "PRESENT >= 528m" in decision.explanation


def test_golden_vector_severe_late_cutoff():
    """5. Golden Vector — Severe Late Cutoff:

    Employee arrives 130 minutes late for shift with absent_late_cutoff_minutes = 120 -> verify status is ABSENT.
    """
    cal_date = date(2026, 11, 20)
    shift = ShiftInstanceContract(
        calendar_date=cal_date,
        shift_type="FIXED",
        sessions=[
            SessionWindow(
                session_order=1,
                start_time=time(9, 0),
                end_time=time(18, 0),
                pre_window_minutes=60,
                post_window_minutes=120,
            )
        ],
    )

    # absent_late_cutoff_minutes = 120
    policy = PolicyMaster(
        id=uuid4(),
        tenant_id=uuid4(),
        code="POL_CUTOFF",
        name="Cutoff Policy",
        late_arrival_allow_minutes=15,
        half_day_late_cutoff_minutes=90,
        absent_late_cutoff_minutes=120,
    )

    # 130 minutes late: punch in at 11:10 IST (05:40 UTC), out at 18:00 IST (12:30 UTC)
    p_in = datetime(2026, 11, 20, 5, 40, 0, tzinfo=UTC)
    p_out = datetime(2026, 11, 20, 12, 30, 0, tzinfo=UTC)
    punches = [
        PunchEvent(id=uuid4(), tenant_id=policy.tenant_id, raw_envelope_id=uuid4(), employee_id=uuid4(), punch_time=p_in, status="ACTIVE"),
        PunchEvent(id=uuid4(), tenant_id=policy.tenant_id, raw_envelope_id=uuid4(), employee_id=uuid4(), punch_time=p_out, status="ACTIVE"),
    ]

    pairing = pair_punches_for_shift(shift, punches, policy=policy)
    assert pairing.total_late_minutes == 130

    decision = evaluate_daily_rollup(pairing, policy=policy)
    assert decision.status == "ABSENT", "Arriving 130 minutes late when cutoff is 120 must mark ABSENT"
    assert decision.anomaly_code == "SEVERE_LATE_ABSENT"


def test_half_day_late_cutoff_caps_a_present_day_to_half_day():
    """A fully worked day that also arrives past the half-day late cutoff is capped at HALF_DAY."""
    cal_date = date(2026, 11, 20)
    shift = ShiftInstanceContract(
        calendar_date=cal_date,
        shift_type="FIXED",
        sessions=[
            SessionWindow(
                session_order=1,
                start_time=time(9, 0),
                end_time=time(18, 0),
                pre_window_minutes=60,
                post_window_minutes=120,
            )
        ],
    )
    policy = PolicyMaster(
        id=uuid4(),
        tenant_id=uuid4(),
        code="POL_CUTOFF30",
        name="Half-day late cutoff 30",
        half_day_late_cutoff_minutes=30,
    )
    # In at 09:30 (30 min late), Out at 19:15 -> 585 worked minutes,
    # which is a full day when no policy hours are set (100% of 540).
    p_in = datetime(2026, 11, 20, 4, 0, 0, tzinfo=UTC)
    p_out = datetime(2026, 11, 20, 13, 45, 0, tzinfo=UTC)
    punches = [
        PunchEvent(id=uuid4(), tenant_id=policy.tenant_id, raw_envelope_id=uuid4(), employee_id=uuid4(), punch_time=p_in, status="ACTIVE"),
        PunchEvent(id=uuid4(), tenant_id=policy.tenant_id, raw_envelope_id=uuid4(), employee_id=uuid4(), punch_time=p_out, status="ACTIVE"),
    ]
    pairing = pair_punches_for_shift(shift, punches, policy=policy)
    assert pairing.total_worked_minutes == 585
    assert pairing.total_late_minutes == 30
    decision = evaluate_daily_rollup(pairing, policy=policy)
    assert decision.status == "HALF_DAY"
    assert "Capped at HALF_DAY" in decision.explanation


def test_golden_vector_overtime_minimum_qualifier():
    """6. Golden Vector — Overtime Minimum Qualifier:

    Policy with ot_minimum_minutes = 30.
    Working 20 minutes extra produces overtime_minutes = 0.
    Working 45 minutes extra produces overtime_minutes = 45.
    """
    cal_date = date(2026, 11, 20)
    shift = ShiftInstanceContract(
        calendar_date=cal_date,
        shift_type="FIXED",
        sessions=[
            SessionWindow(
                session_order=1,
                start_time=time(9, 0),
                end_time=time(18, 0),  # 9h = 540 min scheduled
                pre_window_minutes=60,
                post_window_minutes=120,
            )
        ],
    )

    policy = PolicyMaster(
        id=uuid4(),
        tenant_id=uuid4(),
        code="POL_OT",
        name="OT Qualifier Policy",
        ot_minimum_minutes=30,
    )

    # Case A: 20 minutes extra (in 09:00, out 18:20 -> 560m worked, scheduled 540m -> extra 20m)
    p_in = datetime(2026, 11, 20, 3, 30, 0, tzinfo=UTC)
    p_out_20 = datetime(2026, 11, 20, 12, 50, 0, tzinfo=UTC)
    punches_20 = [
        PunchEvent(id=uuid4(), tenant_id=policy.tenant_id, raw_envelope_id=uuid4(), employee_id=uuid4(), punch_time=p_in, status="ACTIVE"),
        PunchEvent(id=uuid4(), tenant_id=policy.tenant_id, raw_envelope_id=uuid4(), employee_id=uuid4(), punch_time=p_out_20, status="ACTIVE"),
    ]
    pairing_20 = pair_punches_for_shift(shift, punches_20, policy=policy)
    decision_20 = evaluate_daily_rollup(pairing_20, policy=policy)
    assert decision_20.overtime_minutes == 0, "20m extra with 30m OT threshold must yield 0 OT minutes"

    # Case B: 45 minutes extra (in 09:00, out 18:45 -> 585m worked, scheduled 540m -> extra 45m)
    p_out_45 = datetime(2026, 11, 20, 13, 15, 0, tzinfo=UTC)
    punches_45 = [
        PunchEvent(id=uuid4(), tenant_id=policy.tenant_id, raw_envelope_id=uuid4(), employee_id=uuid4(), punch_time=p_in, status="ACTIVE"),
        PunchEvent(id=uuid4(), tenant_id=policy.tenant_id, raw_envelope_id=uuid4(), employee_id=uuid4(), punch_time=p_out_45, status="ACTIVE"),
    ]
    pairing_45 = pair_punches_for_shift(shift, punches_45, policy=policy)
    decision_45 = evaluate_daily_rollup(pairing_45, policy=policy)
    assert decision_45.overtime_minutes == 45, "45m extra with 30m OT threshold must qualify and yield 45 OT minutes"


def test_shift_duration_decides_an_eight_hour_day_on_a_nine_hour_shift():
    """Day-length thresholds resolve from the shift duration. On a nine-hour shift,
    working eight hours clears the half-day bar (270m) but not the present bar (540m)."""
    cal_date = date(2026, 11, 20)
    shift = ShiftInstanceContract(
        calendar_date=cal_date,
        shift_type="FIXED",
        sessions=[
            SessionWindow(
                session_order=1,
                start_time=time(9, 0),
                end_time=time(18, 0),
                pre_window_minutes=60,
                post_window_minutes=120,
            )
        ],
    )
    policy = PolicyMaster(
        id=uuid4(),
        tenant_id=uuid4(),
        code="POL_NINE",
        name="Nine hour present",
        late_arrival_allow_minutes=15,
        early_departure_allow_minutes=15,
    )
    p_in = datetime(2026, 11, 20, 3, 30, 0, tzinfo=UTC)
    p_out = datetime(2026, 11, 20, 11, 30, 0, tzinfo=UTC)  # 8 hours
    punches = [
        PunchEvent(id=uuid4(), tenant_id=policy.tenant_id, raw_envelope_id=uuid4(), employee_id=uuid4(), punch_time=p_in, status="ACTIVE"),
        PunchEvent(id=uuid4(), tenant_id=policy.tenant_id, raw_envelope_id=uuid4(), employee_id=uuid4(), punch_time=p_out, status="ACTIVE"),
    ]
    pairing = pair_punches_for_shift(shift, punches, policy=policy)
    decision = evaluate_daily_rollup(pairing, policy=policy)
    assert pairing.total_worked_minutes == 480
    assert pairing.present_threshold_minutes is None
    assert decision.status == "HALF_DAY"
    assert "PRESENT >= 540m" in decision.explanation
    assert "DURATION_RATIO" in decision.explanation


def test_shift_duration_marks_full_and_half_shifts():
    """Day-length thresholds resolve from shift duration. On a seven-hour (420m) shift,
    working the full shift is PRESENT and working exactly half (210m) is HALF_DAY."""
    cal_date = date(2026, 11, 20)
    shift = ShiftInstanceContract(
        calendar_date=cal_date,
        shift_type="FIXED",
        sessions=[
            SessionWindow(
                session_order=1,
                start_time=time(9, 0),
                end_time=time(16, 0),  # 7 hours, 420 minutes
                break_duration_minutes=0,
            )
        ],
    )
    policy = PolicyMaster(
        id=uuid4(),
        tenant_id=uuid4(),
        code="POL_GEN",
        name="General policy",
        late_arrival_allow_minutes=15,
        early_departure_allow_minutes=15,
    )
    p_in = datetime(2026, 11, 20, 3, 30, 0, tzinfo=UTC)
    p_out = datetime(2026, 11, 20, 10, 30, 0, tzinfo=UTC)  # 420 minutes
    punches = [
        PunchEvent(id=uuid4(), tenant_id=policy.tenant_id, raw_envelope_id=uuid4(), employee_id=uuid4(), punch_time=p_in, status="ACTIVE"),
        PunchEvent(id=uuid4(), tenant_id=policy.tenant_id, raw_envelope_id=uuid4(), employee_id=uuid4(), punch_time=p_out, status="ACTIVE"),
    ]
    pairing = pair_punches_for_shift(shift, punches, policy=policy)
    decision = evaluate_daily_rollup(pairing, policy=policy)
    assert pairing.total_scheduled_minutes == 420
    assert pairing.total_worked_minutes == 420
    assert decision.worked_ratio == 1.0
    assert decision.status == "PRESENT"
    assert "PRESENT >= 420m" in decision.explanation
    assert "DURATION_RATIO" in decision.explanation

    half_day_punches = [
        PunchEvent(id=uuid4(), tenant_id=policy.tenant_id, raw_envelope_id=uuid4(), employee_id=uuid4(), punch_time=p_in, status="ACTIVE"),
        PunchEvent(id=uuid4(), tenant_id=policy.tenant_id, raw_envelope_id=uuid4(), employee_id=uuid4(), punch_time=datetime(2026, 11, 20, 7, 0, 0, tzinfo=UTC), status="ACTIVE"),
    ]
    half_pairing = pair_punches_for_shift(shift, half_day_punches, policy=policy)
    half_decision = evaluate_daily_rollup(half_pairing, policy=policy)
    assert half_pairing.total_worked_minutes == 210
    assert half_decision.status == "HALF_DAY"
    assert "HALF_DAY >= 210m" in half_decision.explanation


def test_shortfall_within_combined_grace_is_present():
    """A 4-minute early exit inside a 5-minute allowance lowers the bar by 4.
    A 6-minute early exit is past that allowance, so the other 5 minutes are not spent.
    """
    cal_date = date(2026, 11, 20)
    shift = ShiftInstanceContract(
        calendar_date=cal_date,
        shift_type="FIXED",
        sessions=[
            SessionWindow(
                session_order=1,
                start_time=time(9, 0),
                end_time=time(16, 0),
                break_duration_minutes=0,
            )
        ],
    )
    policy = PolicyMaster(
        id=uuid4(),
        tenant_id=uuid4(),
        code="POL_GRACE",
        name="Grace policy",
        late_arrival_allow_minutes=5,
        early_departure_allow_minutes=5,
    )
    p_in = datetime(2026, 11, 20, 3, 30, 0, tzinfo=UTC)
    covered = pair_punches_for_shift(
        shift,
        [_punch(uuid4(), p_in), _punch(uuid4(), datetime(2026, 11, 20, 10, 26, 0, tzinfo=UTC))],
        policy=policy,
    )
    covered_decision = evaluate_daily_rollup(covered, policy=policy)
    assert covered.total_worked_minutes == 416
    assert covered_decision.status == "PRESENT"
    assert "SHIFT_POLICY_GRACE" in covered_decision.explanation
    assert "PRESENT >= 416m" in covered_decision.explanation

    past = pair_punches_for_shift(
        shift,
        [_punch(uuid4(), p_in), _punch(uuid4(), datetime(2026, 11, 20, 10, 24, 0, tzinfo=UTC))],
        policy=policy,
    )
    past_decision = evaluate_daily_rollup(past, policy=policy)
    assert past.total_worked_minutes == 414
    assert past.total_early_exit_minutes == 6
    assert past_decision.status == "HALF_DAY"
    assert "DURATION_RATIO" in past_decision.explanation
    assert "PRESENT >= 420m" in past_decision.explanation


def test_zero_grace_requires_full_scheduled_minutes():
    """Policy with 0 late / 0 early departure grace: PRESENT needs 100% of scheduled
    minutes (DURATION_RATIO). One minute short is HALF_DAY despite clearing half day."""
    cal_date = date(2026, 11, 20)
    shift = ShiftInstanceContract(
        calendar_date=cal_date,
        shift_type="FIXED",
        sessions=[
            SessionWindow(
                session_order=1,
                start_time=time(9, 0),
                end_time=time(18, 0),
                pre_window_minutes=60,
                post_window_minutes=120,
                break_duration_minutes=0,
            )
        ],
    )
    policy = PolicyMaster(
        id=uuid4(),
        tenant_id=uuid4(),
        code="POL_NO_GRACE",
        name="No grace",
        late_arrival_allow_minutes=0,
        early_departure_allow_minutes=0,
    )
    sched_start = datetime(2026, 11, 20, 3, 30, 0, tzinfo=UTC)
    sched_end = datetime(2026, 11, 20, 12, 30, 0, tzinfo=UTC)

    one_minute_short = pair_punches_for_shift(
        shift,
        [_punch(policy.tenant_id, sched_start), _punch(policy.tenant_id, sched_end - timedelta(minutes=1))],
        policy=policy,
    )
    assert one_minute_short.total_worked_minutes == 539
    decision = evaluate_daily_rollup(one_minute_short, policy=policy)
    assert decision.status == "HALF_DAY"
    assert "DURATION_RATIO" in decision.explanation
    assert "PRESENT >= 540m" in decision.explanation

    full_shift = pair_punches_for_shift(
        shift,
        [_punch(policy.tenant_id, sched_start), _punch(policy.tenant_id, sched_end)],
        policy=policy,
    )
    assert full_shift.total_worked_minutes == 540
    full_decision = evaluate_daily_rollup(full_shift, policy=policy)
    assert full_decision.status == "PRESENT"
    assert "PRESENT >= 540m" in full_decision.explanation


def test_unlinked_day_uses_half_of_scheduled_minutes_not_the_shift_field():
    cal_date = date(2026, 11, 20)
    shift = ShiftInstanceContract(
        calendar_date=cal_date,
        shift_type="FIXED",
        half_day_minutes=300,
        sessions=[
            SessionWindow(
                session_order=1,
                start_time=time(9, 0),
                end_time=time(16, 0),
                break_duration_minutes=0,
            )
        ],
    )
    day_start = datetime(2026, 11, 20, 3, 30, 0, tzinfo=UTC)

    at_half_day = pair_punches_for_shift(
        shift,
        [
            _punch(uuid4(), day_start),
            _punch(uuid4(), day_start + timedelta(minutes=210)),
        ],
    )
    assert evaluate_daily_rollup(at_half_day).status == "HALF_DAY"

    below_half_day = pair_punches_for_shift(
        shift,
        [
            _punch(uuid4(), day_start),
            _punch(uuid4(), day_start + timedelta(minutes=209)),
        ],
    )
    assert evaluate_daily_rollup(below_half_day).status == "ABSENT"


def test_regression_guard_unlinked_policy_uses_defaults():
    """7. Regression Guard: Verify shifts without linked policy (policy_id = None) continue

    to use 100% present and 50% half day, with 0 grace, without breaking.
    """
    cal_date = date(2026, 11, 20)
    shift = ShiftInstanceContract(
        calendar_date=cal_date,
        shift_type="FIXED",
        policy=None,
        sessions=[
            SessionWindow(
                session_order=1,
                start_time=time(9, 0),
                end_time=time(18, 0),
            )
        ],
    )

    # 10 minutes late without policy -> late_minutes == 10
    p_in = datetime(2026, 11, 20, 3, 40, 0, tzinfo=UTC)
    p_out = datetime(2026, 11, 20, 12, 30, 0, tzinfo=UTC)
    punches = [
        PunchEvent(id=uuid4(), tenant_id=uuid4(), raw_envelope_id=uuid4(), employee_id=uuid4(), punch_time=p_in, status="ACTIVE"),
        PunchEvent(id=uuid4(), tenant_id=uuid4(), raw_envelope_id=uuid4(), employee_id=uuid4(), punch_time=p_out, status="ACTIVE"),
    ]

    pairing = pair_punches_for_shift(shift, punches, policy=None)
    assert pairing.total_late_minutes == 10, "Without policy, 10m late should have 0 grace"

    decision = evaluate_daily_rollup(pairing, policy=None)
    # Without policy grace (0m), full 540m is required for PRESENT -> 530m is HALF_DAY
    assert decision.status == "HALF_DAY"
    assert decision.late_minutes == 10


@pytest.mark.asyncio
async def test_policy_api_endpoints_and_rbac():
    """Verify HTTP API endpoints for policy CRUD under RBAC permissions."""
    transport = ASGITransport(app=app)
    async with httpx.AsyncClient(transport=transport, base_url="http://test") as client:
        # 1. Unauthenticated -> 401
        resp = await client.get("/api/v1/policies")
        assert resp.status_code == 401

        # 2. Login as admin
        login_resp = await client.post(
            "/api/v1/auth/login",
            json={"email": "admin@northmill.example", "password": "ChangeMe-Admin-1"},
        )
        assert login_resp.status_code == 200
        admin_token = login_resp.json()["access_token"]
        admin_headers = {"Authorization": f"Bearer {admin_token}"}

        # 3. Create policy via API
        pol_code = f"API_POL_{uuid4().hex[:6].upper()}"
        create_resp = await client.post(
            "/api/v1/policies",
            headers=admin_headers,
            json={
                "code": pol_code,
                "name": "API Created Policy",
                "late_arrival_allow_minutes": 15,
                "early_departure_allow_minutes": 10,
                "ot_minimum_minutes": 30,
            },
        )
        assert create_resp.status_code == 201
        created_id = create_resp.json()["id"]

        # 4. Get policy
        get_resp = await client.get(f"/api/v1/policies/{created_id}", headers=admin_headers)
        assert get_resp.status_code == 200
        assert get_resp.json()["code"] == pol_code

        # 5. Update policy
        update_resp = await client.put(
            f"/api/v1/policies/{created_id}",
            headers=admin_headers,
            json={"name": "API Policy Renamed", "late_arrival_allow_minutes": 25},
        )
        assert update_resp.status_code == 200
        assert update_resp.json()["name"] == "API Policy Renamed"
        assert update_resp.json()["late_arrival_allow_minutes"] == 25

        # 6. Delete policy
        del_resp = await client.delete(f"/api/v1/policies/{created_id}", headers=admin_headers)
        assert del_resp.status_code == 204

        # 7. Login as supervisor -> has policy.master.read, but not policy.master.create -> 403
        sup_login = await client.post(
            "/api/v1/auth/login",
            json={"email": "supervisor@northmill.example", "password": "ChangeMe-Supervisor-1"},
        )
        assert sup_login.status_code == 200
        sup_token = sup_login.json()["access_token"]
        sup_headers = {"Authorization": f"Bearer {sup_token}"}

        # Supervisor can read
        sup_read = await client.get("/api/v1/policies", headers=sup_headers)
        assert sup_read.status_code == 200

        # Supervisor cannot create -> 403
        sup_create = await client.post(
            "/api/v1/policies",
            headers=sup_headers,
            json={
                "code": "SUP_FAIL",
                "name": "Fail",
            },
        )
        assert sup_create.status_code == 403


def _nine_to_six(cal_date: date) -> ShiftInstanceContract:
    return ShiftInstanceContract(
        calendar_date=cal_date,
        shift_type="FIXED",
        sessions=[
            SessionWindow(
                session_order=1,
                start_time=time(9, 0),
                end_time=time(18, 0),
                pre_window_minutes=120,
                post_window_minutes=180,
            )
        ],
    )


def _punch(tenant_id, when: datetime) -> PunchEvent:
    return PunchEvent(
        id=uuid4(),
        tenant_id=tenant_id,
        raw_envelope_id=uuid4(),
        employee_id=uuid4(),
        punch_time=when,
        status="ACTIVE",
    )


def test_ignore_window_excludes_only_deviations_within_the_allowance():
    """08:50 and 18:30 sit inside a 10-minute early window and a 30-minute late window.

    Those minutes stay off the duration. The recorded punches stay at 08:50 and 18:30.
    """
    cal_date = date(2026, 11, 20)
    policy = PolicyMaster(
        id=uuid4(),
        tenant_id=uuid4(),
        code="POL_IGNORE",
        name="Ignore windows",
        early_arrival_ignore_minutes=10,
        late_departure_ignore_minutes=30,
        ot_minimum_minutes=30,
    )
    arrived = datetime(2026, 11, 20, 3, 20, tzinfo=UTC)  # 08:50 IST
    left = datetime(2026, 11, 20, 13, 0, tzinfo=UTC)  # 18:30 IST
    punches = [_punch(policy.tenant_id, arrived), _punch(policy.tenant_id, left)]
    pairing = pair_punches_for_shift(_nine_to_six(cal_date), punches, policy=policy)
    decision = evaluate_daily_rollup(pairing, policy=policy)
    assert pairing.sessions[0].in_punch == arrived
    assert pairing.sessions[0].out_punch == left
    assert punches[0].punch_time == arrived
    assert punches[1].punch_time == left
    assert pairing.total_worked_minutes == 540
    assert decision.overtime_minutes == 0


def test_early_arrival_beyond_ignore_counts_in_full():
    """40 minutes early with a 10-minute ignore counts as 40 minutes of overtime."""
    cal_date = date(2026, 11, 20)
    policy = PolicyMaster(
        id=uuid4(),
        tenant_id=uuid4(),
        code="POL_EARLY",
        name="Early beyond ignore",
        early_arrival_ignore_minutes=10,
        late_departure_ignore_minutes=30,
        ot_minimum_minutes=30,
    )
    arrived = datetime(2026, 11, 20, 2, 50, tzinfo=UTC)  # 08:20 IST
    left = datetime(2026, 11, 20, 12, 30, tzinfo=UTC)  # 18:00 IST
    punches = [_punch(policy.tenant_id, arrived), _punch(policy.tenant_id, left)]
    pairing = pair_punches_for_shift(_nine_to_six(cal_date), punches, policy=policy)
    decision = evaluate_daily_rollup(pairing, policy=policy)
    assert pairing.sessions[0].in_punch == arrived
    assert punches[0].punch_time == arrived
    assert pairing.total_worked_minutes == 580
    assert decision.overtime_minutes == 40


def test_late_departure_beyond_ignore_counts_in_full():
    """45 minutes late with a 30-minute ignore counts as 45 minutes of overtime."""
    cal_date = date(2026, 11, 20)
    policy = PolicyMaster(
        id=uuid4(),
        tenant_id=uuid4(),
        code="POL_LATE",
        name="Late beyond ignore",
        early_arrival_ignore_minutes=10,
        late_departure_ignore_minutes=30,
        ot_minimum_minutes=30,
    )
    arrived = datetime(2026, 11, 20, 3, 30, tzinfo=UTC)  # 09:00 IST
    left = datetime(2026, 11, 20, 13, 15, tzinfo=UTC)  # 18:45 IST
    punches = [_punch(policy.tenant_id, arrived), _punch(policy.tenant_id, left)]
    pairing = pair_punches_for_shift(_nine_to_six(cal_date), punches, policy=policy)
    decision = evaluate_daily_rollup(pairing, policy=policy)
    assert pairing.sessions[0].out_punch == left
    assert punches[1].punch_time == left
    assert pairing.total_worked_minutes == 585
    assert decision.overtime_minutes == 45


def test_early_and_late_beyond_ignore_add_together():
    """08:10 to 18:55 is 50 minutes early and 55 minutes late, so overtime is 105."""
    cal_date = date(2026, 11, 20)
    policy = PolicyMaster(
        id=uuid4(),
        tenant_id=uuid4(),
        code="POL_BOTH",
        name="Early and late beyond ignore",
        early_arrival_ignore_minutes=10,
        late_departure_ignore_minutes=30,
        ot_minimum_minutes=30,
    )
    arrived = datetime(2026, 11, 20, 2, 40, tzinfo=UTC)  # 08:10 IST
    left = datetime(2026, 11, 20, 13, 25, tzinfo=UTC)  # 18:55 IST
    punches = [_punch(policy.tenant_id, arrived), _punch(policy.tenant_id, left)]
    pairing = pair_punches_for_shift(_nine_to_six(cal_date), punches, policy=policy)
    decision = evaluate_daily_rollup(pairing, policy=policy)
    assert pairing.sessions[0].in_punch == arrived
    assert pairing.sessions[0].out_punch == left
    assert punches[0].punch_time == arrived
    assert punches[1].punch_time == left
    assert pairing.total_worked_minutes == 645
    assert decision.overtime_minutes == 105


def test_all_in_out_excludes_the_gap_between_pairs():
    cal_date = date(2026, 11, 20)
    policy = PolicyMaster(
        id=uuid4(),
        tenant_id=uuid4(),
        code="POL_ALL",
        name="All in out",
        in_out_rule="ALL_IN_OUT",
    )
    punches = [
        _punch(policy.tenant_id, datetime(2026, 11, 20, 3, 30, tzinfo=UTC)),  # 09:00
        _punch(policy.tenant_id, datetime(2026, 11, 20, 7, 30, tzinfo=UTC)),  # 13:00
        _punch(policy.tenant_id, datetime(2026, 11, 20, 8, 30, tzinfo=UTC)),  # 14:00
        _punch(policy.tenant_id, datetime(2026, 11, 20, 12, 30, tzinfo=UTC)),  # 18:00
    ]
    pairing = pair_punches_for_shift(_nine_to_six(cal_date), punches, policy=policy)
    assert pairing.total_worked_minutes == 480


def test_all_in_out_does_not_subtract_a_punched_lunch_break_again():
    """09:00–13:00 and 14:00–18:00 already exclude the 60-minute lunch."""
    cal_date = date(2026, 11, 20)
    shift = ShiftInstanceContract(
        calendar_date=cal_date,
        shift_type="FIXED",
        sessions=[
            SessionWindow(
                session_order=1,
                start_time=time(9, 0),
                end_time=time(18, 0),
                pre_window_minutes=60,
                post_window_minutes=120,
                break_duration_minutes=60,
            )
        ],
    )
    policy = PolicyMaster(
        id=uuid4(),
        tenant_id=uuid4(),
        code="POL_LUNCH",
        name="Punched lunch",
        in_out_rule="ALL_IN_OUT",
    )
    punches = [
        _punch(policy.tenant_id, datetime(2026, 11, 20, 3, 30, tzinfo=UTC)),  # 09:00
        _punch(policy.tenant_id, datetime(2026, 11, 20, 7, 30, tzinfo=UTC)),  # 13:00
        _punch(policy.tenant_id, datetime(2026, 11, 20, 8, 30, tzinfo=UTC)),  # 14:00
        _punch(policy.tenant_id, datetime(2026, 11, 20, 12, 30, tzinfo=UTC)),  # 18:00
    ]
    pairing = pair_punches_for_shift(shift, punches, policy=policy)
    assert pairing.total_worked_minutes == 480


def test_all_in_out_still_subtracts_an_unpunched_break():
    """A single 09:00–18:00 pair still contains the 60-minute scheduled break."""
    cal_date = date(2026, 11, 20)
    shift = ShiftInstanceContract(
        calendar_date=cal_date,
        shift_type="FIXED",
        sessions=[
            SessionWindow(
                session_order=1,
                start_time=time(9, 0),
                end_time=time(18, 0),
                pre_window_minutes=60,
                post_window_minutes=120,
                break_duration_minutes=60,
            )
        ],
    )
    policy = PolicyMaster(
        id=uuid4(),
        tenant_id=uuid4(),
        code="POL_UNPUNCHED",
        name="Unpunched break",
        in_out_rule="ALL_IN_OUT",
    )
    punches = [
        _punch(policy.tenant_id, datetime(2026, 11, 20, 3, 30, tzinfo=UTC)),
        _punch(policy.tenant_id, datetime(2026, 11, 20, 12, 30, tzinfo=UTC)),
    ]
    pairing = pair_punches_for_shift(shift, punches, policy=policy)
    assert pairing.total_worked_minutes == 480


def test_all_in_out_open_pair_needs_review():
    """A third punch with no matching out keeps the day in review."""
    cal_date = date(2026, 11, 20)
    policy = PolicyMaster(
        id=uuid4(),
        tenant_id=uuid4(),
        code="POL_OPEN",
        name="Open pair",
        in_out_rule="ALL_IN_OUT",
    )
    punches = [
        _punch(policy.tenant_id, datetime(2026, 11, 20, 3, 30, tzinfo=UTC)),  # 09:00
        _punch(policy.tenant_id, datetime(2026, 11, 20, 7, 30, tzinfo=UTC)),  # 13:00
        _punch(policy.tenant_id, datetime(2026, 11, 20, 8, 30, tzinfo=UTC)),  # 14:00
    ]
    pairing = pair_punches_for_shift(_nine_to_six(cal_date), punches, policy=policy)
    decision = evaluate_daily_rollup(pairing, policy=policy)
    assert pairing.sessions[0].is_single_punch is True
    assert decision.status == "NEEDS_REVIEW"
    assert decision.overtime_minutes == 0
    assert decision.anomaly_code == "LONE_PUNCH_ANOMALY"
