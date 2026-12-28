from datetime import UTC, date, datetime
from decimal import Decimal
from uuid import UUID, uuid4

from sqlalchemy.ext.asyncio import AsyncSession

from app.core.errors import ProblemError
from app.models.policy import PolicyMaster
from app.models.work_mode import WorkModeRequest
from app.modules.employees.repository import get_employee_by_id
from app.modules.work_modes.repository import (
    count_approved_wfh_days_in_month,
    count_approved_wfh_days_in_week,
    get_work_mode_by_date_session,
    get_work_mode_request,
    insert_work_mode_request,
    list_approved_work_modes,
    list_open_work_modes_for_date,
    list_work_mode_requests,
    week_bounds,
)
from app.modules.work_modes.schemas import WorkModeApply


def _session_weight(session_target: str) -> Decimal:
    return Decimal("1.0") if session_target == "FULL" else Decimal("0.5")


def _can_auto_approve_wfh(
    *,
    auto_approval_enabled: bool,
    weekly_quota: int | None,
    monthly_quota: int | None,
    weekly_used: Decimal,
    monthly_used: Decimal,
    requested_weight: Decimal,
) -> bool:
    if not auto_approval_enabled:
        return False
    if weekly_quota is None and monthly_quota is None:
        return False
    if weekly_quota is not None and weekly_used + requested_weight > Decimal(weekly_quota):
        return False
    if monthly_quota is not None and monthly_used + requested_weight > Decimal(monthly_quota):
        return False
    return True


def work_mode_coverage(rows: list[WorkModeRequest]) -> tuple[str | None, str | None]:
    """Return the mode and how much of the day it covers: FULL, FIRST_HALF, SECOND_HALF, or BOTH."""
    if not rows:
        return None, None
    full = next((row for row in rows if row.session_target == "FULL"), None)
    if full is not None:
        return full.work_mode, "FULL"
    targets = {row.session_target for row in rows}
    mode = "WFH" if any(row.work_mode == "WFH" for row in rows) else rows[0].work_mode
    if {"FIRST_HALF", "SECOND_HALF"} <= targets:
        return mode, "BOTH"
    return mode, rows[0].session_target


async def _recalculate_day(
    session: AsyncSession,
    tenant_id: UUID,
    employee_id: UUID,
    calendar_date: date,
) -> None:
    """Refresh the day when a roster exists. A missing shift must not fail the request."""
    from app.modules.attendance.service import calculate_and_save_daily_attendance

    try:
        await calculate_and_save_daily_attendance(session, tenant_id, employee_id, calendar_date)
    except ProblemError:
        return


async def resolve_employee_policy(
    session: AsyncSession,
    tenant_id: UUID,
    employee_id: UUID,
    calendar_date: date,
) -> PolicyMaster | None:
    from app.modules.employees.repository import get_employee_by_id
    from app.modules.policies.repository import (
        get_policy,
        get_policy_assignment_for_date,
    )
    from app.modules.policies.service import resolve_policy_snapshot_for_date

    # 1. Prefer effective-dated assignment for calendar_date
    assignment = await get_policy_assignment_for_date(session, tenant_id, employee_id, calendar_date)
    policy_id = assignment.policy_id if assignment is not None else None

    # 2. Fallback to employee.policy_id if no assignment covers calendar_date
    if policy_id is None:
        employee = await get_employee_by_id(session, tenant_id, employee_id)
        if employee is not None:
            policy_id = employee.policy_id

    if policy_id is None:
        return None

    policy = await get_policy(session, tenant_id, policy_id)
    if policy is None or not policy.is_active or policy.deleted_at is not None:
        return None

    return await resolve_policy_snapshot_for_date(session, tenant_id, policy, calendar_date)  # type: ignore[return-value]


async def get_wfh_quota_summary(
    session: AsyncSession,
    tenant_id: UUID,
    employee_id: UUID,
    target_date: date,
) -> dict[str, object]:
    from app.modules.policies.resolver import resolve_effective_policy

    policy = await resolve_employee_policy(session, tenant_id, employee_id, target_date)
    effective_pol = await resolve_effective_policy(session, tenant_id, employee_id, base_policy=policy)

    week_start_day = effective_pol.wfh_week_start_day or "MONDAY"
    wk_start, wk_end = week_bounds(target_date, week_start_day)
    weekly_used = await count_approved_wfh_days_in_week(
        session, tenant_id, employee_id, target_date, week_start_day
    )
    monthly_used = await count_approved_wfh_days_in_month(
        session, tenant_id, employee_id, target_date.year, target_date.month
    )
    approved_today = await list_approved_work_modes(session, tenant_id, employee_id, target_date)
    today_mode, today_target = work_mode_coverage(approved_today)

    can_auto_full = bool(
        effective_pol.allow_wfh
        and _can_auto_approve_wfh(
            auto_approval_enabled=effective_pol.wfh_auto_approval_enabled,
            weekly_quota=effective_pol.wfh_weekly_auto_quota,
            monthly_quota=effective_pol.wfh_monthly_auto_quota,
            weekly_used=weekly_used,
            monthly_used=monthly_used,
            requested_weight=Decimal("1.0"),
        )
    )
    return {
        "allow_wfh": bool(effective_pol.allow_wfh),
        "auto_approval_enabled": bool(effective_pol.wfh_auto_approval_enabled),
        "require_location": bool(effective_pol.wfh_require_location),
        "week_start_day": week_start_day,
        "week_start": wk_start.isoformat(),
        "week_end": wk_end.isoformat(),
        "weekly_used": float(weekly_used),
        "weekly_quota": effective_pol.wfh_weekly_auto_quota,
        "monthly_used": float(monthly_used),
        "monthly_quota": effective_pol.wfh_monthly_auto_quota,
        "today_approved_mode": today_mode,
        "today_approved_target": today_target,
        "can_auto_wfh_check_in": bool(
            today_mode in {"WFH", "ON_DUTY"} or can_auto_full
        ),
    }


async def apply_work_mode(
    session: AsyncSession,
    tenant_id: UUID,
    employee_id: UUID,
    payload: WorkModeApply,
) -> WorkModeRequest:
    emp = await get_employee_by_id(session, tenant_id, employee_id)
    if emp is None:
        raise ProblemError(404, "Employee not found", "The employee is not in this tenant.")
    if not emp.is_active:
        raise ProblemError(400, "Inactive employee", "Cannot apply work mode for a deactivated employee.")

    existing = await get_work_mode_by_date_session(
        session, tenant_id, employee_id, payload.calendar_date, payload.session_target
    )
    if existing is not None:
        raise ProblemError(
            409,
            "Duplicate work mode request",
            f"A work mode request already exists for {payload.calendar_date} ({payload.session_target}).",
        )

    open_rows = await list_open_work_modes_for_date(session, tenant_id, employee_id, payload.calendar_date)
    if payload.session_target == "FULL" and open_rows:
        raise ProblemError(
            409,
            "Overlapping work mode request",
            f"A partial-day work mode request already exists for {payload.calendar_date}.",
        )
    if payload.session_target in {"FIRST_HALF", "SECOND_HALF"} and any(
        r.session_target == "FULL" for r in open_rows
    ):
        raise ProblemError(
            409,
            "Overlapping work mode request",
            f"A FULL-day work mode request already exists for {payload.calendar_date}.",
        )

    policy = await resolve_employee_policy(session, tenant_id, employee_id, payload.calendar_date)
    from app.modules.policies.resolver import resolve_effective_policy
    effective_pol = await resolve_effective_policy(session, tenant_id, employee_id, base_policy=policy)

    if payload.work_mode == "WFH":
        if not effective_pol.allow_wfh:
            raise ProblemError(
                422,
                "Work From Home disabled",
                "Work From Home is disabled for this employee/department/role",
            )

        requested_weight = _session_weight(payload.session_target)
        weekly_used = await count_approved_wfh_days_in_week(
            session,
            tenant_id,
            employee_id,
            payload.calendar_date,
            effective_pol.wfh_week_start_day or "MONDAY",
        )
        monthly_used = await count_approved_wfh_days_in_month(
            session, tenant_id, employee_id, payload.calendar_date.year, payload.calendar_date.month
        )
        if _can_auto_approve_wfh(
            auto_approval_enabled=effective_pol.wfh_auto_approval_enabled,
            weekly_quota=effective_pol.wfh_weekly_auto_quota,
            monthly_quota=effective_pol.wfh_monthly_auto_quota,
            weekly_used=weekly_used,
            monthly_used=monthly_used,
            requested_weight=requested_weight,
        ):
            status = "APPROVED"
            is_auto_approved = True
            decision_reason = "Auto-approved within WFH policy quota"
        else:
            status = "PENDING"
            is_auto_approved = False
            decision_reason = None
    else:  # ON_DUTY
        status = "PENDING"
        is_auto_approved = False
        decision_reason = None

    now = datetime.now(UTC)
    row = WorkModeRequest(
        id=uuid4(),
        tenant_id=tenant_id,
        employee_id=employee_id,
        work_mode=payload.work_mode,
        calendar_date=payload.calendar_date,
        session_target=payload.session_target,
        reason=payload.reason.strip(),
        status=status,
        is_auto_approved=is_auto_approved,
        approver_user_id=None,
        decision_reason=decision_reason,
        created_at=now,
        updated_at=now,
    )
    created = await insert_work_mode_request(session, row)

    if created.status == "APPROVED":
        await _recalculate_day(session, tenant_id, employee_id, payload.calendar_date)

    return created


async def review_work_mode(
    session: AsyncSession,
    tenant_id: UUID,
    request_id: UUID,
    approve: bool,
    approver_user_id: UUID,
    decision_reason: str | None = None,
) -> WorkModeRequest:
    req = await get_work_mode_request(session, tenant_id, request_id)
    if req is None:
        raise ProblemError(404, "Work mode request not found", "The request was not found in this tenant.")

    if req.status != "PENDING":
        raise ProblemError(409, "Request already reviewed", f"Work mode request is already {req.status}.")

    emp = await get_employee_by_id(session, tenant_id, req.employee_id)
    if emp is not None and emp.user_id == approver_user_id:
        raise ProblemError(403, "Self-approval forbidden", "You cannot approve or reject your own work mode request.")

    if not approve and (not decision_reason or not decision_reason.strip()):
        raise ProblemError(422, "Decision reason required", "Rejection requires a decision reason.")

    now = datetime.now(UTC)
    req.status = "APPROVED" if approve else "REJECTED"
    req.approver_user_id = approver_user_id
    req.decision_reason = decision_reason.strip() if decision_reason else None
    req.updated_at = now
    await session.flush()

    if req.status == "APPROVED":
        await _recalculate_day(session, tenant_id, req.employee_id, req.calendar_date)

    return req


async def cancel_work_mode_request(
    session: AsyncSession,
    tenant_id: UUID,
    employee_id: UUID,
    request_id: UUID,
) -> None:
    req = await get_work_mode_request(session, tenant_id, request_id)
    if req is None or req.employee_id != employee_id:
        raise ProblemError(404, "Work mode request not found", "The request was not found.")
    if req.status != "PENDING":
        raise ProblemError(
            409,
            "Cannot cancel reviewed request",
            f"Only PENDING requests can be cancelled (current status: {req.status}).",
        )
    await session.delete(req)
    await session.flush()


async def list_requests(
    session: AsyncSession,
    tenant_id: UUID,
    employee_id: UUID | None = None,
    status: str | None = None,
    calendar_date: date | None = None,
    start_date: date | None = None,
    end_date: date | None = None,
) -> list[WorkModeRequest]:
    return await list_work_mode_requests(
        session,
        tenant_id,
        employee_id=employee_id,
        status=status,
        calendar_date=calendar_date,
        start_date=start_date,
        end_date=end_date,
    )
