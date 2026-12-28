"""Muster file export, off the HTTP request.

A job that already has its file is not built again. If Redis cannot accept
the job, this process builds the file before the request finishes. Raising
from session cleanup is too late: the 202 response has already started.
"""

import logging
from uuid import UUID

from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.database import MigrateSession, SessionLocal, set_tenant
from app.core.errors import ProblemError
from app.models.muster_export import MusterExportJob
from app.modules.muster.export.queue import build_muster_export, get_muster_export

logger = logging.getLogger(__name__)


async def run_muster_export(job_id: str) -> str:
    parsed = UUID(job_id)
    async with MigrateSession() as migrate:
        tenant_id = await migrate.scalar(select(MusterExportJob.tenant_id).where(MusterExportJob.id == parsed))
    if tenant_id is None:
        return "missing"
    async with SessionLocal() as session:
        await set_tenant(session, tenant_id)
        outcome = await build_muster_export(session, parsed)
        await session.commit()
        return outcome


def enqueue_muster_export(job_id: str) -> bool:
    """Return True when the worker accepted the job."""
    from collections.abc import Callable
    from typing import cast

    from kombu.exceptions import KombuError

    from app.workers.celery_app import celery_app

    broker_errors: list[type[BaseException]] = [KombuError, OSError, ConnectionError, RuntimeError]
    try:
        from redis.exceptions import RedisError

        broker_errors.append(RedisError)
    except ImportError:
        pass

    send = cast(Callable[..., object], celery_app.send_task)  # type: ignore[attr-defined]
    try:
        send("muster.export_file", args=[job_id])
    except tuple(broker_errors):
        logger.exception("muster export was not queued for job %s", job_id)
        return False
    return True


async def dispatch_muster_export(job_id: str) -> str:
    """Queue the file, or build it here when the broker refuses.

    This runs after the endpoint has returned. An exception here cannot
    become a 503 because the response has already started.
    """
    if enqueue_muster_export(job_id):
        return "queued"
    return await run_muster_export(job_id)


async def read_ready_export(session: AsyncSession, tenant_id: UUID, job_id: UUID) -> MusterExportJob:
    job = await get_muster_export(session, tenant_id, job_id)
    if job.status == "failed":
        raise ProblemError(409, "Export failed", job.error_detail or "The muster file could not be built.")
    if job.status != "ready" or not job.content:
        raise ProblemError(409, "Export not ready", "The muster file is still queued.")
    return job
