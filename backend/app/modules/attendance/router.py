from datetime import UTC, date, datetime, timedelta
from typing import Annotated, Literal
from uuid import UUID

from fastapi import APIRouter, Depends, Query
from zoneinfo import ZoneInfo

from app.api.deps import CurrentUser, SessionDep, require_permission
from app.core.errors import ProblemError
from app.models.attendance import AttendanceDailyRecord
from app.modules.attendance.repository import (
    get_trace_by_record_id,
    list_attendance_records,
    list_rollup_failures,
    list_shift_instances_for_records,
    list_traces_by_record_ids,
)
from app.modules.attendance.board_service import live_board
from app.modules.attendance.cutoff import run_cutoff_rollup
from app.modules.attendance.schemas import (
    AttendanceSessionRead,
    AttendanceTraceRead,
    DailyAttendanceRead,
    LiveBoardRead,
    PaginatedAnomaliesRead,
    PaginatedDailyAttendanceRead,
    PaginatedEmployeeSummaryRead,
    PaginatedUnassignedPunchesRead,
    RecalculateAttendanceRequest,
    RecalculateRangeAccepted,
    RecalculateRangeJobStatusRead,
    RecalculateRangeRequest,
    UnassignedPunchRead,
)

from app.modules.attendance.service import (
    calculate_and_save_daily_attendance,
    list_anomalies_paged,
    list_daily_attendance_paged,
    list_employee_summary_paged,
    list_unassigned_punches,
    list_unassigned_punches_paged,
)
from app.workers.attendance_jobs import enqueue_recalculate_range, get_recalculate_range_status

IST = ZoneInfo("Asia/Kolkata")

router = APIRouter(prefix="/attendance", tags=["attendance"])


def _format_ist_hhmm(iso_str: str | None) -> str | None:
    """Convert a UTC ISO timestamp string to IST HH:MM."""
    if not iso_str:
        return None
    try:
        dt = datetime.fromisoformat(iso_str)
        if dt.tzinfo is None:
            dt = dt.replace(tzinfo=UTC)
        return dt.astimezone(IST).strftime("%H:%M")
    except (ValueError, TypeError):
        return None


@router.get(
    "/daily",
    response_model=list[DailyAttendanceRead],
    summary="List daily attendance records for tenant",
)
async def list_daily_attendance_endpoint(
    session: SessionDep,
    current: Annotated[CurrentUser, Depends(require_permission("attendance.daily.read"))],
    employee_id: Annotated[UUID | None, Query()] = None,
    start_date: Annotated[date | None, Query()] = None,
    end_date: Annotated[date | None, Query()] = None,
    anomalies_only: Annotated[bool, Query()] = False,
) -> list[DailyAttendanceRead]:
    records = await list_attendance_records(
        session=session,
        tenant_id=current.tenant_id,
        employee_id=employee_id,
        start_date=start_date,
        end_date=end_date,
        anomalies_only=anomalies_only,
    )
    if anomalies_only:
        traces_by_record = {}
        shift_map = {}
    else:
        record_ids = [r.id for r in records]
        traces_by_record = await list_traces_by_record_ids(
            session=session,
            tenant_id=current.tenant_id,
            record_ids=record_ids,
        )
        instance_ids = [r.dated_shift_instance_id for r in records if r.dated_shift_instance_id]
        shift_map = await list_shift_instances_for_records(
            session=session,
            tenant_id=current.tenant_id,
            instance_ids=instance_ids,
        )

    def sessions_for_record(record_id: UUID) -> list[AttendanceSessionRead]:
        trace = traces_by_record.get(record_id)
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

    def build_record(r: AttendanceDailyRecord) -> DailyAttendanceRead:
        shift_template_id = shift_code = shift_name = None
        if r.dated_shift_instance_id:
            info = shift_map.get(r.dated_shift_instance_id)
            if info:
                shift_template_id, shift_code, shift_name = info
        return DailyAttendanceRead(
            id=r.id,
            tenant_id=r.tenant_id,
            employee_id=r.employee_id,
            calendar_date=r.calendar_date,
            dated_shift_instance_id=r.dated_shift_instance_id,
            shift_template_id=shift_template_id,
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
            sessions=sessions_for_record(r.id),
        )

    return [build_record(r) for r in records]


@router.get(
    "/daily/paged",
    response_model=PaginatedDailyAttendanceRead,
    summary="List paginated daily attendance records for tenant with KPI counts",
)
async def list_daily_attendance_paged_endpoint(
    session: SessionDep,
    current: Annotated[CurrentUser, Depends(require_permission("attendance.daily.read"))],
    start_date: Annotated[date | None, Query()] = None,
    end_date: Annotated[date | None, Query()] = None,
    branch_id: Annotated[UUID | None, Query()] = None,
    department_id: Annotated[UUID | None, Query()] = None,
    designation_id: Annotated[UUID | None, Query()] = None,
    shift_template_id: Annotated[UUID | None, Query()] = None,
    search: Annotated[str | None, Query()] = None,
    status: Annotated[str | None, Query()] = None,
    exception_only: Annotated[bool, Query()] = False,
    page: Annotated[int, Query(ge=1)] = 1,
    page_size: Annotated[int, Query(ge=1, le=100)] = 25,
) -> PaginatedDailyAttendanceRead:
    if start_date is not None and end_date is not None and end_date < start_date:
        raise ProblemError(
            status=422,
            title="Invalid date range",
            detail="end_date must be greater than or equal to start_date",
        )
    return await list_daily_attendance_paged(
        session=session,
        tenant_id=current.tenant_id,
        start_date=start_date,
        end_date=end_date,
        branch_id=branch_id,
        department_id=department_id,
        designation_id=designation_id,
        shift_template_id=shift_template_id,
        search=search,
        status=status,
        exception_only=exception_only,
        page=page,
        page_size=page_size,
    )


@router.get(
    "/anomalies",
    response_model=PaginatedAnomaliesRead,
    summary="List paginated daily attendance anomalies for tenant",
)
async def list_anomalies_endpoint(
    session: SessionDep,
    current: Annotated[CurrentUser, Depends(require_permission("attendance.daily.read"))],
    start_date: Annotated[date | None, Query()] = None,
    end_date: Annotated[date | None, Query()] = None,
    search: Annotated[str | None, Query()] = None,
    branch_name: Annotated[str | None, Query()] = None,
    department_name: Annotated[str | None, Query()] = None,
    category: Annotated[str, Query()] = "ALL",
    page: Annotated[int, Query(ge=1)] = 1,
    page_size: Annotated[int, Query(ge=1, le=100)] = 25,
) -> PaginatedAnomaliesRead:
    return await list_anomalies_paged(
        session=session,
        tenant_id=current.tenant_id,
        start_date=start_date,
        end_date=end_date,
        search=search,
        branch_name=branch_name,
        department_name=department_name,
        category=category,
        page=page,
        page_size=page_size,
    )


@router.get(
    "/summary",
    response_model=PaginatedEmployeeSummaryRead,
    summary="List paginated per-employee attendance summary for tenant",
)
async def list_employee_summary_endpoint(
    session: SessionDep,
    current: Annotated[CurrentUser, Depends(require_permission("attendance.daily.read"))],
    start_date: Annotated[date, Query()],
    end_date: Annotated[date, Query()],
    branch_id: Annotated[UUID | None, Query()] = None,
    department_id: Annotated[UUID | None, Query()] = None,
    search: Annotated[str | None, Query()] = None,
    employee_status: Annotated[Literal["active", "all", "inactive"], Query()] = "active",
    page: Annotated[int, Query(ge=1)] = 1,
    page_size: Annotated[int, Query(ge=1, le=100)] = 25,
) -> PaginatedEmployeeSummaryRead:
    if end_date < start_date:
        raise ProblemError(
            status=422,
            title="Invalid date range",
            detail="end_date must be greater than or equal to start_date",
        )
    return await list_employee_summary_paged(
        session=session,
        tenant_id=current.tenant_id,
        start_date=start_date,
        end_date=end_date,
        branch_id=branch_id,
        department_id=department_id,
        search=search,
        employee_status=employee_status,
        page=page,
        page_size=page_size,
    )


@router.get(
    "/unassigned-punches/paged",
    response_model=PaginatedUnassignedPunchesRead,
    summary="List paginated active punches not yet claimed by any attendance evaluation",
)
async def list_unassigned_punches_paged_endpoint(
    session: SessionDep,
    current: Annotated[CurrentUser, Depends(require_permission("attendance.daily.read"))],
    start_date: Annotated[date | None, Query()] = None,
    end_date: Annotated[date | None, Query()] = None,
    search: Annotated[str | None, Query()] = None,
    branch_name: Annotated[str | None, Query()] = None,
    department_name: Annotated[str | None, Query()] = None,
    category: Annotated[str, Query()] = "ALL",
    actionable_only: Annotated[bool, Query()] = False,
    page: Annotated[int, Query(ge=1)] = 1,
    page_size: Annotated[int, Query(ge=1, le=100)] = 25,
) -> PaginatedUnassignedPunchesRead:
    today_ist = datetime.now(IST).date()
    if start_date is None:
        start_date = today_ist - timedelta(days=365)
    if end_date is None:
        end_date = today_ist
    if end_date < start_date:
        raise ProblemError(
            status=422,
            title="Invalid date range",
            detail="end_date must be greater than or equal to start_date",
        )
    if (end_date - start_date).days > 365:
        raise ProblemError(
            status=422,
            title="Invalid date range",
            detail="Date range must not exceed 365 days",
        )
    return await list_unassigned_punches_paged(
        session=session,
        tenant_id=current.tenant_id,
        start_date=start_date,
        end_date=end_date,
        search=search,
        branch_name=branch_name,
        department_name=department_name,
        category=category,
        actionable_only=actionable_only,
        page=page,
        page_size=page_size,
    )


@router.get(
    "/unassigned-punches",
    response_model=list[UnassignedPunchRead],
    summary="List active punches not yet claimed by any attendance evaluation",
)
async def list_unassigned_punches_endpoint(
    session: SessionDep,
    current: Annotated[CurrentUser, Depends(require_permission("attendance.daily.read"))],
    start_date: Annotated[date | None, Query()] = None,
    end_date: Annotated[date | None, Query()] = None,
) -> list[UnassignedPunchRead]:
    today_ist = datetime.now(IST).date()
    if start_date is None:
        start_date = today_ist - timedelta(days=365)
    if end_date is None:
        end_date = today_ist
    if end_date < start_date:
        raise ProblemError(
            status=422,
            title="Invalid date range",
            detail="end_date must be greater than or equal to start_date",
        )
    if (end_date - start_date).days > 365:
        raise ProblemError(
            status=422,
            title="Invalid date range",
            detail="Date range must not exceed 365 days",
        )
    return await list_unassigned_punches(
        session=session,
        tenant_id=current.tenant_id,
        start_date=start_date,
        end_date=end_date,
    )


@router.get("/live-board", response_model=LiveBoardRead, summary="Who is in, late, missing, or absent three days")
async def live_board_endpoint(
    session: SessionDep,
    current: Annotated[
        CurrentUser,
        Depends(require_permission("attendance.daily.read", "attendance.rollup.read")),
    ],
    branch_id: Annotated[UUID | None, Query()] = None,
    department_id: Annotated[UUID | None, Query()] = None,
) -> LiveBoardRead:
    return await live_board(
        session,
        current.tenant_id,
        branch_id=branch_id,
        department_id=department_id,
    )


@router.get(
    "/{record_id}/trace",
    response_model=AttendanceTraceRead,
    summary="Get immutable JSON explanation trace for daily record",
)
async def get_trace_endpoint(
    record_id: UUID,
    session: SessionDep,
    current: Annotated[CurrentUser, Depends(require_permission("attendance.trace.read"))],
) -> AttendanceTraceRead:
    trace = await get_trace_by_record_id(
        session=session,
        tenant_id=current.tenant_id,
        record_id=record_id,
    )
    if trace is None:
        raise ProblemError(
            404,
            "Explanation trace not found",
            "No explanation trace found for this attendance record.",
        )
    return AttendanceTraceRead(
        id=trace.id,
        tenant_id=trace.tenant_id,
        attendance_record_id=trace.attendance_record_id,
        employee_id=trace.employee_id,
        calendar_date=trace.calendar_date,
        trace_payload=trace.trace_payload,
        evaluated_at=trace.evaluated_at,
    )


@router.get("/rollup/failures", summary="List attendance evaluations that failed after a punch or cutoff")
async def list_failures(
    session: SessionDep,
    current: Annotated[CurrentUser, Depends(require_permission("attendance.rollup.read"))],
) -> list[dict[str, object]]:
    rows = await list_rollup_failures(session, current.tenant_id)
    return [
        {
            "id": str(row.id),
            "employee_id": str(row.employee_id),
            "calendar_date": row.calendar_date.isoformat(),
            "error_title": row.error_title,
            "error_detail": row.error_detail,
            "created_at": row.created_at.isoformat(),
        }
        for row in rows
    ]


@router.post("/rollup/cutoff", summary="Evaluate dated shifts whose post-window has closed")
async def run_cutoff(
    session: SessionDep,
    current: Annotated[CurrentUser, Depends(require_permission("attendance.daily.recalculate"))],
) -> dict[str, int]:
    evaluated = await run_cutoff_rollup(session, current.tenant_id, datetime.now(UTC))
    return {"evaluated": evaluated}


@router.post(
    "/recalculate",
    response_model=DailyAttendanceRead,
    summary="Trigger attendance recalculation for an employee and date",
)
async def recalculate_attendance_endpoint(
    body: RecalculateAttendanceRequest,
    session: SessionDep,
    current: Annotated[CurrentUser, Depends(require_permission("attendance.daily.recalculate"))],
) -> DailyAttendanceRead:
    record, _ = await calculate_and_save_daily_attendance(
        session=session,
        tenant_id=current.tenant_id,
        employee_id=body.employee_id,
        calendar_date=body.calendar_date,
    )
    return DailyAttendanceRead(
        id=record.id,
        tenant_id=record.tenant_id,
        employee_id=record.employee_id,
        calendar_date=record.calendar_date,
        dated_shift_instance_id=record.dated_shift_instance_id,
        status=record.status,
        worked_duration_minutes=record.worked_duration_minutes,
        scheduled_duration_minutes=record.scheduled_duration_minutes,
        worked_ratio=float(record.worked_ratio),
        late_minutes=record.late_minutes,
        early_departure_minutes=record.early_departure_minutes,
        overtime_minutes=record.overtime_minutes,
        is_single_punch=record.is_single_punch,
        anomaly_code=record.anomaly_code,
        created_at=record.created_at,
        updated_at=record.updated_at,
    )


@router.post(
    "/recalculate-range",
    status_code=202,
    response_model=RecalculateRangeAccepted,
    summary="Queue attendance recalculation for a date range",
)
async def recalculate_attendance_range_endpoint(
    body: RecalculateRangeRequest,
    current: Annotated[CurrentUser, Depends(require_permission("attendance.daily.recalculate"))],
) -> RecalculateRangeAccepted:
    job_id = enqueue_recalculate_range(
        tenant_id=current.tenant_id,
        start_date=body.start_date,
        end_date=body.end_date,
        employee_ids=body.employee_ids,
        branch_ids=body.branch_ids,
        department_ids=body.department_ids,
        designation_ids=body.designation_ids,
    )
    return RecalculateRangeAccepted(
        job_id=job_id,
        status="queued",
        start_date=body.start_date,
        end_date=body.end_date,
    )


@router.get(
    "/recalculate-range/{job_id}",
    response_model=RecalculateRangeJobStatusRead,
    summary="Check status of a queued attendance recalculation job",
)
async def get_recalculate_range_status_endpoint(
    job_id: str,
    current: Annotated[
        CurrentUser,
        Depends(require_permission("attendance.daily.recalculate", "attendance.daily.read")),
    ],
) -> RecalculateRangeJobStatusRead:
    _ = current
    state, evaluated, errors, error = get_recalculate_range_status(job_id)
    return RecalculateRangeJobStatusRead(
        job_id=job_id,
        status=state,
        evaluated=evaluated,
        errors=errors,
        error=error,
    )
