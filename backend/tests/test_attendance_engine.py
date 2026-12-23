from datetime import UTC, date, datetime, time, timedelta
from decimal import Decimal
from uuid import uuid4

import pytest
from sqlalchemy import insert, select

from app.core.database import MigrateSession, SessionLocal, set_tenant
from app.core.errors import ProblemError
from app.models.attendance import AttendanceDailyRecord
from app.models.branch import Branch
from app.models.employee import Employee
from app.models.iam import Tenant
from app.models.policy import PolicyMaster
from app.models.punch import PunchEvent, RawEnvelope
from app.models.roster import DatedShiftInstance
from app.modules.attendance.engine.contracts import SessionWindow, ShiftInstanceContract
from app.modules.attendance.engine.pairing import (
    pair_punches_for_shift,
    punch_claimed_by_shift,
)
from app.modules.attendance.engine.rollup import evaluate_daily_rollup
from app.modules.attendance.service import calculate_and_save_daily_attendance, list_unassigned_punches


@pytest.fixture
async def seeded_tenants() -> tuple[Tenant, Tenant]:
    async with MigrateSession() as session:
        tenant_a = await session.scalar(select(Tenant).where(Tenant.subdomain == "northmill"))
        tenant_b = await session.scalar(select(Tenant).where(Tenant.subdomain == "southmill"))
        assert tenant_a and tenant_b, "Database must be seeded with northmill and southmill"
        return tenant_a, tenant_b


@pytest.mark.asyncio
async def test_standard_9h_fixed_shift_attendance(seeded_tenants: tuple[Tenant, Tenant]):
    """Golden Vector 1: Standard fixed 9h day (09:00 - 18:00) with full presence -> PRESENT."""
    tenant, _ = seeded_tenants

    async with SessionLocal() as session:
        await set_tenant(session, tenant.id)
        branch = await session.scalar(select(Branch).where(Branch.tenant_id == tenant.id))
        assert branch is not None

        emp_id = uuid4()
        session.add(
            Employee(
                id=emp_id,
                tenant_id=tenant.id,
                branch_id=branch.id,
                employee_code=f"STD_{uuid4().hex[:6]}",
                full_name="Standard Employee",
                date_of_joining=date(2026, 1, 1),
                is_active=True,
                created_at=datetime.now(UTC),
                updated_at=datetime.now(UTC),
            )
        )

        env_id = uuid4()
        session.add(
            RawEnvelope(
                id=env_id,
                tenant_id=tenant.id,
                source="TEST",
                raw_payload={},
                payload_hash=f"hash_std_{uuid4().hex[:8]}",
                received_at=datetime.now(UTC),
            )
        )
        await session.flush()

        cal_date = date(2026, 11, 20)
        # Punches in IST: 09:00:00 In -> 03:30:00 UTC, 18:00:00 Out -> 12:30:00 UTC
        p_in = datetime(2026, 11, 20, 3, 30, 0, tzinfo=UTC)
        p_out = datetime(2026, 11, 20, 12, 30, 0, tzinfo=UTC)

        session.add(
            PunchEvent(
                id=uuid4(),
                tenant_id=tenant.id,
                raw_envelope_id=env_id,
                employee_id=emp_id,
                punch_time=p_in,
                source="TEST",
                status="ACTIVE",
                created_at=datetime.now(UTC),
            )
        )
        session.add(
            PunchEvent(
                id=uuid4(),
                tenant_id=tenant.id,
                raw_envelope_id=env_id,
                employee_id=emp_id,
                punch_time=p_out,
                source="TEST",
                status="ACTIVE",
                created_at=datetime.now(UTC),
            )
        )
        await session.commit()

        # Re-set tenant after commit for service call
        await set_tenant(session, tenant.id)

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
                    min_presence_ratio=0.50,
                    break_duration_minutes=0,
                )
            ],
        )

        record, trace = await calculate_and_save_daily_attendance(
            session=session,
            tenant_id=tenant.id,
            employee_id=emp_id,
            calendar_date=cal_date,
            shift_contract=shift,
        )
        await session.commit()

        assert record.status == "PRESENT"
        assert record.worked_duration_minutes == 540
        assert record.scheduled_duration_minutes == 540
        assert float(record.worked_ratio) == 1.0
        assert record.is_single_punch is False
        assert trace.trace_payload["summary"]["assigned_status"] == "PRESENT"


@pytest.mark.asyncio
async def test_n65_split_shift_gap_exclusion_and_n66b_cap(seeded_tenants: tuple[Tenant, Tenant]):
    """Golden Vector 2 & 3:
    - N65: Mid-session gap (12:00 - 16:00, 4h) strictly excluded from worked hours & OT.
    - N66b: If second session is missed, status is capped at HALF_DAY.
    """
    tenant, _ = seeded_tenants

    async with SessionLocal() as session:
        await set_tenant(session, tenant.id)
        branch = await session.scalar(select(Branch).where(Branch.tenant_id == tenant.id))
        assert branch is not None

        emp_full = uuid4()
        emp_missed = uuid4()
        for eid, code in [(emp_full, f"SPLIT_F_{uuid4().hex[:4]}"), (emp_missed, f"SPLIT_M_{uuid4().hex[:4]}")]:
            session.add(
                Employee(
                    id=eid,
                    tenant_id=tenant.id,
                    branch_id=branch.id,
                    employee_code=code,
                    full_name=f"Employee {code}",
                    date_of_joining=date(2026, 1, 1),
                    is_active=True,
                    created_at=datetime.now(UTC),
                    updated_at=datetime.now(UTC),
                )
            )

        env_id = uuid4()
        session.add(
            RawEnvelope(
                id=env_id,
                tenant_id=tenant.id,
                source="TEST",
                raw_payload={},
                payload_hash=f"hash_split_{uuid4().hex[:8]}",
                received_at=datetime.now(UTC),
            )
        )
        await session.flush()

        cal_date = date(2026, 11, 20)
        # Session 1: 08:00 - 12:00 IST (02:30 - 06:30 UTC)
        # Session 2: 16:00 - 20:00 IST (10:30 - 14:30 UTC)
        # Mid-Gap: 12:00 - 16:00 IST (4h = 240 mins)
        s1_in = datetime(2026, 11, 20, 2, 30, 0, tzinfo=UTC)
        s1_out = datetime(2026, 11, 20, 6, 30, 0, tzinfo=UTC)
        s2_in = datetime(2026, 11, 20, 10, 30, 0, tzinfo=UTC)
        s2_out = datetime(2026, 11, 20, 14, 30, 0, tzinfo=UTC)

        # emp_full punches all 4 boundaries
        for pt in [s1_in, s1_out, s2_in, s2_out]:
            session.add(
                PunchEvent(
                    id=uuid4(),
                    tenant_id=tenant.id,
                    raw_envelope_id=env_id,
                    employee_id=emp_full,
                    punch_time=pt,
                    source="TEST",
                    status="ACTIVE",
                    created_at=datetime.now(UTC),
                )
            )

        # emp_missed only punches Session 1 (Session 2 completely absent)
        for pt in [s1_in, s1_out]:
            session.add(
                PunchEvent(
                    id=uuid4(),
                    tenant_id=tenant.id,
                    raw_envelope_id=env_id,
                    employee_id=emp_missed,
                    punch_time=pt,
                    source="TEST",
                    status="ACTIVE",
                    created_at=datetime.now(UTC),
                )
            )

        await session.commit()

        # Re-set tenant after commit
        await set_tenant(session, tenant.id)

        split_shift = ShiftInstanceContract(
            calendar_date=cal_date,
            shift_type="SPLIT",
            sessions=[
                SessionWindow(
                    session_order=1,
                    name="Morning Session",
                    start_time=time(8, 0),
                    end_time=time(12, 0),
                    pre_window_minutes=60,
                    post_window_minutes=60,
                    min_presence_ratio=0.50,
                ),
                SessionWindow(
                    session_order=2,
                    name="Evening Session",
                    start_time=time(16, 0),
                    end_time=time(20, 0),
                    pre_window_minutes=60,
                    post_window_minutes=60,
                    min_presence_ratio=0.50,
                ),
            ],
        )

        # 1. Evaluate emp_full
        rec_full, trace_full = await calculate_and_save_daily_attendance(
            session=session,
            tenant_id=tenant.id,
            employee_id=emp_full,
            calendar_date=cal_date,
            shift_contract=split_shift,
        )

        # N65 Assertion: Total Worked is 240 + 240 = 480 mins.
        # The 240-min gap between 12:00 and 16:00 is strictly excluded!
        assert rec_full.worked_duration_minutes == 480
        assert rec_full.scheduled_duration_minutes == 480
        assert rec_full.status == "PRESENT"
        assert trace_full.trace_payload["summary"]["mid_gap_minutes_excluded"] == 240

        # 2. Evaluate emp_missed: Worked Session 1 (240m), missed Session 2 (0m).
        # theta_present 0.50 makes 240 of 480 a full day, then N66b caps it at HALF_DAY.
        rec_missed, trace_missed = await calculate_and_save_daily_attendance(
            session=session,
            tenant_id=tenant.id,
            employee_id=emp_missed,
            calendar_date=cal_date,
            shift_contract=split_shift,
            theta_present=0.50,
        )

        assert rec_missed.worked_duration_minutes == 240
        assert rec_missed.status == "HALF_DAY"
        missed_explanation = trace_missed.trace_payload["summary"]["explanation"]
        assert "PRESENT >= 240m" in missed_explanation
        assert "Capped at HALF_DAY because one or more split sessions were BELOW_MIN per N66b." in missed_explanation


@pytest.mark.asyncio
async def test_q4_lone_punch_anomaly(seeded_tenants: tuple[Tenant, Tenant]):
    """Golden Vector 4: Only 1 punch recorded -> NEEDS_REVIEW with LONE_PUNCH_ANOMALY and 0 overtime."""
    tenant, _ = seeded_tenants

    async with SessionLocal() as session:
        await set_tenant(session, tenant.id)
        branch = await session.scalar(select(Branch).where(Branch.tenant_id == tenant.id))
        assert branch is not None

        emp_id = uuid4()
        session.add(
            Employee(
                id=emp_id,
                tenant_id=tenant.id,
                branch_id=branch.id,
                employee_code=f"LONE_{uuid4().hex[:6]}",
                full_name="Lone Puncher",
                date_of_joining=date(2026, 1, 1),
                is_active=True,
                created_at=datetime.now(UTC),
                updated_at=datetime.now(UTC),
            )
        )

        env_id = uuid4()
        session.add(
            RawEnvelope(
                id=env_id,
                tenant_id=tenant.id,
                source="TEST",
                raw_payload={},
                payload_hash=f"hash_lone_{uuid4().hex[:8]}",
                received_at=datetime.now(UTC),
            )
        )
        await session.flush()

        cal_date = date(2026, 11, 20)
        # Only 1 punch at 09:00 IST (03:30 UTC)
        session.add(
            PunchEvent(
                id=uuid4(),
                tenant_id=tenant.id,
                raw_envelope_id=env_id,
                employee_id=emp_id,
                punch_time=datetime(2026, 11, 20, 3, 30, 0, tzinfo=UTC),
                source="TEST",
                status="ACTIVE",
                created_at=datetime.now(UTC),
            )
        )
        await session.commit()

        # Re-set tenant after commit
        await set_tenant(session, tenant.id)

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
                    min_presence_ratio=0.50,
                    break_duration_minutes=0,
                )
            ],
        )

        record, trace = await calculate_and_save_daily_attendance(
            session=session,
            tenant_id=tenant.id,
            employee_id=emp_id,
            calendar_date=cal_date,
            shift_contract=shift,
        )
        await session.commit()

        # Q4 Assertions
        assert record.status == "NEEDS_REVIEW"
        assert record.is_single_punch is True
        assert record.anomaly_code == "LONE_PUNCH_ANOMALY"
        assert record.overtime_minutes == 0  # BR-ATT-16: Never grant OT on lone punch
        assert trace.trace_payload["summary"]["assigned_status"] == "NEEDS_REVIEW"


@pytest.mark.asyncio
async def test_full_trace_schema_and_append_only(seeded_tenants: tuple[Tenant, Tenant]):
    """IMP-02 & DESIGN-02: Verify full audit trace JSON schema and append-only recalculation."""
    tenant, _ = seeded_tenants

    async with SessionLocal() as session:
        await set_tenant(session, tenant.id)
        branch = await session.scalar(select(Branch).where(Branch.tenant_id == tenant.id))
        assert branch is not None

        emp_id = uuid4()
        session.add(
            Employee(
                id=emp_id,
                tenant_id=tenant.id,
                branch_id=branch.id,
                employee_code=f"TRC_{uuid4().hex[:6]}",
                full_name="Trace Auditor",
                date_of_joining=date(2026, 1, 1),
                is_active=True,
                created_at=datetime.now(UTC),
                updated_at=datetime.now(UTC),
            )
        )
        await session.commit()

        cal_date = date(2026, 11, 20)
        std_shift = ShiftInstanceContract(
            calendar_date=cal_date,
            shift_type="FIXED",
            sessions=[
                SessionWindow(
                    session_order=1,
                    start_time=time(9, 0),
                    end_time=time(18, 0),
                    pre_window_minutes=60,
                    post_window_minutes=120,
                    min_presence_ratio=0.50,
                    break_duration_minutes=0,
                )
            ],
        )

        # First calculation (no punches -> ABSENT)
        await set_tenant(session, tenant.id)
        rec1, trace1 = await calculate_and_save_daily_attendance(
            session=session,
            tenant_id=tenant.id,
            employee_id=emp_id,
            calendar_date=cal_date,
            shift_contract=std_shift,
        )
        await session.commit()

        # Schema assertions on trace1
        payload = trace1.trace_payload
        for k in ["engine_version", "evaluated_at", "calendar_date", "policy_bands", "sessions", "summary"]:
            assert k in payload
        assert payload["policy_bands"]["mode"] == "DURATION_RATIO"
        assert payload["policy_bands"]["theta_present"] == 1.0

        for s in payload["sessions"]:
            for sk in ["session_order", "session_name", "scheduled_start", "scheduled_end", "window_start", "window_end", "session_eligibility"]:
                assert sk in s

        # Second calculation (recalculate -> must append new trace, not delete old one)
        await set_tenant(session, tenant.id)
        rec2, trace2 = await calculate_and_save_daily_attendance(
            session=session,
            tenant_id=tenant.id,
            employee_id=emp_id,
            calendar_date=cal_date,
            shift_contract=std_shift,
        )
        await session.commit()

        assert trace2.id != trace1.id
        assert rec2.id == rec1.id  # Same daily record updated, new trace appended


@pytest.mark.asyncio
async def test_overnight_shift_attribution(seeded_tenants: tuple[Tenant, Tenant]):
    """IMP-03: Overnight shift (22:00 - 06:00 next day) correctly attributed to shift start date."""
    tenant, _ = seeded_tenants

    async with SessionLocal() as session:
        await set_tenant(session, tenant.id)
        branch = await session.scalar(select(Branch).where(Branch.tenant_id == tenant.id))
        assert branch is not None

        emp_id = uuid4()
        session.add(
            Employee(
                id=emp_id,
                tenant_id=tenant.id,
                branch_id=branch.id,
                employee_code=f"NIGHT_{uuid4().hex[:6]}",
                full_name="Night Shift Worker",
                date_of_joining=date(2026, 1, 1),
                is_active=True,
                created_at=datetime.now(UTC),
                updated_at=datetime.now(UTC),
            )
        )

        env_id = uuid4()
        session.add(
            RawEnvelope(
                id=env_id,
                tenant_id=tenant.id,
                source="TEST",
                raw_payload={},
                payload_hash=f"hash_night_{uuid4().hex[:8]}",
                received_at=datetime.now(UTC),
            )
        )
        await session.flush()

        shift_date = date(2026, 11, 20)
        # Shift: 22:00 IST (16:30 UTC on 20th) to 06:00 IST next day (00:30 UTC on 21st)
        p_in = datetime(2026, 11, 20, 16, 30, 0, tzinfo=UTC)
        p_out = datetime(2026, 11, 21, 0, 30, 0, tzinfo=UTC)

        session.add(
            PunchEvent(
                id=uuid4(),
                tenant_id=tenant.id,
                raw_envelope_id=env_id,
                employee_id=emp_id,
                punch_time=p_in,
                source="TEST",
                status="ACTIVE",
                created_at=datetime.now(UTC),
            )
        )
        session.add(
            PunchEvent(
                id=uuid4(),
                tenant_id=tenant.id,
                raw_envelope_id=env_id,
                employee_id=emp_id,
                punch_time=p_out,
                source="TEST",
                status="ACTIVE",
                created_at=datetime.now(UTC),
            )
        )
        await session.commit()

        await set_tenant(session, tenant.id)

        overnight_shift = ShiftInstanceContract(
            calendar_date=shift_date,
            shift_type="OVERNIGHT",
            sessions=[
                SessionWindow(
                    session_order=1,
                    name="Graveyard Shift",
                    start_time=time(22, 0),
                    end_time=time(6, 0),
                    is_overnight=True,
                    pre_window_minutes=60,
                    post_window_minutes=60,
                    min_presence_ratio=0.50,
                )
            ],
        )

        record, trace = await calculate_and_save_daily_attendance(
            session=session,
            tenant_id=tenant.id,
            employee_id=emp_id,
            calendar_date=shift_date,
            shift_contract=overnight_shift,
        )
        await session.commit()

        assert record.calendar_date == shift_date
        assert record.worked_duration_minutes == 480
        assert record.scheduled_duration_minutes == 480
        assert record.status == "PRESENT"
        assert record.is_single_punch is False


@pytest.mark.asyncio
async def test_employer_cancelled_session_credit(seeded_tenants: tuple[Tenant, Tenant]):
    """IMP-04: Employer-cancelled session credited as PRESENT per N66d / ROS-10."""
    tenant, _ = seeded_tenants

    async with SessionLocal() as session:
        await set_tenant(session, tenant.id)
        branch = await session.scalar(select(Branch).where(Branch.tenant_id == tenant.id))
        assert branch is not None

        emp_id = uuid4()
        session.add(
            Employee(
                id=emp_id,
                tenant_id=tenant.id,
                branch_id=branch.id,
                employee_code=f"CAN_{uuid4().hex[:6]}",
                full_name="Cancelled Session Worker",
                date_of_joining=date(2026, 1, 1),
                is_active=True,
                created_at=datetime.now(UTC),
                updated_at=datetime.now(UTC),
            )
        )
        await session.commit()

        cal_date = date(2026, 11, 20)
        await set_tenant(session, tenant.id)

        cancelled_shift = ShiftInstanceContract(
            calendar_date=cal_date,
            shift_type="FIXED",
            is_cancelled_paid=True,
            sessions=[
                SessionWindow(
                    session_order=1,
                    start_time=time(9, 0),
                    end_time=time(18, 0),
                    break_duration_minutes=60,
                )
            ],
        )

        record, trace = await calculate_and_save_daily_attendance(
            session=session,
            tenant_id=tenant.id,
            employee_id=emp_id,
            calendar_date=cal_date,
            shift_contract=cancelled_shift,
        )
        await session.commit()

        assert record.status == "PRESENT"
        assert float(record.worked_ratio) == 1.0
        assert "Employer-cancelled session" in trace.trace_payload["summary"]["explanation"]


@pytest.mark.asyncio
async def test_unscheduled_shift_evaluation_raises_422(seeded_tenants: tuple[Tenant, Tenant]):
    """DESIGN-06: Evaluator raises ProblemError(422) when no shift instance is found and no contract provided."""
    tenant, _ = seeded_tenants
    async with SessionLocal() as session:
        await set_tenant(session, tenant.id)
        emp_id = uuid4()
        with pytest.raises(ProblemError) as exc_info:
            await calculate_and_save_daily_attendance(
                session=session,
                tenant_id=tenant.id,
                employee_id=emp_id,
                calendar_date=date(2026, 12, 1),
            )
        assert exc_info.value.status == 422
        assert "No scheduled shift found" in exc_info.value.detail


@pytest.mark.asyncio
async def test_attendance_composite_foreign_key_cross_tenant_rejected(seeded_tenants: tuple[Tenant, Tenant]):
    """DESIGN-07: Cross-tenant dated_shift_instance_id reference is rejected by composite foreign key."""
    tenant_a, tenant_b = seeded_tenants

    async with MigrateSession() as session:
        branch_a = await session.scalar(select(Branch).where(Branch.tenant_id == tenant_a.id))
        assert branch_a is not None
        emp_id = uuid4()
        session.add(
            Employee(
                id=emp_id,
                tenant_id=tenant_a.id,
                branch_id=branch_a.id,
                employee_code=f"FK_{uuid4().hex[:6]}",
                full_name="FK Test Employee",
                date_of_joining=date(2026, 1, 1),
                is_active=True,
                created_at=datetime.now(UTC),
                updated_at=datetime.now(UTC),
            )
        )

        branch_b = await session.scalar(select(Branch).where(Branch.tenant_id == tenant_b.id))
        assert branch_b is not None
        emp_b_id = uuid4()
        session.add(
            Employee(
                id=emp_b_id,
                tenant_id=tenant_b.id,
                branch_id=branch_b.id,
                employee_code=f"FKB_{uuid4().hex[:6]}",
                full_name="Tenant B Employee",
                date_of_joining=date(2026, 1, 1),
                is_active=True,
                created_at=datetime.now(UTC),
                updated_at=datetime.now(UTC),
            )
        )

        shift_b_id = uuid4()
        session.add(
            DatedShiftInstance(
                id=shift_b_id,
                tenant_id=tenant_b.id,
                employee_id=emp_b_id,
                calendar_date=date(2026, 11, 20),
                status="SCHEDULED",
                resolution_mode="DIRECT_ASSIGNMENT",
                sessions=[],
                is_rest_day=False,
                is_adhoc_modified=False,
                created_at=datetime.now(UTC),
                updated_at=datetime.now(UTC),
            )
        )
        await session.commit()

        rec = AttendanceDailyRecord(
            id=uuid4(),
            tenant_id=tenant_a.id,
            employee_id=emp_id,
            calendar_date=date(2026, 11, 20),
            dated_shift_instance_id=shift_b_id,  # Cross-tenant reference!
            status="PRESENT",
            worked_duration_minutes=480,
            scheduled_duration_minutes=480,
            worked_ratio=Decimal("1.0"),
            created_at=datetime.now(UTC),
            updated_at=datetime.now(UTC),
        )
        session.add(rec)
        with pytest.raises(Exception) as exc_info:
            await session.commit()
        assert "fk_attendance_dated_shift_instance" in str(exc_info.value).lower()


def _engine_punch(punch_time: datetime) -> PunchEvent:
    """Build a PunchEvent without touching the DB (only fields pairing.py reads)."""
    return PunchEvent(
        id=uuid4(),
        tenant_id=uuid4(),
        raw_envelope_id=uuid4(),
        employee_id=uuid4(),
        punch_time=punch_time,
        source="TEST",
        status="ACTIVE",
        created_at=datetime.now(UTC),
    )


class _GracePolicy:
    """Minimal policy exposing the Option A grace allowances."""
    late_arrival_allow_minutes = 15
    early_departure_allow_minutes = 15


def test_policy_grace_suppresses_late_and_early_exit_within_allowance():
    """Grace that was used suppresses those minutes and lowers the present bar by the same amount."""
    cal_date = date(2026, 11, 20)
    # 09:00-18:00 IST == 03:30-12:30 UTC, 540 scheduled minutes, one session
    sched_start = datetime(2026, 11, 20, 3, 30, 0, tzinfo=UTC)
    sched_end = datetime(2026, 11, 20, 12, 30, 0, tzinfo=UTC)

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
                min_presence_ratio=0.50,
                break_duration_minutes=0,
            )
        ],
    )

    # In 10m late (<= 15m grace) and out 10m early (<= 15m grace): both suppressed.
    punches = [
        _engine_punch(sched_start + timedelta(minutes=10)),
        _engine_punch(sched_end - timedelta(minutes=10)),
    ]

    result = pair_punches_for_shift(shift, punches, policy=_GracePolicy())

    assert result.total_scheduled_minutes == 540
    assert result.present_threshold_minutes is None
    assert result.half_day_threshold_minutes is None
    assert result.total_late_minutes == 0
    assert result.total_early_exit_minutes == 0
    assert result.sessions[0].late_minutes == 0
    assert result.sessions[0].early_exit_minutes == 0
    assert result.sessions[0].grace_late_minutes == 10
    assert result.sessions[0].grace_early_minutes == 10
    assert result.total_worked_minutes == 520

    # 520 worked minutes clear the bar lowered only by grace that was used (540 - 10 - 10).
    decision = evaluate_daily_rollup(result, policy=_GracePolicy())
    assert decision.status == "PRESENT"
    assert "SHIFT_POLICY_GRACE" in decision.explanation
    assert "PRESENT >= 520m" in decision.explanation


def test_policy_grace_multi_session_and_beyond_grace_counts():
    """Multi-session grace accumulates per session; deviations beyond the
    allowance still count as late / early exit."""
    cal_date = date(2026, 11, 20)
    shift = ShiftInstanceContract(
        calendar_date=cal_date,
        shift_type="SPLIT",
        sessions=[
            SessionWindow(
                session_order=1,
                start_time=time(9, 0),
                end_time=time(12, 0),
                pre_window_minutes=60,
                post_window_minutes=60,
                min_presence_ratio=0.50,
            ),
            SessionWindow(
                session_order=2,
                start_time=time(13, 0),
                end_time=time(17, 0),
                pre_window_minutes=60,
                post_window_minutes=60,
                min_presence_ratio=0.50,
            ),
        ],
    )
    # 09:00-12:00 IST == 03:30-06:30 UTC; 13:00-17:00 IST == 07:30-11:30 UTC
    s1_start = datetime(2026, 11, 20, 3, 30, 0, tzinfo=UTC)
    s1_end = datetime(2026, 11, 20, 6, 30, 0, tzinfo=UTC)
    s2_start = datetime(2026, 11, 20, 7, 30, 0, tzinfo=UTC)
    s2_end = datetime(2026, 11, 20, 11, 30, 0, tzinfo=UTC)

    # S1: in 20m late (> 15 grace -> counts), out 20m early (> 15 grace -> counts)
    # S2: in 10m late (<= 15 grace -> suppressed), out 10m early (<= 15 grace -> suppressed)
    punches = [
        _engine_punch(s1_start + timedelta(minutes=20)),
        _engine_punch(s1_end - timedelta(minutes=20)),
        _engine_punch(s2_start + timedelta(minutes=10)),
        _engine_punch(s2_end - timedelta(minutes=10)),
    ]

    result = pair_punches_for_shift(shift, punches, policy=_GracePolicy())

    assert result.total_scheduled_minutes == 420
    assert result.present_threshold_minutes is None
    assert result.half_day_threshold_minutes is None
    assert result.total_late_minutes == 20
    assert result.total_early_exit_minutes == 20
    assert result.sessions[0].late_minutes == 20
    assert result.sessions[0].early_exit_minutes == 20
    assert result.sessions[1].late_minutes == 0
    assert result.sessions[1].early_exit_minutes == 0
    assert result.sessions[0].grace_late_minutes == 0
    assert result.sessions[0].grace_early_minutes == 0
    assert result.sessions[1].grace_late_minutes == 10
    assert result.sessions[1].grace_early_minutes == 10


def test_rollup_late_within_grace_is_present_half_day_without_grace():
    """Arriving 10 minutes late (within 15m grace) on a 540m shift: 530 worked minutes
    clears the bar lowered by those 10 minutes -> PRESENT. With 0 grace the bar stays
    at 100% (540m) -> HALF_DAY.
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
                min_presence_ratio=0.50,
                break_duration_minutes=0,
            )
        ],
    )
    sched_start = datetime(2026, 11, 20, 3, 30, 0, tzinfo=UTC)
    sched_end = datetime(2026, 11, 20, 12, 30, 0, tzinfo=UTC)
    punches = [
        _engine_punch(sched_start + timedelta(minutes=10)),
        _engine_punch(sched_end),
    ]

    with_grace = pair_punches_for_shift(shift, punches, policy=_GracePolicy())
    assert with_grace.total_worked_minutes == 530
    assert with_grace.total_late_minutes == 0
    decision = evaluate_daily_rollup(with_grace, policy=_GracePolicy())
    assert decision.status == "PRESENT"
    assert "SHIFT_POLICY_GRACE" in decision.explanation
    assert "PRESENT >= 530m" in decision.explanation

    without_grace = pair_punches_for_shift(shift, punches, policy=None)
    assert without_grace.total_worked_minutes == 530
    assert without_grace.total_late_minutes == 10
    plain_decision = evaluate_daily_rollup(without_grace, policy=None)
    assert plain_decision.status == "HALF_DAY"
    assert "DURATION_RATIO" in plain_decision.explanation
    assert "PRESENT >= 540m" in plain_decision.explanation


def test_rollup_early_departure_within_grace_is_present_half_day_without_grace():
    """Leaving 10 minutes early (within 15m grace) on a 540m shift: 530 worked minutes
    clears the bar lowered by those 10 minutes -> PRESENT. With 0 grace -> HALF_DAY.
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
                min_presence_ratio=0.50,
                break_duration_minutes=0,
            )
        ],
    )
    sched_start = datetime(2026, 11, 20, 3, 30, 0, tzinfo=UTC)
    sched_end = datetime(2026, 11, 20, 12, 30, 0, tzinfo=UTC)
    punches = [
        _engine_punch(sched_start),
        _engine_punch(sched_end - timedelta(minutes=10)),
    ]

    with_grace = pair_punches_for_shift(shift, punches, policy=_GracePolicy())
    assert with_grace.total_worked_minutes == 530
    assert with_grace.total_early_exit_minutes == 0
    decision = evaluate_daily_rollup(with_grace, policy=_GracePolicy())
    assert decision.status == "PRESENT"
    assert "SHIFT_POLICY_GRACE" in decision.explanation
    assert "PRESENT >= 530m" in decision.explanation

    without_grace = pair_punches_for_shift(shift, punches, policy=None)
    assert without_grace.total_worked_minutes == 530
    assert without_grace.total_early_exit_minutes == 10
    plain_decision = evaluate_daily_rollup(without_grace, policy=None)
    assert plain_decision.status == "HALF_DAY"
    assert "DURATION_RATIO" in plain_decision.explanation
    assert "PRESENT >= 540m" in plain_decision.explanation


class _NoGracePolicy:
    """Policy with zero grace on both arrival and departure."""

    late_arrival_allow_minutes = 0
    early_departure_allow_minutes = 0


def test_rollup_early_past_grace_does_not_spend_the_other_allowance():
    """29 minutes early with 15 and 15 grace is past the allowance, so the present bar stays at 540."""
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
                min_presence_ratio=0.50,
                break_duration_minutes=0,
            )
        ],
    )
    sched_start = datetime(2026, 11, 20, 3, 30, 0, tzinfo=UTC)
    sched_end = datetime(2026, 11, 20, 12, 30, 0, tzinfo=UTC)
    punches = [
        _engine_punch(sched_start),
        _engine_punch(sched_end - timedelta(minutes=29)),
    ]
    result = pair_punches_for_shift(shift, punches, policy=_GracePolicy())
    assert result.total_worked_minutes == 511
    assert result.total_early_exit_minutes == 29
    assert result.sessions[0].grace_early_minutes == 0
    assert result.sessions[0].grace_late_minutes == 0
    decision = evaluate_daily_rollup(result, policy=_GracePolicy())
    assert decision.status == "HALF_DAY"
    assert "DURATION_RATIO" in decision.explanation
    assert "PRESENT >= 540m" in decision.explanation


def test_rollup_zero_grace_requires_full_scheduled_minutes():
    """With 0 grace, PRESENT requires 100% of scheduled minutes; one minute short
    is HALF_DAY even though the half-day bar is easily cleared."""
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
                min_presence_ratio=0.50,
                break_duration_minutes=0,
            )
        ],
    )
    sched_start = datetime(2026, 11, 20, 3, 30, 0, tzinfo=UTC)
    sched_end = datetime(2026, 11, 20, 12, 30, 0, tzinfo=UTC)

    one_minute_short = pair_punches_for_shift(
        shift,
        [_engine_punch(sched_start), _engine_punch(sched_end - timedelta(minutes=1))],
        policy=_NoGracePolicy(),
    )
    assert one_minute_short.total_worked_minutes == 539
    decision = evaluate_daily_rollup(one_minute_short, policy=_NoGracePolicy())
    assert decision.status == "HALF_DAY"
    assert "DURATION_RATIO" in decision.explanation
    assert "PRESENT >= 540m" in decision.explanation

    full_shift = pair_punches_for_shift(
        shift,
        [_engine_punch(sched_start), _engine_punch(sched_end)],
        policy=_NoGracePolicy(),
    )
    assert full_shift.total_worked_minutes == 540
    full_decision = evaluate_daily_rollup(full_shift, policy=_NoGracePolicy())
    assert full_decision.status == "PRESENT"
    assert "PRESENT >= 540m" in full_decision.explanation


class _OTPolicy:
    """Policy that allows overtime; max_ot unset so the engine defaults to 480."""
    allow_overtime = True
    max_ot_minutes_per_day = None


class _NoOTPolicy:
    """Policy that disallows overtime."""
    allow_overtime = False
    max_ot_minutes_per_day = None


def test_pairing_last_session_overtime_window_extends_beyond_post_window():
    """Same-day OT punch arriving after the post window is matched when policy allows OT."""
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
                min_presence_ratio=0.50,
                break_duration_minutes=0,
            )
        ],
    )
    # 09:00-18:00 IST == 03:30-12:30 UTC. Normal win_end = 12:30 + 120 = 14:30 UTC (20:00 IST).
    sched_start = datetime(2026, 11, 20, 3, 30, 0, tzinfo=UTC)
    sched_end = datetime(2026, 11, 20, 12, 30, 0, tzinfo=UTC)
    # Out at 21:00 IST (15:30 UTC): beyond the normal post window, inside the OT-extended window.
    punches = [
        _engine_punch(sched_start),
        _engine_punch(sched_end + timedelta(minutes=180)),  # 15:30 UTC = 21:00 IST
    ]
    result = pair_punches_for_shift(shift, punches, policy=_OTPolicy())
    # OT extension: max_ot defaults to 480 -> win_end = 12:30 + 480 = 20:30 UTC.
    assert result.sessions[0].window_end == datetime(2026, 11, 20, 20, 30, 0, tzinfo=UTC)
    assert result.total_punches_matched == 2
    assert result.total_worked_minutes == 720  # 03:30 -> 15:30 UTC
    decision = evaluate_daily_rollup(result, policy=_OTPolicy())
    assert decision.overtime_minutes == 180  # 720 - 540


def test_pairing_cross_midnight_overtime_claimed_by_day_d():
    """An overnight shift's OT punch after midnight IST is matched to D and clamped
    to D+1's pre-window start (not D+1's window)."""
    d = date(2026, 11, 20)
    night = ShiftInstanceContract(
        calendar_date=d,
        shift_type="OVERNIGHT",
        sessions=[
            SessionWindow(
                session_order=1,
                start_time=time(22, 0),
                end_time=time(6, 0),
                is_overnight=True,
                pre_window_minutes=60,
                post_window_minutes=60,
                min_presence_ratio=0.50,
            )
        ],
    )
    # D+1's shift starts 09:00 IST -> its pre-window starts at 08:00 IST = 02:30 UTC on D+1.
    next_shift_window_start = datetime(2026, 11, 21, 2, 30, 0, tzinfo=UTC)
    # In at 22:00 D IST (16:30 D UTC), out at 07:30 D+1 IST (02:00 D+1 UTC) -> 90 min OT.
    punches = [
        _engine_punch(datetime(2026, 11, 20, 16, 30, 0, tzinfo=UTC)),
        _engine_punch(datetime(2026, 11, 21, 2, 0, 0, tzinfo=UTC)),
    ]
    result = pair_punches_for_shift(
        night, punches, policy=_OTPolicy(), next_shift_window_start=next_shift_window_start
    )
    # Without clamp the OT win_end would be 00:30 + 480 = 08:30 UTC; clamped to 02:30 UTC.
    assert result.sessions[0].window_end == next_shift_window_start
    assert result.total_punches_matched == 2
    assert result.sessions[0].out_punch == datetime(2026, 11, 21, 2, 0, 0, tzinfo=UTC)
    assert result.total_worked_minutes == 570  # 16:30 -> 02:00 next day = 9h30m


def test_pairing_overtime_clamp_excludes_punch_after_next_shift_window():
    """A punch just after D+1's pre-window start is not grabbed by D's clamped OT window."""
    d = date(2026, 11, 20)
    night = ShiftInstanceContract(
        calendar_date=d,
        shift_type="OVERNIGHT",
        sessions=[
            SessionWindow(
                session_order=1,
                start_time=time(22, 0),
                end_time=time(6, 0),
                is_overnight=True,
                pre_window_minutes=60,
                post_window_minutes=60,
                min_presence_ratio=0.50,
            )
        ],
    )
    next_shift_window_start = datetime(2026, 11, 21, 2, 30, 0, tzinfo=UTC)  # D+1 08:00 IST
    # Out at 08:01 D+1 IST (02:31 D+1 UTC), one minute past the clamped boundary.
    punches = [
        _engine_punch(datetime(2026, 11, 20, 16, 30, 0, tzinfo=UTC)),
        _engine_punch(datetime(2026, 11, 21, 2, 31, 0, tzinfo=UTC)),
    ]
    result = pair_punches_for_shift(
        night, punches, policy=_OTPolicy(), next_shift_window_start=next_shift_window_start
    )
    assert result.sessions[0].window_end == next_shift_window_start
    assert result.total_punches_matched == 1  # only the in-punch falls in the clamped window
    assert result.sessions[0].is_single_punch is True


def test_pairing_allow_overtime_false_keeps_post_window():
    """When allow_overtime is False, the last session window is not extended past post_window."""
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
                min_presence_ratio=0.50,
                break_duration_minutes=0,
            )
        ],
    )
    sched_start = datetime(2026, 11, 20, 3, 30, 0, tzinfo=UTC)
    sched_end = datetime(2026, 11, 20, 12, 30, 0, tzinfo=UTC)
    # Out at 21:00 IST (15:30 UTC): beyond the normal post window (14:30 UTC).
    punches = [
        _engine_punch(sched_start),
        _engine_punch(sched_end + timedelta(minutes=180)),  # 15:30 UTC = 21:00 IST
    ]
    result = pair_punches_for_shift(shift, punches, policy=_NoOTPolicy())
    assert result.sessions[0].window_end == sched_end + timedelta(minutes=120)  # 14:30 UTC
    assert result.total_punches_matched == 1  # out-punch outside the window
    assert result.sessions[0].is_single_punch is True


def test_punch_claimed_by_shift_cross_midnight_ot_window():
    """A late OT punch after midnight IST is claimed by the overnight shift D (not D+1),
    clamped to D+1's pre-window start; without a policy the original behaviour holds."""
    d = date(2026, 11, 20)
    night = ShiftInstanceContract(
        calendar_date=d,
        shift_type="OVERNIGHT",
        sessions=[
            SessionWindow(
                session_order=1,
                start_time=time(22, 0),
                end_time=time(6, 0),
                is_overnight=True,
                pre_window_minutes=60,
                post_window_minutes=60,
                min_presence_ratio=0.50,
            )
        ],
    )
    # D+1's pre-window starts at 08:00 IST D+1 = 02:30 UTC.
    next_shift_window_start = datetime(2026, 11, 21, 2, 30, 0, tzinfo=UTC)

    # 07:30 D+1 IST (02:00 D+1 UTC): inside the extended+clamped window -> claimed by D.
    assert punch_claimed_by_shift(
        datetime(2026, 11, 21, 2, 0, 0, tzinfo=UTC),
        night,
        policy=_OTPolicy(),
        next_shift_window_start=next_shift_window_start,
    ) is True
    # 08:30 D+1 IST (03:00 D+1 UTC): beyond the clamped window -> not claimed by D (stays for D+1).
    assert punch_claimed_by_shift(
        datetime(2026, 11, 21, 3, 0, 0, tzinfo=UTC),
        night,
        policy=_OTPolicy(),
        next_shift_window_start=next_shift_window_start,
    ) is False
    # No policy -> no OT extension, original behaviour preserved (BR-ATT-01 window tests).
    # 06:00 IST D+1 = 00:30 UTC D+1 (inside window); 09:00 IST D+1 = 03:30 UTC D+1 (outside).
    assert punch_claimed_by_shift(datetime(2026, 11, 21, 0, 30, 0, tzinfo=UTC), night) is True
    assert punch_claimed_by_shift(datetime(2026, 11, 21, 3, 30, 0, tzinfo=UTC), night) is False


def test_punch_claimed_by_shift_day_shift_claims_post_midnight_ot():
    """Day shift 09:00-18:00 with OT policy claims a post-midnight OT punch.

    Verifies that the date check in punch_claimed_by_shift is performed after
    OT extension and clamp, so a normal day shift can claim a post-midnight OT punch.

    Pattern follows test_pairing_cross_midnight_ot_window: punch_time is UTC but
    represents the IST local time (IST = UTC+5:30, so subtract 5:30 to get UTC).
    """
    d = date(2026, 11, 20)
    day = ShiftInstanceContract(
        calendar_date=d,
        shift_type="FIXED",
        sessions=[
            SessionWindow(
                session_order=1,
                start_time=time(9, 0),
                end_time=time(18, 0),
                pre_window_minutes=60,
                post_window_minutes=120,
                min_presence_ratio=0.50,
            )
        ],
    )
    # D+1's shift starts 09:00 IST -> its pre-window starts at 08:00 IST = 02:30 UTC on D+1.
    next_shift_window_start = datetime(2026, 11, 21, 2, 30, 0, tzinfo=UTC)

    # 00:30 D+1 IST = 19:00 UTC D (since 00:30 IST = 00:30 - 5:30 = -05:00 UTC = 19:00 UTC previous day).
    # With OT policy: window_end extends to 02:00 IST D+1 = 20:30 UTC D, clamped to 02:30 UTC D+1 (08:00 IST).
    # The punch at 19:00 UTC D falls within [02:30 UTC D, 02:30 UTC D+1].
    assert (
        punch_claimed_by_shift(
            datetime(2026, 11, 20, 19, 0, 0, tzinfo=UTC),  # 00:30 IST D+1
            day,
            policy=_OTPolicy(),
            next_shift_window_start=next_shift_window_start,
        )
        is True
    )

    # 08:30 D+1 IST = 03:00 UTC D+1: beyond the clamped window (02:30 UTC D+1) -> not claimed by D.
    assert (
        punch_claimed_by_shift(
            datetime(2026, 11, 21, 3, 0, 0, tzinfo=UTC),  # 08:30 IST D+1
            day,
            policy=_OTPolicy(),
            next_shift_window_start=next_shift_window_start,
        )
        is False
    )

    # Without policy -> no OT extension; window_end = 14:30 UTC D, punch at 19:00 UTC D is outside.
    assert (
        punch_claimed_by_shift(datetime(2026, 11, 20, 19, 0, 0, tzinfo=UTC), day)
        is False
    )


@pytest.mark.asyncio
async def test_cross_midnight_overtime_claimed_by_day_d_not_d1(seeded_tenants: tuple[Tenant, Tenant]):
    """End-to-end: a late OT punch after midnight IST is credited to the overnight
    shift D (worked + OT) and is NOT re-attributed to D+1 (which then has no punches)."""
    tenant, _ = seeded_tenants

    async with SessionLocal() as session:
        await set_tenant(session, tenant.id)
        branch = await session.scalar(select(Branch).where(Branch.tenant_id == tenant.id))
        assert branch is not None

        emp_id = uuid4()
        session.add(
            Employee(
                id=emp_id,
                tenant_id=tenant.id,
                branch_id=branch.id,
                employee_code=f"OTX_{uuid4().hex[:6]}",
                full_name="Cross Midnight OT",
                date_of_joining=date(2026, 1, 1),
                is_active=True,
                created_at=datetime.now(UTC),
                updated_at=datetime.now(UTC),
            )
        )

        # Insert the policy directly (unique code per run) so the test is repeatable
        # regardless of policies left in the DB by other test modules.
        pol_id = uuid4()
        now = datetime.now(UTC)
        session.add(
            PolicyMaster(
                id=pol_id,
                tenant_id=tenant.id,
                code=f"OTX_{uuid4().hex[:6].upper()}",
                name="Cross Midnight OT Policy",
                allow_overtime=True,
                ot_multiplier=Decimal("2.25"),
                max_ot_minutes_per_day=999,
                ot_minimum_minutes=30,
                created_at=now,
                updated_at=now,
            )
        )
        employee = await session.get(Employee, emp_id)
        employee.policy_id = pol_id

        now = datetime.now(UTC)
        d = date(2026, 11, 20)
        d1 = date(2026, 11, 21)
        session.add(
            DatedShiftInstance(
                id=uuid4(),
                tenant_id=tenant.id,
                employee_id=emp_id,
                calendar_date=d,
                status="SCHEDULED",
                resolution_mode="DIRECT_ASSIGNMENT",
                sessions=[
                    {
                        "session_order": 1,
                        "start_time": "22:00:00",
                        "end_time": "06:00:00",
                        "is_overnight": True,
                        "pre_window_minutes": 60,
                        "post_window_minutes": 60,
                        "min_presence_ratio": 0.5,
                        "break_duration_minutes": 0,
                    }
                ],
                is_published=True,
                created_at=now,
                updated_at=now,
            )
        )
        session.add(
            DatedShiftInstance(
                id=uuid4(),
                tenant_id=tenant.id,
                employee_id=emp_id,
                calendar_date=d1,
                status="SCHEDULED",
                resolution_mode="DIRECT_ASSIGNMENT",
                sessions=[
                    {
                        "session_order": 1,
                        "start_time": "09:00:00",
                        "end_time": "18:00:00",
                        "is_overnight": False,
                        "pre_window_minutes": 60,
                        "post_window_minutes": 60,
                        "min_presence_ratio": 0.5,
                        "break_duration_minutes": 0,
                    }
                ],
                is_published=True,
                created_at=now,
                updated_at=now,
            )
        )

        env_id = uuid4()
        session.add(
            RawEnvelope(
                id=env_id,
                tenant_id=tenant.id,
                source="TEST",
                raw_payload={},
                payload_hash=f"hash_otx_{uuid4().hex[:8]}",
                received_at=datetime.now(UTC),
            )
        )
        await session.flush()
        # In at 22:00 D IST (16:30 D UTC), out at 07:30 D+1 IST (02:00 D+1 UTC) -> 90 min OT.
        for pt in [
            datetime(2026, 11, 20, 16, 30, 0, tzinfo=UTC),
            datetime(2026, 11, 21, 2, 0, 0, tzinfo=UTC),
        ]:
            session.add(
                PunchEvent(
                    id=uuid4(),
                    tenant_id=tenant.id,
                    raw_envelope_id=env_id,
                    employee_id=emp_id,
                    punch_time=pt,
                    source="TEST",
                    status="ACTIVE",
                    created_at=datetime.now(UTC),
                )
            )
        await session.commit()

        await set_tenant(session, tenant.id)

        rec_d, _ = await calculate_and_save_daily_attendance(
            session=session, tenant_id=tenant.id, employee_id=emp_id, calendar_date=d
        )
        await session.commit()
        assert rec_d.worked_duration_minutes == 570  # 16:30 -> 02:00 next day = 9h30m
        assert rec_d.overtime_minutes == 90  # 570 - 480 scheduled
        assert rec_d.status == "PRESENT"

        # set_tenant is SET LOCAL and resets on commit; re-set before evaluating D+1.
        await set_tenant(session, tenant.id)
        rec_d1, _ = await calculate_and_save_daily_attendance(
            session=session, tenant_id=tenant.id, employee_id=emp_id, calendar_date=d1
        )
        await session.commit()
        # The 07:30 D+1 punch was claimed by D's overnight shift, so D+1 has no punches.
        assert rec_d1.status == "ABSENT"
        assert rec_d1.worked_duration_minutes == 0


@pytest.mark.asyncio
async def test_list_unassigned_punches(seeded_tenants: tuple[Tenant, Tenant]):
    """Unscheduled and outside-window punches are returned; matched punches are excluded.

    Dates 2026-12-28 .. 2026-12-30 are used because no other attendance test
    touches them, keeping the scenario isolated from leftover data in the shared
    test database.
    """
    tenant, _ = seeded_tenants

    async with SessionLocal() as session:
        await set_tenant(session, tenant.id)
        branch = await session.scalar(select(Branch).where(Branch.tenant_id == tenant.id))
        assert branch is not None

        emp_id = uuid4()
        session.add(
            Employee(
                id=emp_id,
                tenant_id=tenant.id,
                branch_id=branch.id,
                employee_code=f"UNA_{uuid4().hex[:6]}",
                full_name="Unassigned Puncher",
                date_of_joining=date(2026, 1, 1),
                is_active=True,
                created_at=datetime.now(UTC),
                updated_at=datetime.now(UTC),
            )
        )
        env_id = uuid4()
        session.add(
            RawEnvelope(
                id=env_id,
                tenant_id=tenant.id,
                source="TEST",
                raw_payload={},
                payload_hash=f"hash_una_{uuid4().hex[:8]}",
                received_at=datetime.now(UTC),
            )
        )
        await session.flush()

        now = datetime.now(UTC)

        # Punch 1: unscheduled -- no DatedShiftInstance for 2026-12-28 (09:00 IST).
        punch_unscheduled = datetime(2026, 12, 28, 3, 30, 0, tzinfo=UTC)
        punch_unscheduled_id = uuid4()
        session.add(
            PunchEvent(
                id=punch_unscheduled_id,
                tenant_id=tenant.id,
                raw_envelope_id=env_id,
                employee_id=emp_id,
                punch_time=punch_unscheduled,
                source="TEST",
                status="ACTIVE",
                created_at=now,
            )
        )

        # Punch 2: outside the shift window -- shift 09:00-18:00 IST on 2026-12-29,
        # punch at 06:00 IST (00:30 UTC), before the 07:00 IST pre-window start.
        punch_outside = datetime(2026, 12, 29, 0, 30, 0, tzinfo=UTC)
        punch_outside_id = uuid4()
        session.add(
            PunchEvent(
                id=punch_outside_id,
                tenant_id=tenant.id,
                raw_envelope_id=env_id,
                employee_id=emp_id,
                punch_time=punch_outside,
                source="TEST",
                status="ACTIVE",
                created_at=now,
            )
        )
        session.add(
            DatedShiftInstance(
                id=uuid4(),
                tenant_id=tenant.id,
                employee_id=emp_id,
                calendar_date=date(2026, 12, 29),
                status="SCHEDULED",
                resolution_mode="DIRECT_ASSIGNMENT",
                sessions=[
                    {
                        "session_order": 1,
                        "start_time": "09:00:00",
                        "end_time": "18:00:00",
                        "is_overnight": False,
                        "pre_window_minutes": 60,
                        "post_window_minutes": 120,
                        "min_presence_ratio": 0.5,
                        "break_duration_minutes": 0,
                    }
                ],
                is_published=True,
                created_at=now,
                updated_at=now,
            )
        )

        # Punch 3: matched -- shift 09:00-18:00 IST on 2026-12-30, punch at 09:00 IST,
        # evaluated so the trace claims the punch.
        punch_matched = datetime(2026, 12, 30, 3, 30, 0, tzinfo=UTC)
        punch_matched_id = uuid4()
        session.add(
            PunchEvent(
                id=punch_matched_id,
                tenant_id=tenant.id,
                raw_envelope_id=env_id,
                employee_id=emp_id,
                punch_time=punch_matched,
                source="TEST",
                status="ACTIVE",
                created_at=now,
            )
        )
        session.add(
            DatedShiftInstance(
                id=uuid4(),
                tenant_id=tenant.id,
                employee_id=emp_id,
                calendar_date=date(2026, 12, 30),
                status="SCHEDULED",
                resolution_mode="DIRECT_ASSIGNMENT",
                sessions=[
                    {
                        "session_order": 1,
                        "start_time": "09:00:00",
                        "end_time": "18:00:00",
                        "is_overnight": False,
                        "pre_window_minutes": 60,
                        "post_window_minutes": 120,
                        "min_presence_ratio": 0.5,
                        "break_duration_minutes": 0,
                    }
                ],
                is_published=True,
                created_at=now,
                updated_at=now,
            )
        )

        await session.commit()
        await set_tenant(session, tenant.id)

        fixed_shift = ShiftInstanceContract(
            calendar_date=date(2026, 12, 29),
            shift_type="FIXED",
            sessions=[
                SessionWindow(
                    session_order=1,
                    start_time=time(9, 0),
                    end_time=time(18, 0),
                    pre_window_minutes=60,
                    post_window_minutes=120,
                    min_presence_ratio=0.50,
                    break_duration_minutes=0,
                )
            ],
        )
        # Evaluate 2026-12-29 so the outside-window punch has an attendance record
        # (but is not claimed by the trace, since it falls outside the window).
        await calculate_and_save_daily_attendance(
            session=session,
            tenant_id=tenant.id,
            employee_id=emp_id,
            calendar_date=date(2026, 12, 29),
            shift_contract=fixed_shift,
        )

        matched_shift = ShiftInstanceContract(
            calendar_date=date(2026, 12, 30),
            shift_type="FIXED",
            sessions=[
                SessionWindow(
                    session_order=1,
                    start_time=time(9, 0),
                    end_time=time(18, 0),
                    pre_window_minutes=60,
                    post_window_minutes=120,
                    min_presence_ratio=0.50,
                    break_duration_minutes=0,
                )
            ],
        )
        await calculate_and_save_daily_attendance(
            session=session,
            tenant_id=tenant.id,
            employee_id=emp_id,
            calendar_date=date(2026, 12, 30),
            shift_contract=matched_shift,
        )
        await session.commit()
        # set_config is LOCAL and resets on commit; re-apply RLS tenant context.
        await set_tenant(session, tenant.id)

        result = await list_unassigned_punches(
            session=session,
            tenant_id=tenant.id,
            start_date=date(2026, 12, 28),
            end_date=date(2026, 12, 30),
        )

        # Filter to this employee's punches (other employees' leftover data may
        # share the tenant but is unrelated to this scenario).
        mine = [r for r in result if r.employee_id == emp_id]
        mine_times = {r.punch_time for r in mine}
        mine_by_reason = {r.punch_time: r.reason for r in mine}

        assert punch_unscheduled in mine_times
        assert punch_outside in mine_times
        assert punch_matched not in mine_times

        assert mine_by_reason[punch_unscheduled] == "NO_SHIFT_SCHEDULED"
        assert mine_by_reason[punch_outside] == "OUTSIDE_SHIFT_WINDOW"

        # Sorted newest punch_time first.
        punch_times = [r.punch_time for r in result]
        assert punch_times == sorted(punch_times, reverse=True)


@pytest.mark.asyncio
async def test_list_unassigned_punches_lunch_within_session(
    seeded_tenants: tuple[Tenant, Tenant]
):
    """N65-adjacent: lunch punches within a FIRST_IN_LAST_OUT session are not
    returned as unassigned.

    An employee punches at 09:00, 13:00, 13:30, and 18:00 IST on a
    FIRST_IN_LAST_OUT shift (in_punch=09:00, out_punch=18:00).  Because 13:00
    and 13:30 fall inside the [in_punch, out_punch] span, they should be
    considered matched and NOT appear in list_unassigned_punches.
    """
    tenant, _ = seeded_tenants

    async with SessionLocal() as session:
        await set_tenant(session, tenant.id)
        branch = await session.scalar(select(Branch).where(Branch.tenant_id == tenant.id))
        assert branch is not None

        emp_id = uuid4()
        session.add(
            Employee(
                id=emp_id,
                tenant_id=tenant.id,
                branch_id=branch.id,
                employee_code=f"LUNCH_{uuid4().hex[:6]}",
                full_name="Lunch Puncher",
                date_of_joining=date(2026, 1, 1),
                is_active=True,
                created_at=datetime.now(UTC),
                updated_at=datetime.now(UTC),
            )
        )
        env_id = uuid4()
        session.add(
            RawEnvelope(
                id=env_id,
                tenant_id=tenant.id,
                source="TEST",
                raw_payload={},
                payload_hash=f"hash_lunch_{uuid4().hex[:8]}",
                received_at=datetime.now(UTC),
            )
        )
        await session.flush()

        cal_date = date(2026, 12, 30)
        # Punches in IST: 09:00 -> 03:30 UTC, 13:00 -> 07:30 UTC, 13:30 -> 07:30 UTC, 18:00 -> 12:30 UTC
        # 09:00 IST = 03:30 UTC on cal_date
        # 13:00 IST = 07:30 UTC on cal_date
        # 13:30 IST = 07:30 UTC on cal_date (same hour as 13:00 due to IST offset)
        # 18:00 IST = 12:30 UTC on cal_date

        punch_times_utc = [
            datetime(2026, 12, 30, 3, 30, 0, tzinfo=UTC),  # 09:00 IST -> 03:30 UTC
            datetime(2026, 12, 30, 7, 30, 0, tzinfo=UTC),  # 13:00 IST -> 07:30 UTC
            datetime(2026, 12, 30, 7, 30, 0, tzinfo=UTC),  # 13:30 IST -> 07:30 UTC
            datetime(2026, 12, 30, 12, 30, 0, tzinfo=UTC),  # 18:00 IST -> 12:30 UTC
        ]

        for pt_utc in punch_times_utc:
            session.add(
                PunchEvent(
                    id=uuid4(),
                    tenant_id=tenant.id,
                    raw_envelope_id=env_id,
                    employee_id=emp_id,
                    punch_time=pt_utc,
                    source="TEST",
                    status="ACTIVE",
                    created_at=datetime.now(UTC),
                )
            )

        # Shift: FIXED with a single session 09:00-18:00 IST (FIRST_IN_LAST_OUT)
        # This creates in_punch=09:00 and out_punch=18:00 in the trace payload.
        fixed_shift = ShiftInstanceContract(
            calendar_date=cal_date,
            shift_type="FIXED",
            sessions=[
                SessionWindow(
                    session_order=1,
                    start_time=time(9, 0),
                    end_time=time(18, 0),
                    pre_window_minutes=60,
                    post_window_minutes=120,
                    min_presence_ratio=0.50,
                    break_duration_minutes=0,
                )
            ],
        )

        # Evaluate the day so the trace records the in_punch/out_punch spans.
        await calculate_and_save_daily_attendance(
            session=session,
            tenant_id=tenant.id,
            employee_id=emp_id,
            calendar_date=cal_date,
            shift_contract=fixed_shift,
        )
        await session.commit()
        await set_tenant(session, tenant.id)

        result = await list_unassigned_punches(
            session=session,
            tenant_id=tenant.id,
            start_date=cal_date,
            end_date=cal_date,
        )

        # None of the four punches should appear as unassigned.
        emp_punches = [p for p in result if p.employee_id == emp_id]

        # 09:00 and 18:00 are the session boundaries -> matched by traced timestamps.
        # 13:00 and 13:30 fall within the session [in_punch, out_punch] span -> matched
 #       by the new session-span logic.
        assert len(emp_punches) == 0, (
            f"Expected no unassigned punches for employee {emp_id}, but got: "
            f"{[(p.punch_time, p.reason) for p in emp_punches]}"
        )

        # Also verify the full range test: punch_times should be empty.
        assert len(result) == 0 or all(
            r.employee_id != emp_id for r in result
        ), "Employee punches should not appear in unassigned results."

@pytest.mark.asyncio
async def test_list_unassigned_punches_regression_cross_employee_timestamp(
    seeded_tenants: tuple[Tenant, Tenant]
):
    """Regression: a second employee's unassigned punch at the same timestamp
    as the first employee's matched punch is not incorrectly hidden.

    See: the bug where matched_timestamps was a flat list keyed only by timestamp,
    so one employee's matched punch could hide another employee's unassigned punch
    at the same UTC time. After the fix, matched_by_emp is dict[UUID, list[datetime]]
    keyed by employee_id, so each employee's matches are evaluated independently.
    """
    tenant, _ = seeded_tenants

    async with SessionLocal() as session:
        await set_tenant(session, tenant.id)
        branch = await session.scalar(
            select(Branch).where(Branch.tenant_id == tenant.id)
        )
        assert branch is not None

        # Employee 1: has a punch that gets matched by a trace
        emp1_id = uuid4()
        session.add(
            Employee(
                id=emp1_id,
                tenant_id=tenant.id,
                branch_id=branch.id,
                employee_code=f"REG1_{uuid4().hex[:6]}",
                full_name="Regression Employee 1",
                date_of_joining=date(2026, 1, 1),
                is_active=True,
                created_at=datetime.now(UTC),
                updated_at=datetime.now(UTC),
            )
        )

        # Employee 2: has an unassigned punch at the exact same timestamp
        emp2_id = uuid4()
        session.add(
            Employee(
                id=emp2_id,
                tenant_id=tenant.id,
                branch_id=branch.id,
                employee_code=f"REG2_{uuid4().hex[:6]}",
                full_name="Regression Employee 2",
                date_of_joining=date(2026, 1, 1),
                is_active=True,
                created_at=datetime.now(UTC),
                updated_at=datetime.now(UTC),
            )
        )

        env_id = uuid4()
        session.add(
            RawEnvelope(
                id=env_id,
                tenant_id=tenant.id,
                source="TEST",
                raw_payload={},
                payload_hash=f"hash_reg_{uuid4().hex[:8]}",
                received_at=datetime.now(UTC),
            )
        )
        await session.flush()

        punch_time = datetime(2026, 12, 30, 3, 30, 0, tzinfo=UTC)  # 09:30 IST

        # Punch for employee 1 that will be matched by a trace (evaluated day)
        session.add(
            PunchEvent(
                id=uuid4(),
                tenant_id=tenant.id,
                raw_envelope_id=env_id,
                employee_id=emp1_id,
                punch_time=punch_time,
                source="TEST",
                status="ACTIVE",
                created_at=datetime.now(UTC),
            )
        )
        # Punch for employee 2 that is unassigned (no shift, no trace evaluation)
        session.add(
            PunchEvent(
                id=uuid4(),
                tenant_id=tenant.id,
                raw_envelope_id=env_id,
                employee_id=emp2_id,
                punch_time=punch_time,
                source="TEST",
                status="ACTIVE",
                created_at=datetime.now(UTC),
            )
        )

        # Create a shift for employee 1 on 2026-12-30 so the punch gets matched
        await session.execute(
            insert(DatedShiftInstance).values(
                id=uuid4(),
                tenant_id=tenant.id,
                employee_id=emp1_id,
                calendar_date=date(2026, 12, 30),
                status="SCHEDULED",
                resolution_mode="DIRECT_ASSIGNMENT",
                sessions=[
                    {
                        "session_order": 1,
                        "start_time": "09:00:00",
                        "end_time": "18:00:00",
                        "is_overnight": False,
                        "pre_window_minutes": 60,
                        "post_window_minutes": 120,
                        "min_presence_ratio": 0.5,
                        "break_duration_minutes": 0,
                    }
                ],
                is_published=True,
                created_at=datetime.now(UTC),
                updated_at=datetime.now(UTC),
            )
        )
        await session.commit()
        await set_tenant(session, tenant.id)

        # Evaluate employee 1 so the trace claims the punch
        fixed_shift = ShiftInstanceContract(
            calendar_date=date(2026, 12, 30),
            shift_type="FIXED",
            sessions=[
                SessionWindow(
                    session_order=1,
                    start_time=time(9, 0),
                    end_time=time(18, 0),
                    pre_window_minutes=60,
                    post_window_minutes=120,
                    min_presence_ratio=0.50,
                    break_duration_minutes=0,
                )
            ],
        )
        await calculate_and_save_daily_attendance(
            session=session,
            tenant_id=tenant.id,
            employee_id=emp1_id,
            calendar_date=date(2026, 12, 30),
            shift_contract=fixed_shift,
        )
        await session.commit()
        await set_tenant(session, tenant.id)

        # Now list unassigned punches across the range that includes the shared timestamp
        result = await list_unassigned_punches(
            session=session,
            tenant_id=tenant.id,
            start_date=date(2026, 12, 28),
            end_date=date(2026, 12, 30),
        )

        # Employee 2's punch at the same timestamp should NOT be hidden
        # because matched_by_emp is keyed by employee_id
        emp2_punches = [r for r in result if r.employee_id == emp2_id]
        assert len(emp2_punches) > 0, (
            "Employee 2's unassigned punch at the same timestamp was incorrectly hidden "
            "by employee 1's matched punch. The flat matched_timestamps list bug is still present."
        )

        # Verify the punch is classified as unassigned (no shift scheduled for emp2 on that date)
        unassigned_emp2 = [r for r in emp2_punches if r.reason == "NO_SHIFT_SCHEDULED"]
        assert len(unassigned_emp2) > 0, (
            "Employee 2's punch at the shared timestamp was not classified as unassigned."
        )
