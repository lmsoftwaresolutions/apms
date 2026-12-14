"""Days the request stored and still needs a worker to evaluate.

The HTTP session commits before these rows are sent to Celery, so the worker
reads punches that are already visible. A repeated day is stored once.
"""

from datetime import date
from typing import Any
from uuid import UUID


def remember_recalc_day(
    session: Any,
    tenant_id: UUID,
    employee_id: UUID,
    calendar_date: date,
) -> None:
    info: dict[str, Any] = session.info
    pending = info.get("attendance_recalc_days")
    if not isinstance(pending, dict):
        pending = {}
        info["attendance_recalc_days"] = pending
    pending[(str(tenant_id), str(employee_id), calendar_date.isoformat())] = None


def take_pending_recalc(session: Any) -> list[tuple[str, str, str]]:
    info: dict[str, Any] = session.info
    raw = info.pop("attendance_recalc_days", None)
    if not isinstance(raw, dict):
        return []
    days: list[tuple[str, str, str]] = []
    for key in raw:
        if isinstance(key, tuple) and len(key) == 3:
            days.append((str(key[0]), str(key[1]), str(key[2])))
    return days
