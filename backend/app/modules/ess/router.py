from datetime import UTC, date, datetime, time
import math
from typing import Annotated
from uuid import UUID
from zoneinfo import ZoneInfo

from fastapi import APIRouter, Depends, Query
from sqlalchemy.ext.asyncio import AsyncSession
from pydantic import BaseModel, ConfigDict, Field, model_validator

from app.api.deps import CurrentUser, SessionDep, require_permission
from app.core.errors import ProblemError
from app.modules.attendance.cutoff import ist_today
from app.modules.attendance.repository import (
    find_attendance_record,
    get_trace_by_record_id,
    list_attendance_records,
)
from app.modules.branches import repository as branch_repo
from app.modules.branches.geofence import geofence_applies
from app.modules.departments import repository as dept_repo
from app.modules.designations import repository as desig_repo
from app.models.employee import Employee
from app.modules.employees import repository as emp_repo
from app.modules.employees.service import employee_to_out
from app.modules.leave.repository import list_holidays
from app.modules.overtime.repository import list_overtime_records
from app.modules.overtime.schemas import OvertimeRecordOut
from app.modules.privacy.repository import list_consent_events
from app.modules.punches.repository import list_punch_events
from app.models.iam import Tenant
from app.modules.punches.service import process_and_ingest_punches
from app.modules.roster.repository import list_dated_shift_instances
from app.modules.work_modes.repository import list_approved_work_modes, list_open_work_modes_for_date
from app.modules.work_modes.schemas import WorkModeApply, WorkModeOut
from app.modules.work_modes.service import (
    apply_work_mode,
    cancel_work_mode_request,
    get_wfh_quota_summary,
    list_requests,
    work_mode_coverage,
)

router = APIRouter(prefix="/ess", tags=["ess"])


async def _own_employee(
    session: AsyncSession, current: CurrentUser, *, require_active: bool = False
) -> Employee:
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
        session,
        current.tenant_id,
        employee_id=emp.id,
        start_date=day,
        end_date=day,
        published_only=True,
    )
    today_shift = shifts[0] if shifts else None
    trace = None
    if record is not None:
        trace_row = await get_trace_by_record_id(session, current.tenant_id, record.id)
        trace = trace_row.trace_payload if trace_row is not None else None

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
        "trace": trace.trace_payload if trace is not None else None,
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
    published_dates = {
        inst.calendar_date
        for inst in await list_dated_shift_instances(
            session,
            current.tenant_id,
            employee_id=emp.id,
            start_date=start_date,
            end_date=end_date,
            published_only=True,
        )
    }
    return [
        {
            "calendar_date": row.calendar_date.isoformat(),
            "status": row.status,
            "worked_duration_minutes": row.worked_duration_minutes,
            "overtime_minutes": row.overtime_minutes,
            "anomaly_code": row.anomaly_code,
        }
        for row in records
        if row.calendar_date in published_dates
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
        published_only=True,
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


@router.get("/work-modes/quota")
async def ess_work_mode_quota(
    session: SessionDep,
    current: Annotated[CurrentUser, Depends(require_permission("work_mode.request.read"))],
    calendar_date: date | None = None,
) -> dict[str, object]:
    emp = await _own_employee(session, current)
    day = calendar_date or ist_today(datetime.now(UTC))
    return await get_wfh_quota_summary(session, current.tenant_id, emp.id, day)


@router.delete("/work-modes/{request_id}", status_code=204)
async def ess_cancel_work_mode(
    request_id: UUID,
    session: SessionDep,
    current: Annotated[CurrentUser, Depends(require_permission("work_mode.request.create"))],
) -> None:
    emp = await _own_employee(session, current, require_active=True)
    await cancel_work_mode_request(session, current.tenant_id, emp.id, request_id)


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


def _haversine_distance_m(lat1: float, lon1: float, lat2: float, lon2: float) -> float:
    earth_radius_m = 6_371_000.0
    phi1 = math.radians(lat1)
    phi2 = math.radians(lat2)
    d_phi = math.radians(lat2 - lat1)
    d_lam = math.radians(lon2 - lon1)
    a = math.sin(d_phi / 2.0) ** 2 + math.cos(phi1) * math.cos(phi2) * math.sin(d_lam / 2.0) ** 2
    return 2.0 * earth_radius_m * math.atan2(math.sqrt(a), math.sqrt(1.0 - a))


class MobilePunchRequest(BaseModel):
    punch_direction: str = Field(default="IN", pattern=r"^(IN|OUT)$")
    latitude: float = Field(ge=-90.0, le=90.0)
    longitude: float = Field(ge=-180.0, le=180.0)
    accuracy_m: float | None = Field(default=None, ge=0.0)


class WfhPunchRequest(BaseModel):
    punch_direction: str = Field(default="IN", pattern=r"^(IN|OUT)$")
    latitude: float | None = Field(default=None, ge=-90.0, le=90.0)
    longitude: float | None = Field(default=None, ge=-180.0, le=180.0)
    accuracy_m: float | None = Field(default=None, ge=0.0)

    @model_validator(mode="after")
    def validate_coordinate_pair(self) -> "WfhPunchRequest":
        if (self.latitude is None) != (self.longitude is None):
            raise ValueError("Provide both latitude and longitude, or neither.")
        return self


class FacePunchRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")

    punch_direction: str = Field(default="IN", pattern=r"^(IN|OUT)$")
    latitude: float = Field(ge=-90.0, le=90.0)
    longitude: float = Field(ge=-180.0, le=180.0)
    accuracy_m: float | None = Field(default=None, ge=0.0)
    match_outcome: str = Field(pattern=r"^(MATCHED|UNMATCHED)$")
    biometric_method: str = Field(default="FACE", pattern=r"^(FACE|FINGERPRINT)$")


def _require_inside_geofence(branch: object | None, latitude: float, longitude: float) -> tuple[float, int]:
    """Accept a mobile punch only when the server's own distance is inside the saved radius."""
    latitude_value = getattr(branch, "geofence_latitude", None)
    longitude_value = getattr(branch, "geofence_longitude", None)
    radius_m = getattr(branch, "geofence_radius_m", None)
    if latitude_value is None or longitude_value is None or radius_m is None:
        raise ProblemError(
            422,
            "Geofence is not configured",
            "This branch has no geofence coordinates and radius. A mobile punch cannot be recorded.",
        )
    distance_m = round(
        _haversine_distance_m(latitude, longitude, float(latitude_value), float(longitude_value)),
        2,
    )
    if distance_m > radius_m:
        raise ProblemError(
            422,
            "Outside the branch geofence",
            f"This punch is {distance_m} m from the branch. The allowed radius is {radius_m} m.",
        )
    return distance_m, int(radius_m)


def _geofence_for_punch(
    branch: object | None,
    employee: object,
    latitude: float,
    longitude: float,
) -> tuple[float | None, int | None, bool]:
    """Return distance, radius, and whether this employee must be inside the fence."""
    if branch is None or not geofence_applies(branch, employee):
        return None, None, False
    distance_m, radius_m = _require_inside_geofence(branch, latitude, longitude)
    return distance_m, radius_m, True


@router.get("/mobile-punch/context")
async def ess_mobile_punch_context(
    session: SessionDep,
    current: Annotated[CurrentUser, Depends(require_permission("ess.calendar.read"))],
) -> dict[str, object]:
    emp = await _own_employee(session, current)
    branch = (
        await branch_repo.get_branch_by_id(session, current.tenant_id, emp.branch_id)
        if emp.branch_id is not None
        else None
    )
    day = ist_today(datetime.now(UTC))
    ist = ZoneInfo("Asia/Kolkata")
    start = datetime.combine(day, time.min, tzinfo=ist).astimezone(UTC)
    end = datetime.combine(day, time.max, tzinfo=ist).astimezone(UTC)
    punches = await list_punch_events(
        session, current.tenant_id, employee_id=emp.id, start_time=start, end_time=end
    )
    tenant = await session.get(Tenant, current.tenant_id)
    face_enabled = bool(tenant.android_face_terminal_enabled) if tenant is not None else False
    wfh_summary = await get_wfh_quota_summary(session, current.tenant_id, emp.id, day)
    return {
        "employee_id": str(emp.id),
        "employee_code": emp.employee_code,
        "full_name": emp.full_name,
        "branch": None
        if branch is None
        else {
            "id": str(branch.id),
            "name": branch.name,
            "code": branch.code,
            "geofence_latitude": branch.geofence_latitude,
            "geofence_longitude": branch.geofence_longitude,
            "geofence_radius_m": branch.geofence_radius_m,
            "geofence_applies": geofence_applies(branch, emp),
        },
        "android_face_terminal_enabled": face_enabled,
        "wfh": wfh_summary,
        "today_punches": [
            {
                "id": str(p.id),
                "punch_time": p.punch_time.isoformat(),
                "punch_direction": p.punch_direction,
                "source": p.source,
                "status": p.status,
                "location_meta": p.location_meta,
            }
            for p in punches
        ],
    }


@router.post("/mobile-punch")
async def ess_mobile_punch(
    payload: MobilePunchRequest,
    session: SessionDep,
    current: Annotated[CurrentUser, Depends(require_permission("ess.calendar.read"))],
) -> dict[str, object]:
    emp = await _own_employee(session, current, require_active=True)
    branch = (
        await branch_repo.get_branch_by_id(session, current.tenant_id, emp.branch_id)
        if emp.branch_id is not None
        else None
    )

    distance_m, branch_radius_m, fence_applied = _geofence_for_punch(
        branch, emp, payload.latitude, payload.longitude
    )

    punch_time = datetime.now(UTC)
    raw_payload = {
        "employee_code": emp.employee_code,
        "punch_time": punch_time.isoformat(),
        "punch_direction": payload.punch_direction,
        "latitude": payload.latitude,
        "longitude": payload.longitude,
        "accuracy_m": payload.accuracy_m,
        "distance_m": distance_m,
        "geofence_verified": fence_applied,
        "geofence_applied": fence_applied,
        "branch_id": str(branch.id) if branch else None,
        "branch_radius_m": branch_radius_m,
    }
    ingest_res = await process_and_ingest_punches(
        session=session,
        tenant_id=current.tenant_id,
        source="MOBILE_GEO",
        raw_payload=raw_payload,
        device_identifier="ess_mobile_web",
    )
    return {
        "punch_time": punch_time.isoformat(),
        "punch_direction": payload.punch_direction,
        "distance_m": distance_m,
        "branch_radius_m": branch_radius_m,
        "geofence_verified": fence_applied,
        "geofence_applied": fence_applied,
        "ingest": ingest_res.model_dump(mode="json"),
    }


@router.post("/wfh-punch")
async def ess_wfh_punch(
    payload: WfhPunchRequest,
    session: SessionDep,
    current: Annotated[CurrentUser, Depends(require_permission("ess.calendar.read"))],
) -> dict[str, object]:
    """Explicit remote WFH check-in / check-out, separate from geofenced office punches."""
    emp = await _own_employee(session, current, require_active=True)
    day = ist_today(datetime.now(UTC))
    wfh_summary = await get_wfh_quota_summary(session, current.tenant_id, emp.id, day)

    approved_today = await list_approved_work_modes(session, current.tenant_id, emp.id, day)
    today_mode, _today_target = work_mode_coverage(approved_today)
    bypass_reason = "APPROVED_WORK_MODE"

    if today_mode == "ON_DUTY":
        pass
    elif not wfh_summary["allow_wfh"]:
        raise ProblemError(
            422,
            "Work From Home disabled",
            "Work From Home is disabled for your policy/department/role.",
        )

    if (
        today_mode != "ON_DUTY"
        and wfh_summary["require_location"]
        and (payload.latitude is None or payload.longitude is None)
    ):
        raise ProblemError(
            422,
            "Location required for WFH check-in",
            "Your policy requires sharing your location when checking in or out from home.",
        )

    if today_mode not in {"WFH", "ON_DUTY"}:
        open_today = await list_open_work_modes_for_date(session, current.tenant_id, emp.id, day)
        if any(row.status == "PENDING" for row in open_today):
            raise ProblemError(
                422,
                "WFH request pending approval",
                "Your WFH request for today is already pending manager approval.",
            )
        if not wfh_summary["can_auto_wfh_check_in"]:
            raise ProblemError(
                422,
                "WFH approval required",
                "No approved WFH request exists for today and your auto-approval quota is unavailable. Submit a WFH request for manager approval.",
            )
        created = await apply_work_mode(
            session,
            current.tenant_id,
            emp.id,
            WorkModeApply(
                work_mode="WFH",
                calendar_date=day,
                session_target="FULL",
                reason="Auto-approved from remote WFH check-in",
            ),
        )
        if created.status != "APPROVED":
            raise ProblemError(
                422,
                "WFH approval required",
                "Your WFH request was submitted as PENDING and requires manager approval before checking in.",
            )
        today_mode = "WFH"
        bypass_reason = "AUTO_WFH_QUOTA"

    branch = (
        await branch_repo.get_branch_by_id(session, current.tenant_id, emp.branch_id)
        if emp.branch_id is not None
        else None
    )
    distance_m: float | None = None
    if (
        payload.latitude is not None
        and payload.longitude is not None
        and branch is not None
        and branch.geofence_latitude is not None
        and branch.geofence_longitude is not None
    ):
        distance_m = round(
            _haversine_distance_m(
                payload.latitude,
                payload.longitude,
                float(branch.geofence_latitude),
                float(branch.geofence_longitude),
            ),
            2,
        )

    punch_time = datetime.now(UTC)
    raw_payload: dict[str, object] = {
        "employee_code": emp.employee_code,
        "punch_time": punch_time.isoformat(),
        "punch_direction": payload.punch_direction,
        "latitude": payload.latitude,
        "longitude": payload.longitude,
        "accuracy_m": payload.accuracy_m,
        "distance_m": distance_m,
        "geofence_verified": False,
        "geofence_applied": False,
        "work_mode": today_mode,
        "geofence_bypass_reason": bypass_reason,
        "branch_id": str(branch.id) if branch else None,
        "branch_radius_m": branch.geofence_radius_m if branch else None,
    }
    ingest_res = await process_and_ingest_punches(
        session=session,
        tenant_id=current.tenant_id,
        source="MOBILE_GEO",
        raw_payload=raw_payload,
        device_identifier="ess_mobile_wfh",
    )
    return {
        "punch_time": punch_time.isoformat(),
        "punch_direction": payload.punch_direction,
        "work_mode": today_mode,
        "geofence_bypass_reason": bypass_reason,
        "distance_m": distance_m,
        "ingest": ingest_res.model_dump(mode="json"),
    }


@router.post("/face-punch")
async def ess_face_punch(
    payload: FacePunchRequest,
    session: SessionDep,
    current: Annotated[CurrentUser, Depends(require_permission("ess.calendar.read"))],
) -> dict[str, object]:
    """Record one punch after the phone has matched a face (Q28, BR-BIO-02).

    The request carries geo and the match outcome. Enrollment and the template
    stay on the phone. A disabled source writes nothing.
    """
    if payload.match_outcome != "MATCHED":
        kind = "Fingerprint" if payload.biometric_method == "FINGERPRINT" else "Face"
        raise ProblemError(
            422,
            f"{kind} was not recognized",
            "Only a match on the phone can record a punch. The template stays on the phone. Nothing was recorded.",
        )
    tenant = await session.get(Tenant, current.tenant_id)
    if tenant is None or not tenant.android_face_terminal_enabled:
        raise ProblemError(
            403,
            "Face terminal is off",
            "This company has turned off the Android face terminal. Nothing was recorded.",
        )
    emp = await _own_employee(session, current, require_active=True)
    branch = (
        await branch_repo.get_branch_by_id(session, current.tenant_id, emp.branch_id)
        if emp.branch_id is not None
        else None
    )
    distance_m, branch_radius_m, fence_applied = _geofence_for_punch(
        branch, emp, payload.latitude, payload.longitude
    )
    punch_time = datetime.now(UTC)
    raw_payload = {
        "employee_code": emp.employee_code,
        "punch_time": punch_time.isoformat(),
        "punch_direction": payload.punch_direction,
        "latitude": payload.latitude,
        "longitude": payload.longitude,
        "accuracy_m": payload.accuracy_m,
        "match_outcome": "MATCHED",
        "biometric_method": payload.biometric_method,
        "distance_m": distance_m,
        "geofence_verified": fence_applied,
        "geofence_applied": fence_applied,
        "branch_id": str(branch.id) if branch else None,
        "branch_radius_m": branch_radius_m,
    }
    ingest_res = await process_and_ingest_punches(
        session=session,
        tenant_id=current.tenant_id,
        source="ANDROID_FACE_GEO",
        raw_payload=raw_payload,
        device_identifier="android_face_terminal",
    )
    return {
        "punch_time": punch_time.isoformat(),
        "punch_direction": payload.punch_direction,
        "match_outcome": "MATCHED",
        "biometric_method": payload.biometric_method,
        "distance_m": distance_m,
        "branch_radius_m": branch_radius_m,
        "geofence_verified": fence_applied,
        "geofence_applied": fence_applied,
        "ingest": ingest_res.model_dump(mode="json"),
    }


