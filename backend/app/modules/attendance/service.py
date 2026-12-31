from datetime import UTC, date, datetime, time, timedelta
from decimal import Decimal
from typing import Any, TypedDict
from uuid import UUID, uuid4
from zoneinfo import ZoneInfo

from sqlalchemy import String, and_, case, cast, func, or_, select
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.errors import ProblemError
from app.models.attendance import AttendanceDailyRecord, AttendanceExplanationTrace
from app.models.branch import Branch
from app.models.department import Department
from app.models.designation import Designation
from app.models.employee import Employee
from app.models.leave import Holiday
from app.models.punch import PunchEvent
from app.models.roster import DatedShiftInstance
from app.modules.attendance.calendar_pay import apply_unpaid_calendar
from app.modules.attendance.engine.contracts import SessionWindow, ShiftInstanceContract
from app.modules.attendance.engine.pairing import (
    _combine_date_time_utc,
    pair_punches_for_shift,
    post_duty_rest_dates,
    punch_claimed_by_shift,
)
from app.modules.attendance.engine.rollup import DailyRollupDecision
from app.modules.attendance.engine.rollup import evaluate_daily_rollup
from app.modules.attendance.engine.trace import build_explanation_trace
from app.modules.attendance.repository import (
    find_attendance_record,
    list_shift_instances_for_records,
    list_traces_by_record_ids,
    lock_employee_attendance_day,
    save_attendance_record,
    save_explanation_trace,
)
from app.modules.attendance.schemas import (
    AttendanceSessionRead,
    DailyAttendanceRead,
    DailyRollupCountsRead,
    EmployeeSummaryItemRead,
    PaginatedAnomaliesRead,
    PaginatedDailyAttendanceRead,
    PaginatedEmployeeSummaryRead,
    PaginatedUnassignedPunchesRead,
    UnassignedPunchRead,
)
from app.modules.attendance.session_cleanup import discard_objects_added_since, tracked_object_ids
from app.modules.punches.repository import list_punches_for_employee


IST = ZoneInfo("Asia/Kolkata")


class RecalculateRangeSummary(TypedDict):
    start_date: date
    end_date: date
    employees_processed: int
    days_recalculated: int
    failed: int
    skipped: int


async def _calendar_pay_flags(
    session: AsyncSession,
    tenant_id: UUID,
    employee_id: UUID,
    calendar_date: date,
    *,
    is_rest_day: bool,
) -> tuple[bool, bool | None]:
    """Return the weekly-off paid flag and the holiday paid flag.

    The holiday flag is None when the date is not a holiday. A department
    weekly-off paid flag overrides the branch. Missing configuration stays paid.
    """
    from sqlalchemy import select

    from app.models.leave import Holiday
    from app.modules.branches.repository import get_branch_by_id
    from app.modules.departments.repository import get_department_by_id
    from app.modules.employees.repository import get_employee_by_id

    weekly_off_paid = True
    employee = await get_employee_by_id(session, tenant_id, employee_id)
    if employee is None:
        return weekly_off_paid, None
    if is_rest_day:
        if employee.branch_id is not None:
            branch = await get_branch_by_id(session, tenant_id, employee.branch_id)
            if branch is not None:
                weekly_off_paid = bool(branch.weekly_off_paid)
        if employee.department_id is not None:
            department = await get_department_by_id(session, tenant_id, employee.department_id)
            if department is not None and department.weekly_off_paid is not None:
                weekly_off_paid = bool(department.weekly_off_paid)
    holiday_is_paid: bool | None = None
    if employee.branch_id is not None:
        holiday = await session.scalar(
            select(Holiday).where(
                Holiday.tenant_id == tenant_id,
                Holiday.branch_id == employee.branch_id,
                Holiday.calendar_date == calendar_date,
                Holiday.deleted_at.is_(None),
            )
        )
        if holiday is not None:
            holiday_is_paid = bool(holiday.is_paid)
    return weekly_off_paid, holiday_is_paid


def punch_search_window(calendar_date: date, extra_hours: int = 0) -> tuple[datetime, datetime]:
    """UTC window the daily rollup searches: 6 hours before the date through 14 hours after it.

    Continuous tours add their duty length so a 36h or 48h out punch is still visible.
    """
    start = datetime.combine(calendar_date, time(0, 0), tzinfo=UTC) - timedelta(hours=6)
    end = datetime.combine(calendar_date, time(23, 59, 59), tzinfo=UTC) + timedelta(hours=14 + extra_hours)
    return start, end


def _policy_decides_day(policy: object | None) -> bool:
    if policy is None or getattr(policy, "deleted_at", None) is not None:
        return False
    return bool(getattr(policy, "is_active", True))


async def calculate_and_save_daily_attendance(
    session: AsyncSession,
    tenant_id: UUID,
    employee_id: UUID,
    calendar_date: date,
    shift_contract: ShiftInstanceContract | None = None,
    theta_present: float = 1.0,
    theta_half_day: float = 0.50,
    apply_sandwich: bool = True,
) -> tuple[AttendanceDailyRecord, AttendanceExplanationTrace]:
    # Resolve shift contract from dated_shift_instances; fail with 422 if unscheduled
    if shift_contract is None:
        from app.modules.roster.repository import (
            get_dated_shift_instance_by_employee_and_date,
        )

        instance = await get_dated_shift_instance_by_employee_and_date(
            session, tenant_id, employee_id, calendar_date, published_only=True
        )
        if instance is not None:
            if instance.status == "CANCELLED_PAID":
                shift_contract = ShiftInstanceContract(
                    calendar_date=calendar_date,
                    shift_template_id=instance.shift_template_id,
                    dated_shift_instance_id=instance.id,
                    is_cancelled_paid=True,
                    sessions=[],
                )
            elif instance.is_rest_day or instance.status == "REST_DAY":
                shift_contract = ShiftInstanceContract(
                    calendar_date=calendar_date,
                    shift_template_id=instance.shift_template_id,
                    dated_shift_instance_id=instance.id,
                    is_rest_day=True,
                    sessions=[],
                )
            else:
                session_windows = []
                for s in instance.sessions:
                    st_val = s["start_time"]
                    et_val = s["end_time"]
                    st = time.fromisoformat(st_val) if isinstance(st_val, str) else st_val
                    et = time.fromisoformat(et_val) if isinstance(et_val, str) else et_val
                    session_windows.append(
                        SessionWindow(
                            session_order=s.get("session_order", 1),
                            start_time=st,
                            end_time=et,
                            pre_window_minutes=s.get("pre_window_minutes", 60),
                            post_window_minutes=s.get("post_window_minutes", 120),
                            min_presence_ratio=float(s.get("min_presence_ratio", 0.50)),
                            break_duration_minutes=s.get("break_duration_minutes", 0),
                            is_overnight=s.get("is_overnight", False),
                            name=s.get("name", "Session"),
                        )
                    )
                shift_contract = ShiftInstanceContract(
                    calendar_date=calendar_date,
                    shift_type="SPLIT" if len(session_windows) > 1 else ("OVERNIGHT" if any(w.is_overnight for w in session_windows) else "FIXED"),
                    shift_template_id=instance.shift_template_id,
                    dated_shift_instance_id=instance.id,
                    sessions=session_windows,
                )
        else:
            raise ProblemError(
                status=422,
                title="Unscheduled shift evaluation",
                detail=f"No scheduled shift found for employee {employee_id} on {calendar_date}. Roster materialization must be run before attendance evaluation.",
            )

    # 0. Resolve the linked shift template: template owns the half-day minutes and in/out grace thresholds.
    # The base policy now comes from the employee's policy_id (active policy).
    policy = getattr(shift_contract, "policy", None)
    if shift_contract.shift_template_id is not None:
        from app.modules.shifts.repository import get_shift_template_by_id
        tpl = await get_shift_template_by_id(session, tenant_id, shift_contract.shift_template_id)
        if tpl is not None:
            shift_contract.shift_type = tpl.shift_type
            shift_contract.continuous_duty_hours = tpl.continuous_duty_hours
            shift_contract.half_day_minutes = tpl.half_day_minutes

    # 0.05 Resolve base policy from effective-dated assignment + version for calendar_date.
    # A deleted or inactive policy stays linked for the audit trace and does not decide the day.
    linked_policy = policy
    if policy is None:
        from app.modules.employees.repository import get_employee_by_id
        from app.modules.policies.repository import (
            get_policy,
            get_policy_assignment_for_date,
        )
        from app.modules.policies.service import resolve_policy_snapshot_for_date

        assignment = await get_policy_assignment_for_date(session, tenant_id, employee_id, calendar_date)
        target_policy_id = assignment.policy_id if assignment is not None else None
        if target_policy_id is None:
            employee = await get_employee_by_id(session, tenant_id, employee_id)
            if employee is not None:
                target_policy_id = employee.policy_id
        if target_policy_id is not None:
            raw_policy = await get_policy(session, tenant_id, target_policy_id)
            if raw_policy is not None:
                linked_policy = await resolve_policy_snapshot_for_date(
                    session, tenant_id, raw_policy, calendar_date
                )
            policy = linked_policy if _policy_decides_day(linked_policy) else None
            shift_contract.policy = policy
    elif not _policy_decides_day(policy):
        linked_policy = policy
        policy = None
        shift_contract.policy = None

    # 0.05 Resolve Cascading Effective Policy (M12)
    from app.modules.policies.resolver import resolve_effective_policy
    effective_policy = await resolve_effective_policy(session, tenant_id, employee_id, base_policy=policy)

    # 0.1 Check approved work mode (WFH / ON_DUTY)
    from app.modules.work_modes.repository import list_approved_work_modes
    from app.modules.work_modes.service import work_mode_coverage

    approved_modes = await list_approved_work_modes(session, tenant_id, employee_id, calendar_date)
    work_mode_code, session_target = work_mode_coverage(approved_modes)

    from app.modules.leave.ledger import leave_session_target
    from app.modules.leave.repository import approved_leave_marks

    leave_marks = await approved_leave_marks(session, tenant_id, calendar_date, calendar_date)
    leave_portion = next(
        (request.portion for request, _leave_type in leave_marks if request.employee_id == employee_id),
        None,
    )
    previous_target = session_target
    session_target = leave_session_target(leave_portion, session_target)
    leave_waived = session_target != previous_target and session_target in {"FIRST_HALF", "SECOND_HALF", "BOTH"}

    cover = await _post_duty_cover(session, tenant_id, employee_id, calendar_date)

    # Resolve the next shift's first session window_start so an overtime ingestion
    # window never reaches into the next shift's pre-window.
    #   - claim window (earlier shifts claiming this day's punches): this day's own
    #     first session window_start.
    #   - pairing window (this day's last session OT extension): the next day's first
    #     session window_start.
    claim_next_shift_window_start = None
    pairing_next_shift_window_start = None
    if (
        not shift_contract.is_rest_day
        and not shift_contract.is_cancelled_paid
        and shift_contract.sessions
    ):
        first_session = min(shift_contract.sessions, key=lambda s: s.session_order)
        claim_next_shift_window_start = _combine_date_time_utc(
            shift_contract.calendar_date, first_session.start_time
        ) - timedelta(minutes=first_session.pre_window_minutes)
    if cover is None:
        pairing_next_shift_window_start = await _next_shift_window_start(
            session, tenant_id, employee_id, calendar_date + timedelta(days=1)
        )

    # 1. Fetch punches for the calendar date, overnight margin, and any continuous tour
    extra_hours = 0 if cover is not None else (shift_contract.continuous_duty_hours or 0)
    start_search, end_search = punch_search_window(calendar_date, extra_hours)

    punches = list(
        await list_punches_for_employee(
            session=session,
            tenant_id=tenant_id,
            employee_id=employee_id,
            start_time=start_search,
            end_time=end_search,
        )
    )
    punches = await _drop_punches_claimed_by_earlier_shift(
        session, tenant_id, employee_id, calendar_date, punches,
        next_shift_window_start=claim_next_shift_window_start,
    )

    # 2. Pair punches chronologically (BR-ATT-01, N65)
    pairing = pair_punches_for_shift(
        shift_contract,
        [] if cover is not None else punches,
        policy=effective_policy,
        next_shift_window_start=pairing_next_shift_window_start,
    )

    # 3. Rollup decisions (N66a, N66b, Q4, BR-ATT-17, BR-OTC-01)
    if cover is not None:
        commenced, duty_hours = cover
        decision = DailyRollupDecision(
            status="POST_DUTY_REST",
            worked_ratio=1.0,
            worked_minutes=0,
            scheduled_minutes=0,
            late_minutes=0,
            early_exit_minutes=0,
            overtime_minutes=0,
            is_single_punch=False,
            anomaly_code=None,
            explanation=(
                f"Post-duty rest after the {duty_hours}h continuous tour that started {commenced.isoformat()}. "
                "Full attendance credit without punches (BR-ATT-15)."
            ),
        )
    else:
        decision = evaluate_daily_rollup(
            pairing,
            theta_present,
            theta_half_day,
            policy=effective_policy,
            work_mode=work_mode_code,
            session_target=session_target,
        )
        if leave_waived:
            decision.explanation += " Approved leave waives the targeted session (N66c)."

    # 3.1 Monthly Late Count & Penalty Action (BR-ATT-18 / Issue #39)
    late_penalty_info = None
    full_day_on_duty = work_mode_code == "ON_DUTY" and session_target in {None, "FULL", "BOTH"}
    if decision.late_minutes > 0 and not full_day_on_duty and policy is not None:
        from app.modules.attendance.repository import count_prior_late_days_in_month

        prior_late_count = await count_prior_late_days_in_month(
            session, tenant_id, employee_id, calendar_date
        )
        max_free = effective_policy.max_free_lates_per_month
        penalty_action = effective_policy.late_penalty_action

        exceeded = prior_late_count >= max_free
        late_penalty_info = {
            "prior_late_count": prior_late_count,
            "max_free_lates_per_month": max_free,
            "exceeded": exceeded,
            "penalty_action": penalty_action if exceeded else None,
        }
        if exceeded:
            if decision.anomaly_code is None:
                decision.anomaly_code = f"LATE_PENALTY_{penalty_action}"
            from app.modules.leave.service import post_late_penalty

            ledger_result = await post_late_penalty(
                session,
                tenant_id,
                employee_id,
                effective_policy.late_penalty_leave_type_id,
                calendar_date,
                penalty_action,
            )
            late_penalty_info["ledger_result"] = ledger_result
            decision.explanation += (
                f" Late arrival exceeded monthly allowance ({prior_late_count}/{max_free}). Action: {penalty_action}."
            )

    # 3.2 WFH extra minutes stay off the daily payable field until a supervisor acts (N20).
    # The ledger uses the minutes before the daily cap. The attendance row keeps
    # the capped overtime_minutes, and auto-approval can refuse the larger figure.
    candidate_ot_mins = decision.raw_overtime_minutes or decision.overtime_minutes or 0
    wfh_needs_supervisor = work_mode_code == "WFH" and getattr(
        effective_policy, "wfh_ot_requires_approval", True
    ) is not False
    if (
        shift_contract.shift_type == "CONTINUOUS"
        and (shift_contract.continuous_duty_hours or 0) > 16
        and cover is None
    ):
        decision.explanation += (
            " The whole tour stays on this start date and is eligible for long-duty allowance review."
            " No allowance amount is calculated here."
        )

    if wfh_needs_supervisor and candidate_ot_mins > 0:
        decision.overtime_minutes = 0
        if "supervisor authorizes overtime" not in decision.explanation:
            decision.explanation += (
                " Extra minutes stay unpayable until a supervisor authorizes overtime (N20)."
            )

    weekly_off_paid, holiday_is_paid = await _calendar_pay_flags(
        session,
        tenant_id,
        employee_id,
        calendar_date,
        is_rest_day=shift_contract.is_rest_day,
    )
    unpaid_status, unpaid_explanation = apply_unpaid_calendar(
        decision.status,
        decision.worked_minutes,
        is_rest_day=shift_contract.is_rest_day,
        weekly_off_paid=weekly_off_paid,
        holiday_is_paid=holiday_is_paid,
    )
    if unpaid_explanation is not None:
        decision.status = unpaid_status
        decision.explanation = unpaid_explanation
    elif holiday_is_paid is False:
        decision.explanation += " This date is an unpaid holiday."

    # 4. Build explanation trace (Invariant 4, ATT-09)
    trace_payload = build_explanation_trace(
        pairing,
        decision,
        theta_present,
        theta_half_day,
        policy=effective_policy,
        linked_policy=linked_policy,
        work_mode=work_mode_code,
        session_target=session_target,
        late_penalty=late_penalty_info,
        holiday_is_paid=holiday_is_paid,
        weekly_off_paid=weekly_off_paid if shift_contract.is_rest_day else None,
    )

    # 5. Persist AttendanceDailyRecord
    await lock_employee_attendance_day(session, tenant_id, employee_id, calendar_date)
    existing = await find_attendance_record(
        session, tenant_id, employee_id, calendar_date, for_update=True
    )
    previous_status = existing.status if existing is not None else None
    now = datetime.now(UTC)

    worked_ratio_decimal = Decimal(str(decision.worked_ratio))

    if existing is not None:
        existing.status = decision.status
        existing.worked_duration_minutes = decision.worked_minutes
        existing.scheduled_duration_minutes = decision.scheduled_minutes
        existing.worked_ratio = worked_ratio_decimal
        existing.late_minutes = decision.late_minutes
        existing.early_departure_minutes = decision.early_exit_minutes
        existing.overtime_minutes = decision.overtime_minutes
        existing.is_single_punch = decision.is_single_punch
        existing.anomaly_code = decision.anomaly_code
        existing.updated_at = now
        record = existing
    else:
        record = AttendanceDailyRecord(
            id=uuid4(),
            tenant_id=tenant_id,
            employee_id=employee_id,
            calendar_date=calendar_date,
            dated_shift_instance_id=shift_contract.dated_shift_instance_id,
            status=decision.status,
            worked_duration_minutes=decision.worked_minutes,
            scheduled_duration_minutes=decision.scheduled_minutes,
            worked_ratio=worked_ratio_decimal,
            late_minutes=decision.late_minutes,
            early_departure_minutes=decision.early_exit_minutes,
            overtime_minutes=decision.overtime_minutes,
            is_single_punch=decision.is_single_punch,
            anomaly_code=decision.anomaly_code,
            created_at=now,
            updated_at=now,
        )
        await save_attendance_record(session, record)

    # 6. Persist AttendanceExplanationTrace (Append-Only)
    trace = AttendanceExplanationTrace(
        id=uuid4(),
        tenant_id=tenant_id,
        attendance_record_id=record.id,
        employee_id=employee_id,
        calendar_date=calendar_date,
        trace_payload=trace_payload,
        evaluated_at=now,
    )
    await save_explanation_trace(session, trace)

    # 7. Overtime Record Upsert & Auto-Approval (M12)
    from app.models.overtime import OvertimeRecord
    from app.modules.overtime.repository import get_overtime_record_by_attendance_id

    existing_ot = await get_overtime_record_by_attendance_id(session, tenant_id, record.id)
    raw_ot_mins = candidate_ot_mins

    if raw_ot_mins > 0:
        from app.modules.policies.extra_hours_pay import decide_overtime_status, resolve_extra_hours_pay

        pay = resolve_extra_hours_pay(effective_policy)
        ot_status, approved_mins = decide_overtime_status(
            auto_enabled=getattr(effective_policy, "overtime_auto_approval_enabled", False) is True,
            mode=getattr(effective_policy, "ot_approval_mode", None),
            raw_minutes=raw_ot_mins,
            threshold_minutes=getattr(effective_policy, "ot_auto_approve_threshold_minutes", None),
            work_mode=work_mode_code,
            wfh_requires_approval=wfh_needs_supervisor,
            has_pay_rate=pay.basis != "NONE",
        )

        if ot_status == "APPROVED_FOR_PAY":
            # Auto-approval must respect the daily and quarterly caps, exactly like
            # manual approval. If a cap would be breached, leave the record UNREVIEWED
            # for a supervisor to decide instead of silently over-approving.
            from app.modules.overtime.service import validate_ot_caps

            try:
                await validate_ot_caps(
                    session,
                    tenant_id,
                    employee_id,
                    calendar_date,
                    approved_mins,
                    exclude_record_id=existing_ot.id if existing_ot is not None else None,
                )
            except ProblemError:
                ot_status = "UNREVIEWED"
                approved_mins = 0

        if pay.basis == "NONE":
            if existing_ot is not None and existing_ot.status == "UNREVIEWED":
                existing_ot.raw_overtime_minutes = raw_ot_mins
                existing_ot.approved_overtime_minutes = 0
                existing_ot.rate_multiplier = None
                existing_ot.extra_hours_amount = None
                existing_ot.extra_hours_amount_unit = None
                existing_ot.updated_at = now
        elif existing_ot is not None:
            if existing_ot.status == "UNREVIEWED":
                existing_ot.raw_overtime_minutes = raw_ot_mins
                existing_ot.approved_overtime_minutes = approved_mins
                existing_ot.rate_multiplier = pay.multiplier
                existing_ot.extra_hours_amount = pay.amount
                existing_ot.extra_hours_amount_unit = pay.unit
                existing_ot.status = ot_status
                existing_ot.updated_at = now
        else:
            ot_rec = OvertimeRecord(
                id=uuid4(),
                tenant_id=tenant_id,
                attendance_record_id=record.id,
                employee_id=employee_id,
                overtime_date=calendar_date,
                raw_overtime_minutes=raw_ot_mins,
                approved_overtime_minutes=approved_mins,
                rate_multiplier=pay.multiplier,
                extra_hours_amount=pay.amount,
                extra_hours_amount_unit=pay.unit,
                status=ot_status,
                comp_off_leave_transaction_id=None,
                supervisor_id=None,
                decision_reason="Auto-approved by policy rule" if ot_status == "APPROVED_FOR_PAY" else None,
                reviewed_at=now if ot_status == "APPROVED_FOR_PAY" else None,
                created_at=now,
                updated_at=now,
            )
            session.add(ot_rec)
            await session.flush()
    elif existing_ot is not None and existing_ot.status == "UNREVIEWED":
        existing_ot.raw_overtime_minutes = 0
        existing_ot.updated_at = now

    if cover is None:
        await _write_post_duty_rest_days(session, tenant_id, employee_id, calendar_date, shift_contract, now)

    if apply_sandwich and decision.status == "ABSENT":
        from app.modules.leave.service import post_sandwich_gap
        from app.modules.roster.repository import get_dated_shift_instance_by_employee_and_date

        extra_dates = await post_sandwich_gap(session, tenant_id, employee_id, calendar_date)
        for extra_date in extra_dates:
            instance = await get_dated_shift_instance_by_employee_and_date(
                session, tenant_id, employee_id, extra_date, published_only=True
            )
            if instance is None:
                continue
            await calculate_and_save_daily_attendance(
                session=session,
                tenant_id=tenant_id,
                employee_id=employee_id,
                calendar_date=extra_date,
                apply_sandwich=False,
            )

    if previous_status == "ABSENT" and decision.status != "ABSENT":
        from app.modules.leave.service import reverse_sandwich_gap

        await reverse_sandwich_gap(session, tenant_id, employee_id, calendar_date)

    return record, trace


async def _day_is_current(
    session: AsyncSession,
    tenant_id: UUID,
    employee_id: UUID,
    calendar_date: date,
) -> bool:
    """True when the stored day is already as new as its newest active punch."""
    from app.modules.attendance.cutoff import evaluation_is_current
    from app.modules.punches.repository import newest_active_punch_created_at

    existing = await find_attendance_record(session, tenant_id, employee_id, calendar_date)
    newest = await newest_active_punch_created_at(session, tenant_id, employee_id, calendar_date)
    updated_at = None if existing is None else existing.updated_at
    return evaluation_is_current(updated_at, newest)


async def recalculate_day_if_stale(
    session: AsyncSession,
    tenant_id: UUID,
    employee_id: UUID,
    calendar_date: date,
) -> bool:
    """Evaluate one day. Return False when a replay would only repeat the stored day."""
    if await _day_is_current(session, tenant_id, employee_id, calendar_date):
        return False
    await calculate_and_save_daily_attendance(
        session=session,
        tenant_id=tenant_id,
        employee_id=employee_id,
        calendar_date=calendar_date,
    )
    return True


async def recalculate_attendance_range(
    session: AsyncSession,
    tenant_id: UUID,
    start_date: date,
    end_date: date,
    employee_ids: list[UUID] | None = None,
    branch_ids: list[UUID] | None = None,
    department_ids: list[UUID] | None = None,
    designation_ids: list[UUID] | None = None,
    *,
    only_if_stale: bool = False,
) -> RecalculateRangeSummary:
    """Recalculate daily attendance for employees across an inclusive date range.

    Each (employee, date) evaluation runs inside ``async with session.begin_nested():``
    so an individual day's failure increments the failure counter without aborting
    the rest of the batch. When ``employee_ids`` is None every active employee of
    the tenant is recalculated, optionally filtered by branch/department/designation.
    """
    from app.modules.employees.repository import list_active_employee_ids

    if employee_ids is None:
        employee_ids = sorted(
            await list_active_employee_ids(
                session,
                tenant_id,
                branch_ids=branch_ids,
                department_ids=department_ids,
                designation_ids=designation_ids,
            )
        )
    else:
        valid_ids = await list_active_employee_ids(
            session,
            tenant_id,
            employee_ids=employee_ids,
            branch_ids=branch_ids,
            department_ids=department_ids,
            designation_ids=designation_ids,
        )
        employee_ids = [eid for eid in employee_ids if eid in valid_ids]

    employees_processed = 0
    days_recalculated = 0
    failed = 0
    skipped = 0

    for employee_id in employee_ids:
        employees_processed += 1
        current = start_date
        while current <= end_date:
            before = tracked_object_ids(session)
            try:
                if only_if_stale and await _day_is_current(session, tenant_id, employee_id, current):
                    skipped += 1
                    current += timedelta(days=1)
                    continue
                async with session.begin_nested():
                    await calculate_and_save_daily_attendance(
                        session=session,
                        tenant_id=tenant_id,
                        employee_id=employee_id,
                        calendar_date=current,
                    )
                days_recalculated += 1
            except ProblemError as exc:
                # The savepoint rolled back. Drop only objects created for this
                # day. Punches and earlier days stay on the outer session.
                discard_objects_added_since(session, before)
                if exc.status_code == 404 or exc.title == "Unscheduled shift evaluation":
                    skipped += 1
                else:
                    failed += 1
            except Exception:
                discard_objects_added_since(session, before)
                failed += 1
            current += timedelta(days=1)

    return RecalculateRangeSummary(
        start_date=start_date,
        end_date=end_date,
        employees_processed=employees_processed,
        days_recalculated=days_recalculated,
        failed=failed,
        skipped=skipped,
    )


def _contract_from_roster(instance: Any, template: Any) -> ShiftInstanceContract | None:
    if instance is None or template is None:
        return None
    windows: list[SessionWindow] = []
    for raw in instance.sessions or []:
        start_value = raw["start_time"]
        end_value = raw["end_time"]
        windows.append(
            SessionWindow(
                session_order=raw.get("session_order", 1),
                start_time=time.fromisoformat(start_value) if isinstance(start_value, str) else start_value,
                end_time=time.fromisoformat(end_value) if isinstance(end_value, str) else end_value,
                pre_window_minutes=raw.get("pre_window_minutes", 60),
                post_window_minutes=raw.get("post_window_minutes", 120),
                min_presence_ratio=float(raw.get("min_presence_ratio", 0.50)),
                break_duration_minutes=raw.get("break_duration_minutes", 0),
                is_overnight=raw.get("is_overnight", False),
                name=raw.get("name", "Session"),
            )
        )
    return ShiftInstanceContract(
        calendar_date=instance.calendar_date,
        shift_type=template.shift_type,
        continuous_duty_hours=template.continuous_duty_hours,
        is_rest_day=bool(instance.is_rest_day or instance.status == "REST_DAY"),
        is_cancelled_paid=instance.status == "CANCELLED_PAID",
        sessions=windows,
    )


async def _employee_active_policy(
    session: AsyncSession, tenant_id: UUID, employee_id: UUID, as_of_date: date | None = None
) -> object | None:
    """Resolve the employee's active policy for a specific date (effective-dated)."""
    from zoneinfo import ZoneInfo

    from app.modules.employees.repository import get_employee_by_id
    from app.modules.policies.repository import get_policy, get_policy_assignment_for_date
    from app.modules.policies.service import resolve_policy_snapshot_for_date

    target_date = as_of_date or datetime.now(ZoneInfo("Asia/Kolkata")).date()
    assignment = await get_policy_assignment_for_date(session, tenant_id, employee_id, target_date)
    target_policy_id = assignment.policy_id if assignment is not None else None
    if target_policy_id is None:
        employee = await get_employee_by_id(session, tenant_id, employee_id)
        if employee is not None:
            target_policy_id = employee.policy_id
    if target_policy_id is None:
        return None
    raw_policy = await get_policy(session, tenant_id, target_policy_id)
    if raw_policy is None:
        return None
    snapshot = await resolve_policy_snapshot_for_date(session, tenant_id, raw_policy, target_date)
    return snapshot if _policy_decides_day(snapshot) else None


async def _next_shift_window_start(
    session: AsyncSession, tenant_id: UUID, employee_id: UUID, target_date: date
) -> datetime | None:
    """First scheduled session's window_start on target_date, else None.

    Returns None when the date is unscheduled, a rest day, or cancelled/paid. This is
    used to clamp an earlier shift's overtime ingestion window so it never reaches
    into the next shift's own pre-window.
    """
    from app.modules.roster.repository import get_dated_shift_instance_by_employee_and_date

    instance = await get_dated_shift_instance_by_employee_and_date(
        session, tenant_id, employee_id, target_date, published_only=True
    )
    if instance is None:
        return None
    if instance.is_rest_day or instance.status == "REST_DAY" or instance.status == "CANCELLED_PAID":
        return None
    if not instance.sessions:
        return None
    first = min(instance.sessions, key=lambda item: item.get("session_order", 1))
    start_value = first.get("start_time")
    if not isinstance(start_value, str):
        return None
    start_time = time.fromisoformat(start_value)
    pre_value = first.get("pre_window_minutes", 60)
    pre_minutes = int(pre_value) if pre_value is not None else 60
    return _combine_date_time_utc(target_date, start_time) - timedelta(minutes=pre_minutes)


async def _earlier_contracts(
    session: AsyncSession, tenant_id: UUID, employee_id: UUID, calendar_date: date
) -> list[ShiftInstanceContract]:
    from app.modules.roster.repository import get_dated_shift_instance_by_employee_and_date
    from app.modules.shifts.repository import get_shift_template_by_id

    found: list[ShiftInstanceContract] = []
    policy = await _employee_active_policy(session, tenant_id, employee_id, calendar_date)
    for days_back in range(1, 4):
        instance = await get_dated_shift_instance_by_employee_and_date(
            session,
            tenant_id,
            employee_id,
            calendar_date - timedelta(days=days_back),
            published_only=True,
        )
        if instance is None or instance.shift_template_id is None:
            continue
        template = await get_shift_template_by_id(session, tenant_id, instance.shift_template_id)
        contract = _contract_from_roster(instance, template)
        if contract is not None and contract.sessions:
            contract.policy = policy
            found.append(contract)
    return found


async def _post_duty_cover(
    session: AsyncSession,
    tenant_id: UUID,
    employee_id: UUID,
    calendar_date: date,
) -> tuple[date, int] | None:
    for earlier in await _earlier_contracts(session, tenant_id, employee_id, calendar_date):
        hours = earlier.continuous_duty_hours
        if earlier.shift_type != "CONTINUOUS" or not hours or len(earlier.sessions) != 1:
            continue
        if calendar_date in post_duty_rest_dates(earlier.calendar_date, earlier.sessions[0].start_time, hours):
            return earlier.calendar_date, hours
    return None


async def _drop_punches_claimed_by_earlier_shift(
    session: AsyncSession,
    tenant_id: UUID,
    employee_id: UUID,
    calendar_date: date,
    punches: list[PunchEvent],
    next_shift_window_start: datetime | None = None,
) -> list[PunchEvent]:
    earlier = await _earlier_contracts(session, tenant_id, employee_id, calendar_date)
    if not earlier:
        return punches
    return [
        punch
        for punch in punches
        if not any(
            punch_claimed_by_shift(
                punch.punch_time,
                shift,
                policy=shift.policy,
                next_shift_window_start=next_shift_window_start,
            )
            for shift in earlier
        )
    ]


async def _write_post_duty_rest_days(
    session: AsyncSession,
    tenant_id: UUID,
    employee_id: UUID,
    calendar_date: date,
    shift_contract: ShiftInstanceContract,
    now: datetime,
) -> None:
    hours = shift_contract.continuous_duty_hours
    if shift_contract.shift_type != "CONTINUOUS" or not hours or len(shift_contract.sessions) != 1:
        return
    for rest_date in post_duty_rest_dates(calendar_date, shift_contract.sessions[0].start_time, hours):
        await lock_employee_attendance_day(session, tenant_id, employee_id, rest_date)
        existing = await find_attendance_record(
            session, tenant_id, employee_id, rest_date, for_update=True
        )
        if existing is not None and existing.status != "ABSENT":
            continue
        explanation = (
            f"Post-duty rest after the {hours}h continuous tour that started {calendar_date.isoformat()}. "
            "Full attendance credit without punches (BR-ATT-15)."
        )
        if existing is None:
            existing = AttendanceDailyRecord(
                id=uuid4(),
                tenant_id=tenant_id,
                employee_id=employee_id,
                calendar_date=rest_date,
                dated_shift_instance_id=None,
                status="POST_DUTY_REST",
                worked_duration_minutes=0,
                scheduled_duration_minutes=0,
                worked_ratio=Decimal("1.0000"),
                late_minutes=0,
                early_departure_minutes=0,
                overtime_minutes=0,
                is_single_punch=False,
                anomaly_code=None,
                created_at=now,
                updated_at=now,
            )
            await save_attendance_record(session, existing)
        else:
            existing.status = "POST_DUTY_REST"
            existing.worked_ratio = Decimal("1.0000")
            existing.overtime_minutes = 0
            existing.is_single_punch = False
            existing.anomaly_code = None
            existing.updated_at = now
        await save_explanation_trace(
            session,
            AttendanceExplanationTrace(
                id=uuid4(),
                tenant_id=tenant_id,
                attendance_record_id=existing.id,
                employee_id=employee_id,
                calendar_date=rest_date,
                trace_payload={"rule": "BR-ATT-15", "status": "POST_DUTY_REST", "explanation": explanation},
                evaluated_at=now,
            ),
        )


def _parse_utc_iso(iso_str: str) -> datetime:
    """Parse an ISO timestamp produced by the engine (UTC) into an aware UTC datetime."""
    dt = datetime.fromisoformat(iso_str)
    if dt.tzinfo is None:
        dt = dt.replace(tzinfo=UTC)
    return dt.astimezone(UTC)


def _collect_matched_from_sessions(
    sessions: list[dict[str, Any]] | None,
) -> tuple[list[datetime], list[tuple[datetime, datetime]]]:
    """Collect matched punch UTC timestamps and (in_dt, out_dt) spans from trace sessions."""
    matched: list[datetime] = []
    session_spans: list[tuple[datetime, datetime]] = []
    for session in sessions or []:
        for key in ("in_punch", "out_punch"):
            value = session.get(key)
            if value:
                matched.append(_parse_utc_iso(value))
        for pair in session.get("pairs", []) or []:
            for key in ("in_punch", "out_punch"):
                value = pair.get(key)
                if value:
                    matched.append(_parse_utc_iso(value))
        in_val = session.get("in_punch")
        out_val = session.get("out_punch")
        if in_val and out_val:
            session_spans.append((_parse_utc_iso(in_val), _parse_utc_iso(out_val)))
    return matched, session_spans


def _is_punch_matched(
    punch_time: datetime,
    matched_timestamps: list[datetime],
    session_spans: list[tuple[datetime, datetime]] | None = None,
) -> bool:
    """True when the punch (UTC) matches a traced punch within 1 second.

    Also treats a punch as matched if it falls within any of that employee's
    session [in_dt - 1s, out_dt + 1s] spans.
    """
    pt = punch_time.astimezone(UTC)
    # Match against traced timestamps within 1 second.
    if any(abs((pt - mt).total_seconds()) <= 1 for mt in matched_timestamps):
        return True
    # Match against session spans: punch within [in_dt - 1s, out_dt + 1s].
    if session_spans is not None:
        for in_dt, out_dt in session_spans:
            if in_dt - timedelta(seconds=1) <= pt <= out_dt + timedelta(seconds=1):
                return True
    return False


def _classify_unassigned_punch(
    instance: DatedShiftInstance | None,
    branch: Branch | None,
    holiday: Holiday | None,
    evaluated: bool,
) -> tuple[str, str]:
    """Classify an unmatched punch into a reason and human-readable detail."""
    if instance is None:
        return "NO_SHIFT_SCHEDULED", "No shift scheduled for this date"
    if not instance.is_published:
        return "UNPUBLISHED_ROSTER", "Roster shift is not published yet"
    if instance.is_rest_day or instance.status == "REST_DAY":
        return "REST_DAY", "Employee is on a scheduled rest day"
    if branch is not None and holiday is not None:
        return "HOLIDAY", "Branch holiday"
    if not evaluated:
        return "PENDING_EVALUATION", "Shift scheduled; attendance not yet evaluated"
    return (
        "OUTSIDE_SHIFT_WINDOW",
        "Punch fell outside the shift ingestion/OT window or inside a mid-shift gap",
    )


async def list_unassigned_punches(
    session: AsyncSession,
    tenant_id: UUID,
    start_date: date,
    end_date: date,
) -> list[UnassignedPunchRead]:
    """Return active punches in [start_date, end_date] (IST) that no attendance
    evaluation has claimed, classified by why they remain unassigned.

    The punch window is [start_date 00:00 IST, end_date 23:59:59 IST] converted to
    UTC. Traces are loaded for [start_date - 1 day, end_date + 1 day] so overnight
    shifts whose punches land on a neighbouring calendar date are still considered.
    """
    # Punch load window: [start_date 00:00 IST, end_date 23:59:59 IST] -> UTC.
    punch_start_utc = datetime.combine(start_date, time(0, 0), tzinfo=IST).astimezone(UTC)
    punch_end_utc = datetime.combine(end_date, time(23, 59, 59, 999999), tzinfo=IST).astimezone(UTC)

    # 1. Active punches in the IST date window (newest first).
    punch_rows = (
        await session.execute(
            select(PunchEvent)
            .where(
                PunchEvent.tenant_id == tenant_id,
                PunchEvent.status == "ACTIVE",
                PunchEvent.punch_time >= punch_start_utc,
                PunchEvent.punch_time <= punch_end_utc,
            )
            .order_by(PunchEvent.punch_time.desc())
        )
    ).scalars().all()

    # Trace / instance lookup range: [start_date - 1, end_date + 1].
    trace_start = start_date - timedelta(days=1)
    trace_end = end_date + timedelta(days=1)

    # 2. Project only employee_id, calendar_date, and trace_payload['sessions']
    #    instead of loading full JSONB policy/explanation blobs.
    trace_rows = (
        await session.execute(
            select(
                AttendanceExplanationTrace.employee_id,
                AttendanceExplanationTrace.calendar_date,
                AttendanceExplanationTrace.trace_payload["sessions"].label("sessions"),
            )
            .join(
                AttendanceDailyRecord,
                and_(
                    AttendanceDailyRecord.tenant_id == AttendanceExplanationTrace.tenant_id,
                    AttendanceDailyRecord.id == AttendanceExplanationTrace.attendance_record_id,
                ),
            )
            .where(
                AttendanceExplanationTrace.tenant_id == tenant_id,
                AttendanceDailyRecord.calendar_date >= trace_start,
                AttendanceDailyRecord.calendar_date <= trace_end,
            )
        )
    ).all()

    matched_by_emp: dict[UUID, list[datetime]] = {}
    session_spans_by_emp: dict[UUID, list[tuple[datetime, datetime]]] = {}
    evaluated_dates: set[tuple[UUID, date]] = set()
    for emp_id, cal_date, sessions in trace_rows:
        evaluated_dates.add((emp_id, cal_date))
        timestamps, session_spans = _collect_matched_from_sessions(sessions)
        for mt in timestamps:
            matched_by_emp.setdefault(emp_id, []).append(mt)
        for sp in session_spans:
            session_spans_by_emp.setdefault(emp_id, []).append(sp)

    # 3. Dated shift instances for the extended range (unique per employee-date).
    instance_rows = (
        await session.execute(
            select(DatedShiftInstance).where(
                DatedShiftInstance.tenant_id == tenant_id,
                DatedShiftInstance.calendar_date >= trace_start,
                DatedShiftInstance.calendar_date <= trace_end,
            )
        )
    ).scalars().all()
    instances_by_emp_date: dict[tuple[UUID, date], DatedShiftInstance] = {}
    for inst in instance_rows:
        instances_by_emp_date[(inst.employee_id, inst.calendar_date)] = inst

    # 4. Branch holidays for the requested range.
    holiday_rows = (
        await session.execute(
            select(Holiday).where(
                Holiday.tenant_id == tenant_id,
                Holiday.calendar_date >= start_date,
                Holiday.calendar_date <= end_date,
                Holiday.deleted_at.is_(None),
            )
        )
    ).scalars().all()
    holidays_by_branch_date: dict[tuple[UUID, date], Holiday] = {}
    for h in holiday_rows:
        holidays_by_branch_date[(h.branch_id, h.calendar_date)] = h

    # 5. Active employees, branches, departments.
    employee_map: dict[UUID, Employee] = {}
    for e in (
        await session.execute(
            select(Employee).where(
                Employee.tenant_id == tenant_id,
                Employee.is_active.is_(True),
            )
        )
    ).scalars().all():
        employee_map[e.id] = e

    branch_map: dict[UUID, Branch] = {}
    for b in (
        await session.execute(select(Branch).where(Branch.tenant_id == tenant_id))
    ).scalars().all():
        branch_map[b.id] = b

    department_map: dict[UUID, Department] = {}
    for d in (
        await session.execute(select(Department).where(Department.tenant_id == tenant_id))
    ).scalars().all():
        department_map[d.id] = d

    results: list[UnassignedPunchRead] = []
    for punch in punch_rows:
        if _is_punch_matched(
            punch.punch_time,
            matched_by_emp.get(punch.employee_id, []),
            session_spans_by_emp.get(punch.employee_id, None),
        ):
            continue
        emp = employee_map.get(punch.employee_id)
        if emp is None:
            continue
        calendar_date = punch.punch_time.astimezone(IST).date()
        instance = instances_by_emp_date.get((emp.id, calendar_date))
        branch = branch_map.get(emp.branch_id)
        department = department_map.get(emp.department_id) if emp.department_id else None
        holiday = holidays_by_branch_date.get((branch.id, calendar_date)) if branch else None
        is_evaluated = (emp.id, calendar_date) in evaluated_dates
        reason, reason_detail = _classify_unassigned_punch(instance, branch, holiday, is_evaluated)
        results.append(
            UnassignedPunchRead(
                punch_id=punch.id,
                employee_id=emp.id,
                employee_code=emp.employee_code,
                full_name=emp.full_name,
                branch_name=branch.name if branch else "",
                department_name=department.name if department else "",
                calendar_date=calendar_date,
                punch_time=punch.punch_time.astimezone(UTC),
                source=punch.source,
                punch_direction=punch.punch_direction,
                reason=reason,
                reason_detail=reason_detail,
            )
        )

    results.sort(key=lambda r: r.punch_time, reverse=True)
    return results


async def list_anomalies_paged(
    session: AsyncSession,
    tenant_id: UUID,
    *,
    start_date: date | None = None,
    end_date: date | None = None,
    search: str | None = None,
    branch_name: str | None = None,
    department_name: str | None = None,
    category: str = "ALL",
    page: int = 1,
    page_size: int = 25,
) -> PaginatedAnomaliesRead:
    """Server-side paginated query for daily attendance anomalies."""
    base_conditions = [
        AttendanceDailyRecord.tenant_id == tenant_id,
        or_(
            AttendanceDailyRecord.status == "NEEDS_REVIEW",
            AttendanceDailyRecord.is_single_punch.is_(True),
            and_(
                AttendanceDailyRecord.anomaly_code.is_not(None),
                AttendanceDailyRecord.anomaly_code != "",
            ),
        ),
    ]
    if start_date is not None:
        base_conditions.append(AttendanceDailyRecord.calendar_date >= start_date)
    if end_date is not None:
        base_conditions.append(AttendanceDailyRecord.calendar_date <= end_date)

    # Optional org filter via Employee -> Branch / Department (always enforced)
    if branch_name or department_name:
        org_stmt = select(Employee.id).where(Employee.tenant_id == tenant_id)
        if branch_name:
            org_stmt = org_stmt.join(
                Branch,
                and_(Branch.tenant_id == Employee.tenant_id, Branch.id == Employee.branch_id),
            ).where(Branch.name == branch_name)
        if department_name:
            org_stmt = org_stmt.join(
                Department,
                and_(Department.tenant_id == Employee.tenant_id, Department.id == Employee.department_id),
            ).where(Department.name == department_name)
        org_emp_ids = list((await session.execute(org_stmt)).scalars().all())
        if not org_emp_ids:
            return PaginatedAnomaliesRead(
                items=[],
                total=0,
                all_count=0,
                needs_review_count=0,
                single_punch_count=0,
                late_penalty_count=0,
                page=page,
                page_size=page_size,
            )
        base_conditions.append(AttendanceDailyRecord.employee_id.in_(org_emp_ids))

    # Optional text search across employee name/code, anomaly_code, or calendar_date
    if search and search.strip():
        q = f"%{search.strip()}%"
        search_emp_ids = list(
            (
                await session.execute(
                    select(Employee.id).where(
                        Employee.tenant_id == tenant_id,
                        or_(
                            Employee.full_name.ilike(q),
                            Employee.employee_code.ilike(q),
                        ),
                    )
                )
            )
            .scalars()
            .all()
        )
        search_clauses: list[Any] = [
            AttendanceDailyRecord.anomaly_code.ilike(q),
            cast(AttendanceDailyRecord.calendar_date, String).ilike(q),
        ]
        if search_emp_ids:
            search_clauses.append(AttendanceDailyRecord.employee_id.in_(search_emp_ids))
        base_conditions.append(or_(*search_clauses))

    is_needs_review = AttendanceDailyRecord.status == "NEEDS_REVIEW"
    is_single = or_(
        AttendanceDailyRecord.is_single_punch.is_(True),
        AttendanceDailyRecord.anomaly_code == "SINGLE_PUNCH",
    )
    is_late_penalty = AttendanceDailyRecord.anomaly_code.like("LATE_PENALTY%")

    counts_row = (
        await session.execute(
            select(
                func.count().label("all_count"),
                func.coalesce(func.sum(case((is_needs_review, 1), else_=0)), 0).label("needs_review_count"),
                func.coalesce(func.sum(case((is_single, 1), else_=0)), 0).label("single_punch_count"),
                func.coalesce(func.sum(case((is_late_penalty, 1), else_=0)), 0).label("late_penalty_count"),
            ).where(*base_conditions)
        )
    ).one()

    all_count = int(counts_row.all_count or 0)
    needs_review_count = int(counts_row.needs_review_count or 0)
    single_punch_count = int(counts_row.single_punch_count or 0)
    late_penalty_count = int(counts_row.late_penalty_count or 0)

    cat_conditions = list(base_conditions)
    if category == "NEEDS_REVIEW":
        cat_conditions.append(is_needs_review)
        total = needs_review_count
    elif category == "SINGLE_PUNCH":
        cat_conditions.append(is_single)
        total = single_punch_count
    elif category == "LATE_PENALTY":
        cat_conditions.append(is_late_penalty)
        total = late_penalty_count
    else:
        total = all_count

    offset = max(0, (page - 1) * page_size)
    rows = (
        await session.execute(
            select(AttendanceDailyRecord)
            .where(*cat_conditions)
            .order_by(AttendanceDailyRecord.calendar_date.desc(), AttendanceDailyRecord.updated_at.desc())
            .offset(offset)
            .limit(page_size)
        )
    ).scalars().all()

    items = [
        DailyAttendanceRead(
            id=r.id,
            tenant_id=r.tenant_id,
            employee_id=r.employee_id,
            calendar_date=r.calendar_date,
            dated_shift_instance_id=r.dated_shift_instance_id,
            shift_template_id=None,
            shift_code=None,
            shift_name=None,
            status=r.status,
            worked_duration_minutes=r.worked_duration_minutes,
            scheduled_duration_minutes=r.scheduled_duration_minutes,
            worked_ratio=float(r.worked_ratio),
            late_minutes=r.late_minutes,
            early_departure_minutes=r.early_departure_minutes,
            overtime_minutes=r.overtime_minutes,
            is_single_punch=r.is_single_punch,
            anomaly_code=r.anomaly_code,
            created_at=r.created_at,
            updated_at=r.updated_at,
            sessions=[],
        )
        for r in rows
    ]

    return PaginatedAnomaliesRead(
        items=items,
        total=total,
        all_count=all_count,
        needs_review_count=needs_review_count,
        single_punch_count=single_punch_count,
        late_penalty_count=late_penalty_count,
        page=page,
        page_size=page_size,
    )


async def list_unassigned_punches_paged(
    session: AsyncSession,
    tenant_id: UUID,
    *,
    start_date: date,
    end_date: date,
    search: str | None = None,
    branch_name: str | None = None,
    department_name: str | None = None,
    category: str = "ALL",
    actionable_only: bool = False,
    page: int = 1,
    page_size: int = 25,
) -> PaginatedUnassignedPunchesRead:
    """Server-side paginated unassigned punches with category counts."""
    all_items = await list_unassigned_punches(
        session=session,
        tenant_id=tenant_id,
        start_date=start_date,
        end_date=end_date,
    )
    q = (search or "").strip().lower()
    base_filtered: list[UnassignedPunchRead] = []
    for p in all_items:
        if actionable_only and p.reason == "PENDING_EVALUATION":
            continue
        if branch_name and p.branch_name != branch_name:
            continue
        if department_name and p.department_name != department_name:
            continue
        if (
            q
            and q not in p.full_name.lower()
            and q not in p.employee_code.lower()
            and q not in p.reason_detail.lower()
            and q not in p.calendar_date.isoformat()
        ):
            continue
        base_filtered.append(p)

    no_shift_count = 0
    outside_window_count = 0
    rest_or_holiday_count = 0
    for p in base_filtered:
        if p.reason in {"NO_SHIFT_SCHEDULED", "UNPUBLISHED_ROSTER"}:
            no_shift_count += 1
        elif p.reason == "OUTSIDE_SHIFT_WINDOW":
            outside_window_count += 1
        elif p.reason in {"REST_DAY", "HOLIDAY"}:
            rest_or_holiday_count += 1

    if category == "NO_SHIFT":
        cat_filtered = [p for p in base_filtered if p.reason in {"NO_SHIFT_SCHEDULED", "UNPUBLISHED_ROSTER"}]
    elif category == "OUTSIDE_SHIFT_WINDOW":
        cat_filtered = [p for p in base_filtered if p.reason == "OUTSIDE_SHIFT_WINDOW"]
    elif category == "REST_OR_HOLIDAY":
        cat_filtered = [p for p in base_filtered if p.reason in {"REST_DAY", "HOLIDAY"}]
    else:
        cat_filtered = base_filtered

    offset = max(0, (page - 1) * page_size)
    return PaginatedUnassignedPunchesRead(
        items=cat_filtered[offset : offset + page_size],
        total=len(cat_filtered),
        all_count=len(base_filtered),
        no_shift_count=no_shift_count,
        outside_window_count=outside_window_count,
        rest_or_holiday_count=rest_or_holiday_count,
        page=page,
        page_size=page_size,
    )


async def list_employee_summary_paged(
    session: AsyncSession,
    tenant_id: UUID,
    *,
    start_date: date,
    end_date: date,
    branch_id: UUID | None = None,
    department_id: UUID | None = None,
    search: str | None = None,
    employee_status: str = "active",
    page: int = 1,
    page_size: int = 25,
) -> PaginatedEmployeeSummaryRead:
    """Server-side paginated per-employee attendance summary for a date range.

    Starts from Employee (LEFT OUTER JOIN AttendanceDailyRecord) so employees
    with zero scheduled/evaluated days in the range still appear with 0 counts.
    """
    emp_conditions = [Employee.tenant_id == tenant_id]
    if employee_status == "active":
        emp_conditions.append(Employee.is_active.is_(True))
    elif employee_status == "inactive":
        emp_conditions.append(Employee.is_active.is_(False))
    if branch_id is not None:
        emp_conditions.append(Employee.branch_id == branch_id)
    if department_id is not None:
        emp_conditions.append(Employee.department_id == department_id)
    if search and search.strip():
        q = f"%{search.strip()}%"
        emp_conditions.append(
            or_(
                Employee.full_name.ilike(q),
                Employee.employee_code.ilike(q),
            )
        )

    last_calculated_at = (
        await session.execute(
            select(func.max(AttendanceDailyRecord.updated_at)).where(
                AttendanceDailyRecord.tenant_id == tenant_id
            )
        )
    ).scalar_one_or_none()

    total = int(
        (
            await session.execute(
                select(func.count()).select_from(Employee).where(*emp_conditions)
            )
        ).scalar_one()
        or 0
    )
    if total == 0:
        return PaginatedEmployeeSummaryRead(
            items=[],
            total=0,
            page=page,
            page_size=page_size,
            last_calculated_at=last_calculated_at,
        )

    is_anomaly_expr = or_(
        AttendanceDailyRecord.status == "NEEDS_REVIEW",
        AttendanceDailyRecord.is_single_punch.is_(True),
        and_(
            AttendanceDailyRecord.anomaly_code.is_not(None),
            AttendanceDailyRecord.anomaly_code != "",
        ),
    )

    offset = max(0, (page - 1) * page_size)
    rows = (
        await session.execute(
            select(
                Employee.id.label("employee_id"),
                Employee.employee_code,
                Employee.full_name,
                Employee.is_active,
                Employee.branch_id,
                Department.name.label("department_name"),
                Designation.name.label("designation_name"),
                func.count(AttendanceDailyRecord.id).label("days"),
                func.coalesce(
                    func.sum(case((AttendanceDailyRecord.status == "PRESENT", 1), else_=0)),
                    0,
                ).label("present"),
                func.coalesce(
                    func.sum(case((AttendanceDailyRecord.status == "HALF_DAY", 1), else_=0)),
                    0,
                ).label("half_day"),
                func.coalesce(
                    func.sum(case((AttendanceDailyRecord.status == "ABSENT", 1), else_=0)),
                    0,
                ).label("absent"),
                func.coalesce(
                    func.sum(case((is_anomaly_expr, 1), else_=0)),
                    0,
                ).label("anomalies"),
                func.coalesce(func.sum(AttendanceDailyRecord.worked_duration_minutes), 0).label(
                    "worked_minutes"
                ),
                func.coalesce(func.sum(AttendanceDailyRecord.overtime_minutes), 0).label(
                    "overtime_minutes"
                ),
            )
            .select_from(Employee)
            .outerjoin(
                AttendanceDailyRecord,
                and_(
                    AttendanceDailyRecord.tenant_id == Employee.tenant_id,
                    AttendanceDailyRecord.employee_id == Employee.id,
                    AttendanceDailyRecord.calendar_date >= start_date,
                    AttendanceDailyRecord.calendar_date <= end_date,
                ),
            )
            .outerjoin(
                Department,
                and_(
                    Department.tenant_id == Employee.tenant_id,
                    Department.id == Employee.department_id,
                ),
            )
            .outerjoin(
                Designation,
                and_(
                    Designation.tenant_id == Employee.tenant_id,
                    Designation.id == Employee.designation_id,
                ),
            )
            .where(*emp_conditions)
            .group_by(Employee.id, Department.name, Designation.name)
            .order_by(
                Employee.is_active.desc(),
                func.count(AttendanceDailyRecord.id).desc(),
                Employee.full_name.asc(),
            )
            .offset(offset)
            .limit(page_size)
        )
    ).all()

    items = [
        EmployeeSummaryItemRead(
            employee_id=r.employee_id,
            employee_code=r.employee_code,
            full_name=r.full_name,
            is_active=r.is_active,
            branch_id=r.branch_id,
            department_name=r.department_name,
            designation_name=r.designation_name,
            days=int(r.days or 0),
            present=int(r.present or 0),
            half_day=int(r.half_day or 0),
            absent=int(r.absent or 0),
            anomalies=int(r.anomalies or 0),
            worked_minutes=int(r.worked_minutes or 0),
            overtime_minutes=int(r.overtime_minutes or 0),
        )
        for r in rows
    ]

    return PaginatedEmployeeSummaryRead(
        items=items,
        total=total,
        page=page,
        page_size=page_size,
        last_calculated_at=last_calculated_at,
    )


def _format_ist_hhmm(iso_str: str | None) -> str | None:
    if not iso_str:
        return None
    try:
        dt = datetime.fromisoformat(iso_str)
        if dt.tzinfo is None:
            dt = dt.replace(tzinfo=UTC)
        return dt.astimezone(IST).strftime("%H:%M")
    except (ValueError, TypeError):
        return None


def _sessions_from_trace(trace: AttendanceExplanationTrace | None) -> list[AttendanceSessionRead]:
    if trace is None:
        return []
    session_traces = trace.trace_payload.get("sessions", []) or []
    sessions: list[AttendanceSessionRead] = []
    for s in session_traces:
        pairs = s.get("pairs")
        if isinstance(pairs, list) and len(pairs) > 0:
            for p in pairs:
                sessions.append(
                    AttendanceSessionRead(
                        check_in=_format_ist_hhmm(p.get("in_punch")),
                        check_out=_format_ist_hhmm(p.get("out_punch")),
                    )
                )
        else:
            sessions.append(
                AttendanceSessionRead(
                    check_in=_format_ist_hhmm(s.get("in_punch")),
                    check_out=_format_ist_hhmm(s.get("out_punch")),
                )
            )
    return sessions


async def list_daily_attendance_paged(
    session: AsyncSession,
    tenant_id: UUID,
    *,
    start_date: date | None = None,
    end_date: date | None = None,
    branch_id: UUID | None = None,
    department_id: UUID | None = None,
    designation_id: UUID | None = None,
    shift_template_id: UUID | None = None,
    search: str | None = None,
    status: str | None = None,
    exception_only: bool = False,
    page: int = 1,
    page_size: int = 25,
) -> PaginatedDailyAttendanceRead:
    """Server-side paginated daily attendance rollup with KPI counts and current-page traces/shifts."""
    base_conditions = [AttendanceDailyRecord.tenant_id == tenant_id]
    if start_date is not None:
        base_conditions.append(AttendanceDailyRecord.calendar_date >= start_date)
    if end_date is not None:
        base_conditions.append(AttendanceDailyRecord.calendar_date <= end_date)

    empty_counts = DailyRollupCountsRead(present=0, half_day=0, absent=0, anomaly=0, total=0)
    last_calculated_at = (
        await session.execute(
            select(func.max(AttendanceDailyRecord.updated_at)).where(
                AttendanceDailyRecord.tenant_id == tenant_id
            )
        )
    ).scalar_one_or_none()

    if branch_id or department_id or designation_id or (search and search.strip()):
        emp_stmt = select(Employee.id).where(Employee.tenant_id == tenant_id)
        if branch_id is not None:
            emp_stmt = emp_stmt.where(Employee.branch_id == branch_id)
        if department_id is not None:
            emp_stmt = emp_stmt.where(Employee.department_id == department_id)
        if designation_id is not None:
            emp_stmt = emp_stmt.where(Employee.designation_id == designation_id)
        if search and search.strip():
            q = f"%{search.strip()}%"
            emp_stmt = emp_stmt.outerjoin(
                Department,
                and_(
                    Department.tenant_id == Employee.tenant_id,
                    Department.id == Employee.department_id,
                ),
            ).where(
                or_(
                    Employee.full_name.ilike(q),
                    Employee.employee_code.ilike(q),
                    Department.name.ilike(q),
                )
            )
        matching_emp_ids = list((await session.execute(emp_stmt)).scalars().all())
        if not matching_emp_ids:
            return PaginatedDailyAttendanceRead(
                items=[],
                total=0,
                counts=empty_counts,
                page=page,
                page_size=page_size,
                last_calculated_at=last_calculated_at,
            )
        base_conditions.append(AttendanceDailyRecord.employee_id.in_(matching_emp_ids))

    if shift_template_id is not None:
        inst_stmt = select(DatedShiftInstance.id).where(
            DatedShiftInstance.tenant_id == tenant_id,
            DatedShiftInstance.shift_template_id == shift_template_id,
        )
        if start_date is not None:
            inst_stmt = inst_stmt.where(DatedShiftInstance.calendar_date >= start_date)
        if end_date is not None:
            inst_stmt = inst_stmt.where(DatedShiftInstance.calendar_date <= end_date)
        matching_inst_ids = list((await session.execute(inst_stmt)).scalars().all())
        if not matching_inst_ids:
            return PaginatedDailyAttendanceRead(
                items=[],
                total=0,
                counts=empty_counts,
                page=page,
                page_size=page_size,
                last_calculated_at=last_calculated_at,
            )
        base_conditions.append(AttendanceDailyRecord.dated_shift_instance_id.in_(matching_inst_ids))

    is_anomaly_expr = or_(
        AttendanceDailyRecord.status == "NEEDS_REVIEW",
        AttendanceDailyRecord.is_single_punch.is_(True),
        and_(
            AttendanceDailyRecord.anomaly_code.is_not(None),
            AttendanceDailyRecord.anomaly_code != "",
        ),
    )

    counts_row = (
        await session.execute(
            select(
                func.count().label("total"),
                func.coalesce(
                    func.sum(case((AttendanceDailyRecord.status == "PRESENT", 1), else_=0)),
                    0,
                ).label("present"),
                func.coalesce(
                    func.sum(case((AttendanceDailyRecord.status == "HALF_DAY", 1), else_=0)),
                    0,
                ).label("half_day"),
                func.coalesce(
                    func.sum(case((AttendanceDailyRecord.status == "ABSENT", 1), else_=0)),
                    0,
                ).label("absent"),
                func.coalesce(func.sum(case((is_anomaly_expr, 1), else_=0)), 0).label("anomaly"),
            ).where(*base_conditions)
        )
    ).one()

    counts = DailyRollupCountsRead(
        present=int(counts_row.present or 0),
        half_day=int(counts_row.half_day or 0),
        absent=int(counts_row.absent or 0),
        anomaly=int(counts_row.anomaly or 0),
        total=int(counts_row.total or 0),
    )

    table_conditions = list(base_conditions)
    has_table_filter = False
    if status and status != "ALL":
        table_conditions.append(AttendanceDailyRecord.status == status)
        has_table_filter = True
    if exception_only:
        table_conditions.append(is_anomaly_expr)
        has_table_filter = True

    if has_table_filter:
        total = int(
            (
                await session.execute(
                    select(func.count()).select_from(AttendanceDailyRecord).where(*table_conditions)
                )
            ).scalar_one()
            or 0
        )
    else:
        total = counts.total

    if total == 0:
        return PaginatedDailyAttendanceRead(
            items=[],
            total=0,
            counts=counts,
            page=page,
            page_size=page_size,
            last_calculated_at=last_calculated_at,
        )

    offset = max(0, (page - 1) * page_size)
    rows = (
        await session.execute(
            select(AttendanceDailyRecord)
            .where(*table_conditions)
            .order_by(AttendanceDailyRecord.calendar_date.desc(), AttendanceDailyRecord.updated_at.desc())
            .offset(offset)
            .limit(page_size)
        )
    ).scalars().all()

    record_ids = [r.id for r in rows]
    traces_by_record = await list_traces_by_record_ids(
        session=session,
        tenant_id=tenant_id,
        record_ids=record_ids,
    )
    instance_ids = [r.dated_shift_instance_id for r in rows if r.dated_shift_instance_id]
    shift_map = await list_shift_instances_for_records(
        session=session,
        tenant_id=tenant_id,
        instance_ids=instance_ids,
    )

    items: list[DailyAttendanceRead] = []
    for r in rows:
        shift_template_id_val = shift_code = shift_name = None
        if r.dated_shift_instance_id:
            info = shift_map.get(r.dated_shift_instance_id)
            if info:
                shift_template_id_val, shift_code, shift_name = info
        items.append(
            DailyAttendanceRead(
                id=r.id,
                tenant_id=r.tenant_id,
                employee_id=r.employee_id,
                calendar_date=r.calendar_date,
                dated_shift_instance_id=r.dated_shift_instance_id,
                shift_template_id=shift_template_id_val,
                shift_code=shift_code,
                shift_name=shift_name,
                status=r.status,
                worked_duration_minutes=r.worked_duration_minutes,
                scheduled_duration_minutes=r.scheduled_duration_minutes,
                worked_ratio=float(r.worked_ratio),
                late_minutes=r.late_minutes,
                early_departure_minutes=r.early_departure_minutes,
                overtime_minutes=r.overtime_minutes,
                is_single_punch=r.is_single_punch,
                anomaly_code=r.anomaly_code,
                created_at=r.created_at,
                updated_at=r.updated_at,
                sessions=_sessions_from_trace(traces_by_record.get(r.id)),
            )
        )

    return PaginatedDailyAttendanceRead(
        items=items,
        total=total,
        counts=counts,
        page=page,
        page_size=page_size,
        last_calculated_at=last_calculated_at,
    )
