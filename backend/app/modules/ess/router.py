from datetime import UTC, date, datetime, time
from typing import Annotated
from zoneinfo import ZoneInfo

from fastapi import APIRouter, Depends, Query

from app.api.deps import CurrentUser, SessionDep, require_permission
from app.core.errors import ProblemError
from app.modules.attendance.cutoff import ist_today
from app.modules.attendance.repository import (
    find_attendance_record,
    get_trace_by_record_id,
    list_attendance_records,
)
from app.modules.branches import repository as branch_repo
from app.modules.departments import repository as dept_repo
from app.modules.designations import repository as desig_repo
from app.modules.employees import repository as emp_repo
from app.modules.employees.service import employee_to_out
from app.modules.leave.repository import list_holidays
from app.modules.overtime.repository import list_overtime_records
from app.modules.overtime.schemas import OvertimeRecordOut
from app.modules.privacy.repository import list_consent_events
from app.modules.punches.repository import list_punch_events
from app.modules.roster.repository import list_dated_shift_instances
from app.modules.work_modes.schemas import WorkModeApply, WorkModeOut
from app.modules.work_modes.service import apply_work_mode, list_requests

router = APIRouter(prefix="/ess", tags=["ess"])


async def _own_employee(session, current: CurrentUser, *, require_active: bool = False):
    emp = await emp_repo.get_employee_by_user_id(session, current.tenant_id, current.user.id)
    if emp is None:
        raise ProblemError(404, "Employee profile missing", "This sign-in is not linked to an employee.")
    if require_active and not emp.is_active:
        raise ProblemError(403, "Inactive employee", "Your employee profile has been deactivated.")
    return emp


@router.get("/today")
async def today(
    session: SessionDep,
    current: Annotated[CurrentUser, Depends(require_permission("ess.calendar.read"))],
) -> dict[str, object]:
    emp = await _own_employee(session, current)
    day = ist_today(datetime.now(UTC))
    ist = ZoneInfo("Asia/Kolkata")
    start = datetime.combine(day, time.min, tzinfo=ist).astimezone(UTC)
    end = datetime.combine(day, time.max, tzinfo=ist).astimezone(UTC)
    punches = await list_punch_events(
        session, current.tenant_id, employee_id=emp.id, start_time=start, end_time=end
    )
    records = await list_attendance_records(
        session, current.tenant_id, employee_id=emp.id, start_date=day, end_date=day
    )
    record = records[0] if records else None
    shifts = await list_dated_shift_instances(
        session, current.tenant_id, employee_id=emp.id, start_date=day, end_date=day
    )
    today_shift = shifts[0] if shifts else None
    trace = None
    if record is not None:
        trace_row = await get_trace_by_record_id(session, current.tenant_id, record.id)
        trace = trace_row.trace_json if trace_row is not None else None

    return {
        "employee_id": str(emp.id),
        "employee_code": emp.employee_code,
        "branch_id": str(emp.branch_id),
        "calendar_date": day.isoformat(),
        "punches": [p.punch_time.isoformat() for p in punches],
        "status": None if record is None else record.status,
        "worked_duration_minutes": None if record is None else record.worked_duration_minutes,
        "overtime_minutes": 0 if record is None else record.overtime_minutes,
        "anomaly_code": None if record is None else record.anomaly_code,
        "shift": None
        if today_shift is None
        else {
            "status": today_shift.status,
            "is_rest_day": today_shift.is_rest_day,
            "sessions": today_shift.sessions,
        },
        "trace_summary": trace,
    }


@router.get("/profile")
async def profile(
    session: SessionDep,
    current: Annotated[CurrentUser, Depends(require_permission("ess.calendar.read"))],
) -> dict[str, object]:
    emp = await _own_employee(session, current)
    branch = await branch_repo.get_branch_by_id(session, current.tenant_id, emp.branch_id)
    dept = (
        await dept_repo.get_department_by_id(session, current.tenant_id, emp.department_id)
        if emp.department_id
        else None
    )
    desig = (
        await desig_repo.get_designation_by_id(session, current.tenant_id, emp.designation_id)
        if emp.designation_id
        else None
    )
    consents = await list_consent_events(session, current.tenant_id, emp.id)
    return {
        "employee": employee_to_out(emp).model_dump(mode="json"),
        "branch_name": branch.name if branch is not None else None,
        "department_name": dept.name if dept is not None else None,
        "designation_name": desig.name if desig is not None else emp.designation,
        "consent_events": [
            {
                "id": str(c.id),
                "action": c.action,
                "purpose": c.purpose,
                "retention": c.retention,
                "recorded_at": c.recorded_at.isoformat(),
            }
            for c in consents
        ],
    }


@router.get("/holidays")
async def ess_holidays(
    session: SessionDep,
    current: Annotated[CurrentUser, Depends(require_permission("ess.calendar.read"))],
    start_date: Annotated[date, Query()],
    end_date: Annotated[date, Query()],
) -> list[dict[str, str]]:
    emp = await _own_employee(session, current)
    rows = await list_holidays(session, current.tenant_id, emp.branch_id, start_date, end_date)
    return [
        {"id": str(row.id), "calendar_date": row.calendar_date.isoformat(), "name": row.name}
        for row in rows
    ]


@router.get("/attendance/{calendar_date}/trace")
async def attendance_trace(
    calendar_date: date,
    session: SessionDep,
    current: Annotated[CurrentUser, Depends(require_permission("ess.calendar.read"))],
) -> dict[str, object]:
    emp = await _own_employee(session, current)
    record = await find_attendance_record(session, current.tenant_id, emp.id, calendar_date)
    if record is None:
        raise ProblemError(404, "Attendance record not found", "No attendance record exists for that date.")
    trace = await get_trace_by_record_id(session, current.tenant_id, record.id)
    return {
        "calendar_date": record.calendar_date.isoformat(),
        "status": record.status,
        "worked_duration_minutes": record.worked_duration_minutes,
        "overtime_minutes": record.overtime_minutes,
        "anomaly_code": record.anomaly_code,
        "trace": trace.trace_json if trace is not None else None,
    }


@router.get("/calendar")
async def calendar(
    session: SessionDep,
    current: Annotated[CurrentUser, Depends(require_permission("ess.calendar.read"))],
    start_date: Annotated[date, Query()],
    end_date: Annotated[date, Query()],
) -> list[dict[str, object]]:
    emp = await _own_employee(session, current)
    records = await list_attendance_records(
        session,
        current.tenant_id,
        employee_id=emp.id,
        start_date=start_date,
        end_date=end_date,
    )
    return [
        {
            "calendar_date": row.calendar_date.isoformat(),
            "status": row.status,
            "worked_duration_minutes": row.worked_duration_minutes,
            "overtime_minutes": row.overtime_minutes,
            "anomaly_code": row.anomaly_code,
        }
        for row in records
    ]


@router.get("/shifts")
async def shifts(
    session: SessionDep,
    current: Annotated[CurrentUser, Depends(require_permission("ess.calendar.read"))],
    start_date: Annotated[date, Query()],
    end_date: Annotated[date, Query()],
) -> list[dict[str, object]]:
    emp = await _own_employee(session, current)
    rows = await list_dated_shift_instances(
        session,
        current.tenant_id,
        employee_id=emp.id,
        start_date=start_date,
        end_date=end_date,
    )
    return [
        {
            "calendar_date": row.calendar_date.isoformat(),
            "status": row.status,
            "is_rest_day": row.is_rest_day,
            "sessions": row.sessions,
        }
        for row in rows
    ]


@router.post("/work-modes/apply", response_model=WorkModeOut, status_code=201)
async def ess_apply_work_mode(
    payload: WorkModeApply,
    session: SessionDep,
    current: Annotated[CurrentUser, Depends(require_permission("work_mode.request.create"))],
) -> WorkModeOut:
    emp = await _own_employee(session, current, require_active=True)
    row = await apply_work_mode(session, current.tenant_id, emp.id, payload)
    return WorkModeOut.model_validate(row)


@router.get("/work-modes/my-requests", response_model=list[WorkModeOut])
async def ess_my_work_mode_requests(
    session: SessionDep,
    current: Annotated[CurrentUser, Depends(require_permission("work_mode.request.read"))],
    status_filter: str | None = Query(default=None, alias="status"),
    calendar_date: date | None = None,
    start_date: date | None = None,
    end_date: date | None = None,
) -> list[WorkModeOut]:
    emp = await _own_employee(session, current)
    rows = await list_requests(
        session,
        current.tenant_id,
        employee_id=emp.id,
        status=status_filter,
        calendar_date=calendar_date,
        start_date=start_date,
        end_date=end_date,
    )
    return [WorkModeOut.model_validate(r) for r in rows]


@router.get("/overtime/my-records", response_model=list[OvertimeRecordOut])
async def ess_my_overtime_records(
    session: SessionDep,
    current: Annotated[
        CurrentUser,
        Depends(require_permission("overtime_record:read", "overtime.record.read", "ess.calendar.read")),
    ],
    status_filter: str | None = Query(default=None, alias="status"),
    start_date: date | None = None,
    end_date: date | None = None,
) -> list[OvertimeRecordOut]:
    emp = await _own_employee(session, current)
    rows = await list_overtime_records(
        session,
        current.tenant_id,
        employee_id=emp.id,
        status=status_filter,
        start_date=start_date,
        end_date=end_date,
    )
    return [OvertimeRecordOut.model_validate(r) for r in rows]


