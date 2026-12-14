"""Queue handoff for attendance recalculation. No database and no Redis."""

from datetime import date
from uuid import uuid4

import pytest

from app.core.errors import ProblemError
from app.modules.attendance.recalc_queue import remember_recalc_day, take_pending_recalc
from app.workers.attendance_jobs import enqueue_recalc_days, enqueue_recalculate_range


class _Session:
    def __init__(self) -> None:
        self.info: dict[str, object] = {}


def test_remember_recalc_day_keeps_one_row_per_employee_day():
    session = _Session()
    tenant_id = uuid4()
    employee_id = uuid4()
    remember_recalc_day(session, tenant_id, employee_id, date(2026, 1, 5))
    remember_recalc_day(session, tenant_id, employee_id, date(2026, 1, 5))
    remember_recalc_day(session, tenant_id, uuid4(), date(2026, 1, 5))

    pending = take_pending_recalc(session)
    assert len(pending) == 2
    assert take_pending_recalc(session) == []


def test_enqueue_recalc_days_groups_one_tenant(monkeypatch):
    sent: list[tuple[object, object]] = []

    def send_task(name: str, args: list[object], **_kwargs: object) -> None:
        sent.append((name, args))

    monkeypatch.setattr("app.workers.celery_app.celery_app.send_task", send_task)
    tenant_id = str(uuid4())
    employee_id = str(uuid4())
    enqueue_recalc_days([(tenant_id, employee_id, "2026-01-05")])

    assert sent == [("attendance.recalculate_days", [tenant_id, [[employee_id, "2026-01-05"]]])]


def test_enqueue_recalc_days_swallows_a_broker_outage(monkeypatch):
    def send_task(_name: str, args: list[object] | None = None, **_kwargs: object) -> None:
        del args
        raise ConnectionError("redis down")

    monkeypatch.setattr("app.workers.celery_app.celery_app.send_task", send_task)
    enqueue_recalc_days([(str(uuid4()), str(uuid4()), "2026-01-05")])


async def test_range_endpoint_returns_queued_without_calculating(monkeypatch):
    from app.modules.attendance.router import recalculate_attendance_range_endpoint
    from app.modules.attendance.schemas import RecalculateRangeRequest

    tenant_id = uuid4()

    def enqueue(**kwargs):
        assert kwargs["tenant_id"] == tenant_id
        assert kwargs["start_date"] == date(2026, 1, 5)
        assert kwargs["end_date"] == date(2026, 1, 6)
        return "job-1"

    async def must_not_calculate(*_args, **_kwargs):
        raise AssertionError("range recalculation ran inside the request")

    monkeypatch.setattr("app.modules.attendance.router.enqueue_recalculate_range", enqueue)
    monkeypatch.setattr(
        "app.modules.attendance.service.recalculate_attendance_range",
        must_not_calculate,
    )

    class _User:
        def __init__(self) -> None:
            self.tenant_id = tenant_id

    result = await recalculate_attendance_range_endpoint(
        RecalculateRangeRequest(start_date=date(2026, 1, 5), end_date=date(2026, 1, 6)),
        _User(),  # type: ignore[arg-type]
    )
    assert result.job_id == "job-1"
    assert result.status == "queued"
    assert result.start_date == date(2026, 1, 5)
    assert result.end_date == date(2026, 1, 6)


def test_enqueue_recalculate_range_reports_a_broker_outage(monkeypatch):
    def send_task(*_args: object, **_kwargs: object) -> None:
        raise ConnectionError("redis down")

    monkeypatch.setattr("app.workers.celery_app.celery_app.send_task", send_task)
    with pytest.raises(ProblemError) as caught:
        enqueue_recalculate_range(uuid4(), date(2026, 1, 5), date(2026, 1, 5), None, None, None, None)
    assert caught.value.status == 503
