"""Celery entry for attendance jobs.

Run one beat process. A second beat would enqueue the same cutoff twice.
`attendance.run_cutoff` calls `run_cutoff_all_tenants` and does not calculate a day.
`attendance.recalculate_days` and `attendance.recalculate_range` evaluate days
after the punch rows are committed. A day that already matches its punches is
not evaluated again.
"""

import asyncio

from celery import Celery

from app.core.config import settings

CUTOFF_EVERY_SECONDS = 900.0
ETIME_SYNC_EVERY_SECONDS = 300.0

celery_app = Celery("apms", broker=settings.redis_url, backend=settings.redis_url)
celery_app.conf.update(
    task_serializer="json",
    accept_content=["json"],
    result_serializer="json",
    timezone="Asia/Kolkata",
    enable_utc=True,
    task_ignore_result=True,
    result_expires=3600,
    result_backend_transport_options={"retry_policy": {"max_retries": 0}},
    task_acks_late=True,
    worker_prefetch_multiplier=1,
    beat_schedule={
        "attendance-cutoff": {
            "task": "attendance.run_cutoff",
            "schedule": CUTOFF_EVERY_SECONDS,
        },
        "etimeoffice-sync": {
            "task": "devices.sync_etime",
            "schedule": ETIME_SYNC_EVERY_SECONDS,
        },
    },
)


async def close_worker_engines() -> None:
    """Drop pools bound to the loop `asyncio.run` is about to close."""
    from app.core.database import engine, migrate_engine

    await engine.dispose()
    await migrate_engine.dispose()


@celery_app.task(name="attendance.run_cutoff")
def run_scheduled_cutoff() -> dict[str, int]:
    from app.workers.attendance_cutoff import run_cutoff_all_tenants

    async def _run() -> dict[str, int]:
        try:
            return await run_cutoff_all_tenants()
        finally:
            await close_worker_engines()

    return asyncio.run(_run())


@celery_app.task(name="attendance.recalculate_days")
def recalculate_days_task(tenant_id: str, days: list[list[str]]) -> dict[str, int]:
    from app.workers.attendance_jobs import run_recalculate_days

    async def _run() -> dict[str, int]:
        try:
            return await run_recalculate_days(tenant_id, days)
        finally:
            await close_worker_engines()

    return asyncio.run(_run())


@celery_app.task(name="attendance.recalculate_range", ignore_result=False)
def recalculate_range_task(
    tenant_id: str,
    start_date: str,
    end_date: str,
    employee_ids: list[str] | None,
    branch_ids: list[str] | None,
    department_ids: list[str] | None,
    designation_ids: list[str] | None,
) -> dict[str, int]:
    from app.workers.attendance_jobs import run_recalculate_range

    async def _run() -> dict[str, int]:
        try:
            return await run_recalculate_range(
                tenant_id,
                start_date,
                end_date,
                employee_ids,
                branch_ids,
                department_ids,
                designation_ids,
            )
        finally:
            await close_worker_engines()

    return asyncio.run(_run())


@celery_app.task(name="devices.sync_etime")
def sync_etime_task() -> dict[str, int]:
    from app.modules.devices.etime_sync import sync_all_etime_devices

    async def _run() -> dict[str, int]:
        try:
            return await sync_all_etime_devices()
        finally:
            await close_worker_engines()

    return asyncio.run(_run())


@celery_app.task(name="muster.export_file")
def export_muster_file_task(job_id: str) -> str:
    from app.workers.muster_export_jobs import run_muster_export

    async def _run() -> str:
        try:
            return await run_muster_export(job_id)
        finally:
            await close_worker_engines()

    return asyncio.run(_run())
