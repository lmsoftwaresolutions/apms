"""Queue a muster file so the HTTP request returns before the file is built.

The same tenant, month, format, template, and filters share one job. A ready
file is downloaded again until attendance, leave, roster, or holiday rows
for that month change, or the caller asks to refresh. A job that is already
queued is not sent to the worker a second time.
"""

import calendar
import io
from collections.abc import AsyncIterator
from datetime import UTC, date, datetime
from typing import Any
from uuid import UUID, uuid4

from sqlalchemy import func, select
from sqlalchemy.exc import IntegrityError
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.errors import ProblemError
from app.models.muster_export import MusterExportJob
from app.modules.muster.export.service import MEDIA_TYPES, VALID_FORMATS, VALID_TEMPLATES, export_muster_file

PENDING_KEY = "muster_export_job_id"


def muster_request_key(
    year: int,
    month: int,
    export_format: str,
    template: str,
    department_id: UUID | None,
    branch_id: UUID | None,
) -> str:
    department = "" if department_id is None else str(department_id)
    branch = "" if branch_id is None else str(branch_id)
    return f"muster:{year}:{month}:{export_format}:{template}:{branch}:{department}"


def remember_muster_export(session: Any, job_id: UUID) -> None:
    info: dict[str, Any] = session.info
    info[PENDING_KEY] = str(job_id)


def take_muster_export(session: Any) -> str | None:
    info: dict[str, Any] = session.info
    raw = info.pop(PENDING_KEY, None)
    if isinstance(raw, str) and raw:
        return raw
    return None


def should_rebuild_export(status: str, has_content: bool, *, refresh: bool, inputs_changed: bool) -> bool:
    """A queued build is left running. A ready file is rebuilt when inputs moved or refresh is set."""
    if status == "queued":
        return False
    if status == "ready" and has_content and not refresh and not inputs_changed:
        return False
    return True


async def queue_muster_export(
    session: AsyncSession,
    tenant_id: UUID,
    year: int,
    month: int,
    export_format: str,
    template: str,
    department_id: UUID | None,
    branch_id: UUID | None,
    *,
    refresh: bool = False,
) -> MusterExportJob:
    fmt = export_format.lower()
    tpl = template.lower()
    if fmt not in VALID_FORMATS:
        raise ProblemError(422, "Invalid format", f"Supported formats: xlsx, csv, pdf. Got: {export_format}")
    if tpl not in VALID_TEMPLATES:
        raise ProblemError(
            422,
            "Invalid template",
            f"Supported templates: standard, form_25, form_ii, form_t. Got: {template}",
        )
    key = muster_request_key(year, month, fmt, tpl, department_id, branch_id)
    existing = await _find(session, tenant_id, key)
    if existing is not None:
        return await _reuse_or_requeue(session, existing, refresh=refresh)

    now = datetime.now(UTC)
    job = MusterExportJob(
        id=uuid4(),
        tenant_id=tenant_id,
        request_key=key,
        calendar_year=year,
        calendar_month=month,
        export_format=fmt,
        template=tpl,
        department_id=department_id,
        branch_id=branch_id,
        status="queued",
        filename=f"muster_roll_{year}_{month:02d}_{tpl}.{fmt}",
        media_type=MEDIA_TYPES[fmt],
        content=None,
        error_detail=None,
        created_at=now,
        updated_at=now,
    )
    try:
        async with session.begin_nested():
            session.add(job)
            await session.flush()
    except IntegrityError:
        raced = await _find(session, tenant_id, key)
        if raced is None:
            raise
        return await _reuse_or_requeue(session, raced, refresh=refresh)
    remember_muster_export(session, job.id)
    return job


async def get_muster_export(session: AsyncSession, tenant_id: UUID, job_id: UUID) -> MusterExportJob:
    job = await session.get(MusterExportJob, job_id)
    if job is None or job.tenant_id != tenant_id:
        raise ProblemError(404, "Export not found", "That muster export does not exist.")
    return job


async def build_muster_export(session: AsyncSession, job_id: UUID) -> str:
    """Build one queued file. A ready file is left as it is."""
    job = await session.get(MusterExportJob, job_id, with_for_update=True)
    if job is None:
        return "missing"
    if job.status == "ready" and job.content:
        return "ready"
    try:
        async with session.begin_nested():
            content, media_type, filename = await export_muster_file(
                session=session,
                tenant_id=job.tenant_id,
                year=job.calendar_year,
                month=job.calendar_month,
                export_format=job.export_format,
                department_id=job.department_id,
                template=job.template,
                branch_id=job.branch_id,
            )
            job.content = await _as_bytes(content)
            job.media_type = media_type
            job.filename = filename
            job.status = "ready"
            job.error_detail = None
            job.updated_at = datetime.now(UTC)
        return "ready"
    except Exception as exc:
        detail = exc.detail if isinstance(exc, ProblemError) else str(exc)
        job.status = "failed"
        job.error_detail = detail[:2000]
        job.updated_at = datetime.now(UTC)
        return "failed"


async def _reuse_or_requeue(session: AsyncSession, existing: MusterExportJob, *, refresh: bool) -> MusterExportJob:
    changed = False
    if existing.status == "ready" and existing.content and not refresh:
        changed = await muster_inputs_changed_since(session, existing)
    if not should_rebuild_export(
        existing.status,
        bool(existing.content),
        refresh=refresh,
        inputs_changed=changed,
    ):
        return existing
    existing.status = "queued"
    existing.content = None
    existing.error_detail = None
    existing.updated_at = datetime.now(UTC)
    remember_muster_export(session, existing.id)
    return existing


async def muster_inputs_changed_since(session: AsyncSession, job: MusterExportJob) -> bool:
    """True when a stored file is older than the rows the muster reads."""
    from app.models.attendance import AttendanceDailyRecord
    from app.models.employee import Employee
    from app.models.leave import Holiday, LeaveRequest, LeaveTransaction
    from app.models.roster import DatedShiftInstance

    start = date(job.calendar_year, job.calendar_month, 1)
    end = date(job.calendar_year, job.calendar_month, calendar.monthrange(job.calendar_year, job.calendar_month)[1])
    ready_at = job.updated_at
    scope = select(Employee.id).where(Employee.tenant_id == job.tenant_id, Employee.is_active.is_(True))
    if job.department_id is not None:
        scope = scope.where(Employee.department_id == job.department_id)
    if job.branch_id is not None:
        scope = scope.where(Employee.branch_id == job.branch_id)

    holiday_match = [
        Holiday.tenant_id == job.tenant_id,
        Holiday.calendar_date >= start,
        Holiday.calendar_date <= end,
    ]
    if job.branch_id is not None:
        holiday_match.append(Holiday.branch_id == job.branch_id)
    checks = (
        select(func.max(AttendanceDailyRecord.updated_at)).where(
            AttendanceDailyRecord.tenant_id == job.tenant_id,
            AttendanceDailyRecord.employee_id.in_(scope),
            AttendanceDailyRecord.calendar_date >= start,
            AttendanceDailyRecord.calendar_date <= end,
        ),
        select(func.max(LeaveRequest.updated_at)).where(
            LeaveRequest.tenant_id == job.tenant_id,
            LeaveRequest.employee_id.in_(scope),
            LeaveRequest.end_date >= start,
            LeaveRequest.start_date <= end,
        ),
        select(func.max(LeaveTransaction.created_at)).where(
            LeaveTransaction.tenant_id == job.tenant_id,
            LeaveTransaction.employee_id.in_(scope),
            LeaveTransaction.calendar_date >= start,
            LeaveTransaction.calendar_date <= end,
        ),
        select(func.max(DatedShiftInstance.updated_at)).where(
            DatedShiftInstance.tenant_id == job.tenant_id,
            DatedShiftInstance.employee_id.in_(scope),
            DatedShiftInstance.calendar_date >= start,
            DatedShiftInstance.calendar_date <= end,
        ),
        select(func.max(Holiday.updated_at)).where(*holiday_match),
    )
    for stmt in checks:
        newest = await session.scalar(stmt)
        if newest is not None and newest > ready_at:
            return True
    return False


async def _find(session: AsyncSession, tenant_id: UUID, request_key: str) -> MusterExportJob | None:
    stmt = select(MusterExportJob).where(
        MusterExportJob.tenant_id == tenant_id,
        MusterExportJob.request_key == request_key,
    )
    return await session.scalar(stmt)


async def _as_bytes(content: AsyncIterator[str] | io.BytesIO) -> bytes:
    if isinstance(content, io.BytesIO):
        return content.getvalue()
    parts: list[bytes] = []
    async for chunk in content:
        parts.append(chunk.encode("utf-8"))
    return b"".join(parts)
