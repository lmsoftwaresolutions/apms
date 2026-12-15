"""Queue a muster file so the HTTP request returns before the file is built.

The same tenant, month, format, template, and filters share one job. A job
that is already ready is not built again.
"""

import io
from collections.abc import AsyncIterator
from datetime import UTC, datetime
from typing import Any
from uuid import UUID, uuid4

from sqlalchemy import select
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


async def queue_muster_export(
    session: AsyncSession,
    tenant_id: UUID,
    year: int,
    month: int,
    export_format: str,
    template: str,
    department_id: UUID | None,
    branch_id: UUID | None,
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
    if existing is not None and existing.status == "ready" and existing.content:
        return existing
    if existing is not None:
        existing.status = "queued"
        existing.content = None
        existing.error_detail = None
        existing.updated_at = datetime.now(UTC)
        remember_muster_export(session, existing.id)
        return existing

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
        remember_muster_export(session, raced.id)
        return raced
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
