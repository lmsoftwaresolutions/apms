"""Punch-ingest and range recalculation, off the HTTP request.

A punch job leaves a day alone when its stored attendance is already as new
as its newest active punch, so a replay does not write a second explanation
trace. An explicit range recalculates every day in the span, including days
whose punches did not change, so a new policy, shift, leave, or holiday is
applied. If Redis cannot accept the ingest job, the shift-cutoff beat
evaluates the day later. A range request reports that the queue is unavailable.
"""

import logging
from collections.abc import Callable
from datetime import date
from typing import cast
from uuid import UUID

from sqlalchemy.ext.asyncio import AsyncSession

from app.core.database import SessionLocal, set_tenant
from app.core.errors import ProblemError
from app.modules.attendance.cutoff import record_rollup_failure
from app.modules.attendance.service import recalculate_attendance_range, recalculate_day_if_stale

logger = logging.getLogger(__name__)


def _send_task(name: str, args: list[object], task_id: str | None = None) -> None:
    from app.workers.celery_app import celery_app

    send = cast(Callable[..., object], celery_app.send_task)  # type: ignore[attr-defined]
    if task_id is None:
        send(name, args=args)
        return
    send(name, args=args, task_id=task_id)


async def run_recalculate_days(tenant_id: str, days: list[list[str]]) -> dict[str, int]:
    parsed = [(UUID(row[0]), date.fromisoformat(row[1])) for row in days if len(row) == 2]
    tenant = UUID(tenant_id)
    recalculated = 0
    unchanged = 0
    failed = 0
    async with SessionLocal() as session:
        await set_tenant(session, tenant)
        for employee_id, calendar_date in parsed:
            outcome = await _one_day(session, tenant, employee_id, calendar_date)
            if outcome == "recalculated":
                recalculated += 1
            elif outcome == "unchanged":
                unchanged += 1
            else:
                failed += 1
        await session.commit()
    return {"recalculated": recalculated, "unchanged": unchanged, "failed": failed}


async def _one_day(session: AsyncSession, tenant_id: UUID, employee_id: UUID, calendar_date: date) -> str:
    try:
        async with session.begin_nested():
            changed = await recalculate_day_if_stale(
                session=session,
                tenant_id=tenant_id,
                employee_id=employee_id,
                calendar_date=calendar_date,
            )
        return "recalculated" if changed else "unchanged"
    except Exception as exc:
        await record_rollup_failure(session, tenant_id, employee_id, calendar_date, exc)
        return "failed"


async def run_recalculate_range(
    tenant_id: str,
    start_date: str,
    end_date: str,
    employee_ids: list[str] | None,
    branch_ids: list[str] | None,
    department_ids: list[str] | None,
    designation_ids: list[str] | None,
) -> dict[str, int]:
    tenant = UUID(tenant_id)
    async with SessionLocal() as session:
        await set_tenant(session, tenant)
        summary = await recalculate_attendance_range(
            session=session,
            tenant_id=tenant,
            start_date=date.fromisoformat(start_date),
            end_date=date.fromisoformat(end_date),
            employee_ids=None if employee_ids is None else [UUID(item) for item in employee_ids],
            branch_ids=None if branch_ids is None else [UUID(item) for item in branch_ids],
            department_ids=None if department_ids is None else [UUID(item) for item in department_ids],
            designation_ids=None if designation_ids is None else [UUID(item) for item in designation_ids],
            only_if_stale=False,
        )
        await session.commit()
    return {
        "employees_processed": summary["employees_processed"],
        "days_recalculated": summary["days_recalculated"],
        "failed": summary["failed"],
        "skipped": summary["skipped"],
    }


def _broker_errors() -> tuple[type[BaseException], ...]:
    from kombu.exceptions import KombuError

    errors: list[type[BaseException]] = [KombuError, OSError, ConnectionError, RuntimeError]
    try:
        from redis.exceptions import RedisError

        errors.append(RedisError)
    except ImportError:
        pass
    return tuple(errors)


def enqueue_recalc_days(days: list[tuple[str, str, str]]) -> None:
    """Send stored punch days to the worker. A broker outage is logged, not raised."""
    if not days:
        return
    broker_errors = _broker_errors()
    by_tenant: dict[str, list[list[str]]] = {}
    for tenant_id, employee_id, calendar_date in days:
        by_tenant.setdefault(tenant_id, []).append([employee_id, calendar_date])
    for tenant_id, pairs in by_tenant.items():
        try:
            _send_task("attendance.recalculate_days", [tenant_id, pairs])
        except broker_errors:
            logger.exception("attendance recalculation was not queued for tenant %s", tenant_id)


def enqueue_recalculate_range(
    tenant_id: UUID,
    start_date: date,
    end_date: date,
    employee_ids: list[UUID] | None,
    branch_ids: list[UUID] | None,
    department_ids: list[UUID] | None,
    designation_ids: list[UUID] | None,
) -> str:
    from uuid import uuid4

    broker_errors = _broker_errors()
    job_id = str(uuid4())

    def _ids(values: list[UUID] | None) -> list[str] | None:
        if values is None:
            return None
        return [str(item) for item in values]

    try:
        _send_task(
            "attendance.recalculate_range",
            [
                str(tenant_id),
                start_date.isoformat(),
                end_date.isoformat(),
                _ids(employee_ids),
                _ids(branch_ids),
                _ids(department_ids),
                _ids(designation_ids),
            ],
            task_id=job_id,
        )
    except broker_errors as exc:
        raise ProblemError(
            503,
            "Recalculation queue unavailable",
            "The attendance job could not be queued. Try again when the worker broker is reachable.",
        ) from exc
    return job_id


def get_recalculate_range_status(job_id: str) -> tuple[str, int | None, int | None, str | None]:
    from app.workers.celery_app import celery_app

    broker_errors = _broker_errors()
    try:
        async_result = celery_app.AsyncResult(job_id)  # type: ignore[attr-defined]
        state = str(async_result.state or "PENDING")
        result = async_result.result
    except broker_errors as exc:
        raise ProblemError(
            503,
            "Recalculation status unavailable",
            "Could not reach the worker result store.",
        ) from exc
    evaluated: int | None = None
    errors: int | None = None
    error: str | None = None
    if state == "SUCCESS" and isinstance(result, dict):
        raw_eval = result.get("evaluated")
        raw_err = result.get("errors")
        evaluated = int(raw_eval) if isinstance(raw_eval, int) else None
        errors = int(raw_err) if isinstance(raw_err, int) else None
    elif state == "FAILURE":
        error = str(result) if result else "Recalculation failed"
    return state, evaluated, errors, error
