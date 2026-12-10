from datetime import date
from typing import Annotated
from uuid import UUID

from fastapi import APIRouter, Depends, Query

from app.api.deps import CurrentUser, SessionDep, require_permission
from app.core.errors import ProblemError
from app.models.overtime import OvertimeRecord
from app.modules.attendance.repository import list_attendance_durations
from app.modules.employees.repository import get_employee_by_user_id, list_employee_labels
from app.modules.overtime.repository import (
    get_overtime_record,
    get_quarterly_approved_ot_minutes,
    list_overtime_records,
)
from app.modules.overtime.schemas import (
    OvertimeApproveRequest,
    OvertimeConvertCompOffRequest,
    OvertimeRecordOut,
    OvertimeRejectRequest,
)
from app.modules.overtime.service import (
    approve_overtime,
    convert_to_compoff,
    reject_overtime,
)

router = APIRouter(prefix="/attendance/overtime", tags=["overtime"])

_REVIEW_CODES = ("overtime_record:update", "overtime.record.update")


async def _with_context(
    session: SessionDep,
    tenant_id: UUID,
    rows: list[OvertimeRecord],
) -> list[OvertimeRecordOut]:
    labels = await list_employee_labels(session, tenant_id, [row.employee_id for row in rows])
    durations = await list_attendance_durations(
        session, tenant_id, [row.attendance_record_id for row in rows]
    )
    outs: list[OvertimeRecordOut] = []
    for row in rows:
        out = OvertimeRecordOut.model_validate(row)
        code, name = labels.get(row.employee_id, ("", ""))
        out.employee_code = code
        out.employee_name = name
        duration = durations.get(row.attendance_record_id)
        if duration is not None:
            out.worked_minutes, out.scheduled_minutes = duration
        outs.append(out)
    return outs


async def _readable_employee_id(
    session: SessionDep,
    current: CurrentUser,
    requested: UUID | None,
) -> UUID | None:
    if any(code in current.permissions for code in _REVIEW_CODES):
        return requested
    own = await get_employee_by_user_id(session, current.tenant_id, current.user.id)
    if own is None:
        raise ProblemError(404, "Employee profile missing", "This sign-in is not linked to an employee.")
    if requested is not None and requested != own.id:
        raise ProblemError(403, "Forbidden", "You can read only your own overtime.")
    return own.id


@router.get("/pending", response_model=list[OvertimeRecordOut])
async def list_pending_overtime(
    session: SessionDep,
    current: Annotated[
        CurrentUser,
        Depends(require_permission("overtime_record:read", "overtime.record.read")),
    ],
    employee_id: Annotated[UUID | None, Query()] = None,
    start_date: Annotated[date | None, Query()] = None,
    end_date: Annotated[date | None, Query()] = None,
) -> list[OvertimeRecordOut]:
    employee_id = await _readable_employee_id(session, current, employee_id)
    rows = await list_overtime_records(
        session,
        current.tenant_id,
        employee_id=employee_id,
        status="UNREVIEWED",
        start_date=start_date,
        end_date=end_date,
    )
    return await _with_context(session, current.tenant_id, rows)


@router.get("", response_model=list[OvertimeRecordOut])
@router.get("/", response_model=list[OvertimeRecordOut], include_in_schema=False)
async def list_all_overtime(
    session: SessionDep,
    current: Annotated[
        CurrentUser,
        Depends(require_permission("overtime_record:read", "overtime.record.read")),
    ],
    employee_id: Annotated[UUID | None, Query()] = None,
    status_filter: Annotated[str | None, Query(alias="status")] = None,
    start_date: Annotated[date | None, Query()] = None,
    end_date: Annotated[date | None, Query()] = None,
) -> list[OvertimeRecordOut]:
    employee_id = await _readable_employee_id(session, current, employee_id)
    rows = await list_overtime_records(
        session,
        current.tenant_id,
        employee_id=employee_id,
        status=status_filter,
        start_date=start_date,
        end_date=end_date,
    )
    return await _with_context(session, current.tenant_id, rows)


@router.get("/{overtime_id}", response_model=OvertimeRecordOut)
async def get_overtime_detail(
    overtime_id: UUID,
    session: SessionDep,
    current: Annotated[
        CurrentUser,
        Depends(require_permission("overtime_record:read", "overtime.record.read")),
    ],
) -> OvertimeRecordOut:
    rec = await get_overtime_record(session, current.tenant_id, overtime_id)
    if rec is None:
        raise ProblemError(404, "Overtime record not found", "Overtime record not found in this tenant.")
    if not any(code in current.permissions for code in _REVIEW_CODES):
        own = await get_employee_by_user_id(session, current.tenant_id, current.user.id)
        if own is None or rec.employee_id != own.id:
            raise ProblemError(404, "Overtime record not found", "Overtime record not found in this tenant.")

    quarter = (rec.overtime_date.month - 1) // 3 + 1
    used_mins = await get_quarterly_approved_ot_minutes(
        session, current.tenant_id, rec.employee_id, rec.overtime_date.year, quarter
    )
    from app.modules.overtime.service import _policy_for_day

    policy = await _policy_for_day(session, current.tenant_id, rec.employee_id, rec.overtime_date)
    cap_mins = getattr(policy, "quarterly_ot_cap_minutes", None) if policy is not None else None
    daily_cap = getattr(policy, "max_ot_minutes_per_day", None) if policy is not None else None

    out = (await _with_context(session, current.tenant_id, [rec]))[0]
    out.quarterly_ot_minutes_used = used_mins
    out.quarterly_ot_cap_minutes = cap_mins
    out.max_ot_minutes_per_day = daily_cap
    out.comp_off_minutes_per_day = (
        getattr(policy, "comp_off_minutes_per_day", None) if policy is not None else None
    )
    return out


@router.post("/{overtime_id}/approve", response_model=OvertimeRecordOut)
async def approve_overtime_endpoint(
    overtime_id: UUID,
    payload: OvertimeApproveRequest,
    session: SessionDep,
    current: Annotated[
        CurrentUser,
        Depends(require_permission("overtime_record:update", "overtime.record.update")),
    ],
) -> OvertimeRecordOut:
    rec = await approve_overtime(
        session,
        current.tenant_id,
        overtime_id,
        approved_minutes=payload.approved_minutes,
        supervisor_id=current.user.id,
        decision_reason=payload.decision_reason,
    )
    return (await _with_context(session, current.tenant_id, [rec]))[0]


@router.post("/{overtime_id}/convert-compoff", response_model=OvertimeRecordOut)
async def convert_compoff_endpoint(
    overtime_id: UUID,
    payload: OvertimeConvertCompOffRequest,
    session: SessionDep,
    current: Annotated[
        CurrentUser,
        Depends(require_permission("overtime_record:update", "overtime.record.update")),
    ],
) -> OvertimeRecordOut:
    rec = await convert_to_compoff(
        session,
        current.tenant_id,
        overtime_id,
        supervisor_id=current.user.id,
        decision_reason=payload.decision_reason,
    )
    return (await _with_context(session, current.tenant_id, [rec]))[0]


@router.post("/{overtime_id}/reject", response_model=OvertimeRecordOut)
async def reject_overtime_endpoint(
    overtime_id: UUID,
    payload: OvertimeRejectRequest,
    session: SessionDep,
    current: Annotated[
        CurrentUser,
        Depends(require_permission("overtime_record:update", "overtime.record.update")),
    ],
) -> OvertimeRecordOut:
    rec = await reject_overtime(
        session,
        current.tenant_id,
        overtime_id,
        supervisor_id=current.user.id,
        decision_reason=payload.decision_reason,
    )
    return (await _with_context(session, current.tenant_id, [rec]))[0]
