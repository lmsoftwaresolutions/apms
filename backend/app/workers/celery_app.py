"""Celery entry for the shift-cutoff schedule.

Run one beat process. A second beat would enqueue the same cutoff twice.
The task only calls `run_cutoff_all_tenants`; it does not calculate a day.
"""

import asyncio

from celery import Celery

from app.core.config import settings

CUTOFF_EVERY_SECONDS = 900.0

celery_app = Celery("apms", broker=settings.redis_url)
celery_app.conf.update(
    task_serializer="json",
    accept_content=["json"],
    result_serializer="json",
    timezone="Asia/Kolkata",
    enable_utc=True,
    task_ignore_result=True,
    task_acks_late=True,
    worker_prefetch_multiplier=1,
    beat_schedule={
        "attendance-cutoff": {
            "task": "attendance.run_cutoff",
            "schedule": CUTOFF_EVERY_SECONDS,
        }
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
