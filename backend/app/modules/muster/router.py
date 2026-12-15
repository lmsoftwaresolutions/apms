import calendar
import io
from datetime import date
from typing import Annotated, Literal
from uuid import UUID

from fastapi import APIRouter, Depends, Query
from fastapi.responses import StreamingResponse
from pydantic import BaseModel

from app.api.deps import CurrentUser, SessionDep, require_permission
from app.modules.muster.export.queue import get_muster_export, queue_muster_export
from app.modules.muster.service import export_muster, fetch_muster
from app.workers.muster_export_jobs import read_ready_export


class MusterExportAccepted(BaseModel):
    job_id: UUID
    status: str
    filename: str
    error_detail: str | None = None

router = APIRouter(prefix="/muster", tags=["muster"])


@router.get("")
async def muster(
    session: SessionDep,
    current: Annotated[CurrentUser, Depends(require_permission("muster.export.read"))],
    start_date: Annotated[date, Query()],
    end_date: Annotated[date, Query()],
    branch_id: Annotated[UUID | None, Query()] = None,
    department_id: Annotated[UUID | None, Query()] = None,
) -> list[dict[str, object]]:
    return await export_muster(
        session,
        current.tenant_id,
        start_date,
        end_date,
        branch_id,
        department_id=department_id,
    )


@router.get("/lines")
async def muster_lines(
    session: SessionDep,
    current: Annotated[CurrentUser, Depends(require_permission("muster.export.read"))],
    start_date: Annotated[date | None, Query()] = None,
    end_date: Annotated[date | None, Query()] = None,
    branch_id: Annotated[UUID | None, Query()] = None,
    year: Annotated[int | None, Query(ge=1900, le=2100)] = None,
    month: Annotated[int | None, Query(ge=1, le=12)] = None,
    department_id: Annotated[UUID | None, Query()] = None,
) -> list[dict[str, object]]:
    if year is not None and month is not None:
        num_days = calendar.monthrange(year, month)[1]
        start_date = date(year, month, 1)
        end_date = date(year, month, num_days)

    if start_date is not None and end_date is not None:
        return await export_muster(
            session,
            current.tenant_id,
            start_date,
            end_date,
            branch_id,
            department_id=department_id,
        )

    today = date.today()
    num_days = calendar.monthrange(today.year, today.month)[1]
    return await export_muster(
        session,
        current.tenant_id,
        date(today.year, today.month, 1),
        date(today.year, today.month, num_days),
        branch_id,
        department_id=department_id,
    )


@router.get("/register")
async def muster_register(
    session: SessionDep,
    current: Annotated[CurrentUser, Depends(require_permission("muster.export.read"))],
    year: Annotated[int, Query(ge=1900, le=2100)],
    month: Annotated[int, Query(ge=1, le=12)],
    branch_id: Annotated[UUID | None, Query()] = None,
    department_id: Annotated[UUID | None, Query()] = None,
) -> dict[str, object]:
    """Classified month used by the statutory export, including empty days."""
    data = await fetch_muster(
        session,
        current.tenant_id,
        year,
        month,
        department_id=department_id,
        branch_id=branch_id,
    )
    for employee in data["employees"]:
        status = employee["daily_status"]
        employee["daily_status"] = {str(day): mark for day, mark in status.items()}
    return data


@router.get("/export", status_code=202, response_model=MusterExportAccepted)
async def export_muster_endpoint(
    session: SessionDep,
    current: Annotated[CurrentUser, Depends(require_permission("muster.export.read"))],
    year: Annotated[int, Query(ge=1900, le=2100)],
    month: Annotated[int, Query(ge=1, le=12)],
    format: Annotated[Literal["xlsx", "csv", "pdf"], Query()] = "xlsx",
    department_id: Annotated[UUID | None, Query()] = None,
    branch_id: Annotated[UUID | None, Query()] = None,
    template: Annotated[Literal["standard", "form_25", "form_ii", "form_t"], Query()] = "standard",
    refresh: Annotated[bool, Query()] = False,
) -> MusterExportAccepted:
    job = await queue_muster_export(
        session,
        current.tenant_id,
        year,
        month,
        format,
        template,
        department_id,
        branch_id,
        refresh=refresh,
    )
    return MusterExportAccepted(
        job_id=job.id, status=job.status, filename=job.filename, error_detail=job.error_detail
    )


@router.get("/export/jobs/{job_id}", response_model=MusterExportAccepted)
async def muster_export_status(
    job_id: UUID,
    session: SessionDep,
    current: Annotated[CurrentUser, Depends(require_permission("muster.export.read"))],
) -> MusterExportAccepted:
    job = await get_muster_export(session, current.tenant_id, job_id)
    return MusterExportAccepted(
        job_id=job.id, status=job.status, filename=job.filename, error_detail=job.error_detail
    )


@router.get("/export/jobs/{job_id}/file")
async def muster_export_file(
    job_id: UUID,
    session: SessionDep,
    current: Annotated[CurrentUser, Depends(require_permission("muster.export.read"))],
) -> StreamingResponse:
    job = await read_ready_export(session, current.tenant_id, job_id)
    payload = bytes(job.content or b"")
    headers = {"Content-Disposition": f'attachment; filename="{job.filename}"'}
    return StreamingResponse(io.BytesIO(payload), media_type=job.media_type, headers=headers)
