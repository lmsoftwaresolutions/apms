"""Tests for bulk attendance recalculation across a date range.

These tests mock the database session and calculate_and_save_daily_attendance so
the suite runs with `pytest --noconftest` (no conftest / real DB fixtures).
"""

from datetime import date
from uuid import uuid4

import pytest
from pydantic import ValidationError

from app.core.errors import ProblemError
from app.modules.attendance.repository import find_attendance_record, lock_employee_attendance_day
from app.modules.overtime.service import validate_ot_caps
from app.modules.attendance.schemas import (
    RecalculateRangeRequest,
    RecalculateRangeResponse,
)
from app.modules.attendance.service import recalculate_attendance_range


class _FakeNested:
    async def __aenter__(self):
        return None

    async def __aexit__(self, exc_type, exc, tb):
        return False


class _FakeSession:
    def __init__(self) -> None:
        self.begin_nested_calls = 0
        self.expunge_all_calls = 0
        self.new: list[object] = []
        self.identity_map: dict[object, object] = {}
        self.expunged: list[object] = []

    def begin_nested(self):
        self.begin_nested_calls += 1
        return _FakeNested()

    def expunge_all(self) -> None:
        self.expunge_all_calls += 1

    def expunge(self, obj: object) -> None:
        self.expunged.append(obj)
        if obj in self.new:
            self.new.remove(obj)
        for key, value in list(self.identity_map.items()):
            if value is obj:
                del self.identity_map[key]


def _mk_request(**kwargs):
    data = {"start_date": "2026-01-05", "end_date": "2026-01-07"}
    data.update(kwargs)
    return RecalculateRangeRequest(**data)


async def _awaitable(value):
    return value


# ---------------------------------------------------------------------------
# Schema validation
# ---------------------------------------------------------------------------


def test_recalculate_range_request_valid():
    req = _mk_request()
    assert req.start_date == date(2026, 1, 5)
    assert req.end_date == date(2026, 1, 7)
    assert req.employee_ids is None


def test_recalculate_range_request_with_employee_ids():
    ids = [uuid4(), uuid4()]
    req = _mk_request(employee_ids=ids)
    assert req.employee_ids == ids


def test_recalculate_range_request_employee_ids_must_be_non_empty():
    with pytest.raises(ValidationError):
        _mk_request(employee_ids=[])


def test_recalculate_range_request_end_before_start():
    with pytest.raises(ValidationError):
        _mk_request(start_date="2026-01-10", end_date="2026-01-05")


def test_recalculate_range_request_max_62_days():
    # 63-day delta is rejected
    with pytest.raises(ValidationError):
        _mk_request(start_date="2026-01-01", end_date="2026-03-05")
    # exactly 62 days is allowed
    req = _mk_request(start_date="2026-01-01", end_date="2026-03-04")
    assert (req.end_date - req.start_date).days == 62


def test_recalculate_range_response_fields():
    resp = RecalculateRangeResponse(
        start_date=date(2026, 1, 5),
        end_date=date(2026, 1, 7),
        employees_processed=2,
        days_recalculated=6,
        failed=0,
    )
    assert resp.start_date == date(2026, 1, 5)
    assert resp.end_date == date(2026, 1, 7)
    assert resp.employees_processed == 2
    assert resp.days_recalculated == 6
    assert resp.failed == 0


def test_recalculate_range_request_designation_ids_must_be_non_empty():
    with pytest.raises(ValidationError):
        _mk_request(designation_ids=[])


# ---------------------------------------------------------------------------
# recalculate_attendance_range behavior
# ---------------------------------------------------------------------------


def _install_calculate_fake(monkeypatch, boom_on=None):
    """Stub calculate_and_save_daily_attendance. Returns the call list."""
    calc_calls = []

    async def fake_calculate(session, tenant_id, employee_id, calendar_date, **kwargs):
        calc_calls.append((employee_id, calendar_date))
        if boom_on is not None and (employee_id, calendar_date) == boom_on:
            raise RuntimeError("evaluation failed")

    monkeypatch.setattr(
        "app.modules.attendance.service.calculate_and_save_daily_attendance",
        fake_calculate,
    )
    return calc_calls


async def test_recalculate_all_active_employees(monkeypatch):
    e1, e2 = uuid4(), uuid4()
    calc_calls = _install_calculate_fake(monkeypatch)

    listed_calls = []

    async def fake_list_active(session, tenant_id, **_kwargs):
        listed_calls.append((session, tenant_id))
        return {e1, e2}

    monkeypatch.setattr(
        "app.modules.employees.repository.list_active_employee_ids", fake_list_active
    )

    session = _FakeSession()
    tenant_id = uuid4()
    result = await recalculate_attendance_range(
        session, tenant_id, date(2026, 1, 5), date(2026, 1, 7)
    )

    # list_active_employee_ids is fetched with (session, tenant_id) only
    assert listed_calls == [(session, tenant_id)]
    # 3 days x 2 employees = 6 evaluations, each in its own nested transaction
    assert session.begin_nested_calls == 6
    assert len(calc_calls) == 6
    assert {emp for emp, _ in calc_calls} == {e1, e2}
    assert {d for _, d in calc_calls} == {date(2026, 1, 5), date(2026, 1, 6), date(2026, 1, 7)}
    assert result == {
        "start_date": date(2026, 1, 5),
        "end_date": date(2026, 1, 7),
        "employees_processed": 2,
        "days_recalculated": 6,
        "failed": 0,
        "skipped": 0,
    }


async def test_recalculate_individual_failures_do_not_abort_batch(monkeypatch):
    e1, e2 = uuid4(), uuid4()
    calc_calls = _install_calculate_fake(monkeypatch, boom_on=(e2, date(2026, 1, 6)))

    async def fake_list_active(session, tenant_id, **_kwargs):
        return {e1, e2}

    monkeypatch.setattr(
        "app.modules.employees.repository.list_active_employee_ids", fake_list_active
    )

    session = _FakeSession()
    tenant_id = uuid4()
    result = await recalculate_attendance_range(
        session,
        tenant_id,
        date(2026, 1, 5),
        date(2026, 1, 6),
    )

    # e2 on 2026-01-06 fails; everything else succeeds
    assert result == {
        "start_date": date(2026, 1, 5),
        "end_date": date(2026, 1, 6),
        "employees_processed": 2,
        "days_recalculated": 3,
        "failed": 1,
        "skipped": 0,
    }
    assert session.begin_nested_calls == 4
    assert (e2, date(2026, 1, 6)) in calc_calls


async def test_recalculate_404_problem_error_increments_skipped_not_failed(monkeypatch):
    e1 = uuid4()
    calc_calls = []

    async def fake_calculate(session, tenant_id, employee_id, calendar_date, **kwargs):
        calc_calls.append((employee_id, calendar_date))
        if (employee_id, calendar_date) == (e1, date(2026, 1, 6)):
            raise ProblemError(
                status=422,
                title="Unscheduled shift evaluation",
                detail=f"No scheduled shift found for employee {employee_id} on {calendar_date}. Roster materialization must be run before attendance evaluation.",
            )

    monkeypatch.setattr(
        "app.modules.attendance.service.calculate_and_save_daily_attendance",
        fake_calculate,
    )

    async def fake_list_active(session, tenant_id, **_kwargs):
        return {e1}

    monkeypatch.setattr(
        "app.modules.employees.repository.list_active_employee_ids", fake_list_active
    )

    session = _FakeSession()
    tenant_id = uuid4()
    result = await recalculate_attendance_range(
        session,
        tenant_id,
        date(2026, 1, 5),
        date(2026, 1, 6),
    )

    # 2 evaluations; the 422 with title "Unscheduled shift evaluation" on 2026-01-06 is skipped, not failed
    assert result == {
        "start_date": date(2026, 1, 5),
        "end_date": date(2026, 1, 6),
        "employees_processed": 1,
        "days_recalculated": 1,
        "failed": 0,
        "skipped": 1,
    }
    assert session.begin_nested_calls == 2
    assert calc_calls == [(e1, date(2026, 1, 5)), (e1, date(2026, 1, 6))]


async def test_recalculate_explicit_employee_ids(monkeypatch):
    e1 = uuid4()
    calc_calls = _install_calculate_fake(monkeypatch)

    listed_calls = []

    async def fake_list_active(session, tenant_id, **_kwargs):
        listed_calls.append((session, tenant_id))
        return {e1}

    monkeypatch.setattr(
        "app.modules.employees.repository.list_active_employee_ids", fake_list_active
    )

    session = _FakeSession()
    tenant_id = uuid4()
    result = await recalculate_attendance_range(
        session, tenant_id, date(2026, 1, 5), date(2026, 1, 5), employee_ids=[e1]
    )

    # list_active_employee_ids is consulted to validate/filter explicit ids
    assert len(listed_calls) == 1
    assert session.begin_nested_calls == 1
    assert calc_calls == [(e1, date(2026, 1, 5))]
    assert result == {
        "start_date": date(2026, 1, 5),
        "end_date": date(2026, 1, 5),
        "employees_processed": 1,
        "days_recalculated": 1,
        "failed": 0,
        "skipped": 0,
    }


async def test_recalculate_explicit_empty_employee_ids(monkeypatch):
    _install_calculate_fake(monkeypatch)

    session = _FakeSession()
    tenant_id = uuid4()
    result = await recalculate_attendance_range(
        session, tenant_id, date(2026, 1, 5), date(2026, 1, 7), employee_ids=[]
    )

    assert result == {
        "start_date": date(2026, 1, 5),
        "end_date": date(2026, 1, 7),
        "employees_processed": 0,
        "days_recalculated": 0,
        "failed": 0,
        "skipped": 0,
    }
    assert session.begin_nested_calls == 0


async def test_service_returns_date_objects(monkeypatch):
    _install_calculate_fake(monkeypatch)

    async def fake_list_active(session, tenant_id, **_kwargs):
        return set()

    monkeypatch.setattr(
        "app.modules.employees.repository.list_active_employee_ids", fake_list_active
    )

    session = _FakeSession()
    tenant_id = uuid4()
    result = await recalculate_attendance_range(
        session, tenant_id, date(2026, 2, 1), date(2026, 2, 1)
    )
    assert result["start_date"] == date(2026, 2, 1)
    assert result["end_date"] == date(2026, 2, 1)
    assert isinstance(result["start_date"], date)


async def test_service_filters_by_branch_ids(monkeypatch):
    calc_calls = _install_calculate_fake(monkeypatch)
    b1, b2 = uuid4(), uuid4()

    seen_kwargs = []

    async def fake_list_active(session, tenant_id, **kwargs):
        seen_kwargs.append(kwargs)
        return {uuid4()}

    monkeypatch.setattr(
        "app.modules.employees.repository.list_active_employee_ids", fake_list_active
    )

    session = _FakeSession()
    tenant_id = uuid4()
    await recalculate_attendance_range(
        session,
        tenant_id,
        date(2026, 1, 5),
        date(2026, 1, 5),
        branch_ids=[b1, b2],
    )

    assert seen_kwargs == [{"branch_ids": [b1, b2], "department_ids": None, "designation_ids": None}]
    assert len(calc_calls) == 1


async def test_service_filters_by_department_ids(monkeypatch):
    _install_calculate_fake(monkeypatch)
    d1 = uuid4()

    seen_kwargs = []

    async def fake_list_active(session, tenant_id, **kwargs):
        seen_kwargs.append(kwargs)
        return set()

    monkeypatch.setattr(
        "app.modules.employees.repository.list_active_employee_ids", fake_list_active
    )

    session = _FakeSession()
    tenant_id = uuid4()
    await recalculate_attendance_range(
        session,
        tenant_id,
        date(2026, 1, 5),
        date(2026, 1, 5),
        department_ids=[d1],
    )

    assert seen_kwargs == [
        {"branch_ids": None, "department_ids": [d1], "designation_ids": None}
    ]


async def test_service_filters_by_designation_ids(monkeypatch):
    _install_calculate_fake(monkeypatch)
    des1 = uuid4()

    seen_kwargs = []

    async def fake_list_active(session, tenant_id, **kwargs):
        seen_kwargs.append(kwargs)
        return set()

    monkeypatch.setattr(
        "app.modules.employees.repository.list_active_employee_ids", fake_list_active
    )

    session = _FakeSession()
    tenant_id = uuid4()
    await recalculate_attendance_range(
        session,
        tenant_id,
        date(2026, 1, 5),
        date(2026, 1, 5),
        designation_ids=[des1],
    )

    assert seen_kwargs == [
        {"branch_ids": None, "department_ids": None, "designation_ids": [des1]}
    ]


async def test_service_preserves_order_when_employee_ids_provided(monkeypatch):
    calc_calls = _install_calculate_fake(monkeypatch)
    e1, e2, e3 = uuid4(), uuid4(), uuid4()
    seen_kwargs = []

    async def fake_list_active(session, tenant_id, **kwargs):
        seen_kwargs.append(kwargs)
        return {e1, e2, e3}

    monkeypatch.setattr(
        "app.modules.employees.repository.list_active_employee_ids", fake_list_active
    )

    session = _FakeSession()
    tenant_id = uuid4()
    b1 = uuid4()
    # explicit order e2, e1, e3 must be preserved (not sorted)
    await recalculate_attendance_range(
        session,
        tenant_id,
        date(2026, 1, 5),
        date(2026, 1, 5),
        employee_ids=[e2, e1, e3],
        branch_ids=[b1],
    )

    assert seen_kwargs == [
        {
            "employee_ids": [e2, e1, e3],
            "branch_ids": [b1],
            "department_ids": None,
            "designation_ids": None,
        }
    ]
    assert calc_calls == [(e2, date(2026, 1, 5)), (e1, date(2026, 1, 5)), (e3, date(2026, 1, 5))]
    assert session.begin_nested_calls == 3


async def test_recalculate_range_replay_skips_a_current_day(monkeypatch):
    employee_id = uuid4()
    calc_calls = _install_calculate_fake(monkeypatch)

    async def fake_list_active(session, tenant_id, **_kwargs):
        return {employee_id}

    async def already_current(session, tenant_id, employee_id, calendar_date):
        return True

    monkeypatch.setattr(
        "app.modules.employees.repository.list_active_employee_ids", fake_list_active
    )
    monkeypatch.setattr("app.modules.attendance.service._day_is_current", already_current)

    result = await recalculate_attendance_range(
        _FakeSession(),
        uuid4(),
        date(2026, 1, 5),
        date(2026, 1, 5),
        only_if_stale=True,
    )

    assert calc_calls == []
    assert result["days_recalculated"] == 0
    assert result["skipped"] == 1


async def test_recalculate_day_if_stale_skips_a_replay(monkeypatch):
    from app.modules.attendance.service import recalculate_day_if_stale

    calc_calls = _install_calculate_fake(monkeypatch)

    async def already_current(session, tenant_id, employee_id, calendar_date):
        return True

    monkeypatch.setattr("app.modules.attendance.service._day_is_current", already_current)
    changed = await recalculate_day_if_stale(_FakeSession(), uuid4(), uuid4(), date(2026, 1, 5))

    assert changed is False
    assert calc_calls == []


# ---------------------------------------------------------------------------
# Savepoint isolation: expunge on failure
# ---------------------------------------------------------------------------


async def test_recalculate_discards_only_objects_from_the_failed_day(monkeypatch):
    """A failed day drops objects created for that day and keeps the rest.

    The nested savepoint rolls back the database changes. Objects that were
    already on the session, such as punches from earlier in the request, stay.
    """
    e1 = uuid4()
    calc_calls = []

    async def fake_calculate(session, tenant_id, employee_id, calendar_date, **kwargs):
        calc_calls.append((employee_id, calendar_date))
        session.new.append(session.stale)
        raise RuntimeError("evaluation failed")

    monkeypatch.setattr(
        "app.modules.attendance.service.calculate_and_save_daily_attendance",
        fake_calculate,
    )

    async def fake_list_active(session, tenant_id, **_kwargs):
        return {e1}

    monkeypatch.setattr(
        "app.modules.employees.repository.list_active_employee_ids", fake_list_active
    )

    session = _FakeSession()
    kept = object()
    stale = object()
    session.identity_map["kept"] = kept
    session.stale = stale
    tenant_id = uuid4()
    result = await recalculate_attendance_range(
        session, tenant_id, date(2026, 1, 5), date(2026, 1, 5)
    )

    assert result == {
        "start_date": date(2026, 1, 5),
        "end_date": date(2026, 1, 5),
        "employees_processed": 1,
        "days_recalculated": 0,
        "failed": 1,
        "skipped": 0,
    }
    assert session.begin_nested_calls == 1
    assert session.expunge_all_calls == 0
    assert stale in session.expunged
    assert stale not in session.new
    assert session.identity_map["kept"] is kept
    assert calc_calls == [(e1, date(2026, 1, 5))]


async def test_recalculate_discards_failed_day_on_problem_error(monkeypatch):
    """A ProblemError per-(employee, date) also drops only that day's objects."""
    e1 = uuid4()
    calc_calls = []

    async def fake_calculate(session, tenant_id, employee_id, calendar_date, **kwargs):
        calc_calls.append((employee_id, calendar_date))
        session.new.append(session.stale)
        raise ProblemError(
            status=422,
            title="Unscheduled shift evaluation",
            detail="No scheduled shift found.",
        )

    monkeypatch.setattr(
        "app.modules.attendance.service.calculate_and_save_daily_attendance",
        fake_calculate,
    )

    async def fake_list_active(session, tenant_id, **_kwargs):
        return {e1}

    monkeypatch.setattr(
        "app.modules.employees.repository.list_active_employee_ids", fake_list_active
    )

    session = _FakeSession()
    kept = object()
    stale = object()
    session.identity_map["kept"] = kept
    session.stale = stale
    tenant_id = uuid4()
    result = await recalculate_attendance_range(
        session, tenant_id, date(2026, 1, 5), date(2026, 1, 5)
    )

    assert result["skipped"] == 1
    assert result["failed"] == 0
    assert session.expunge_all_calls == 0
    assert stale in session.expunged
    assert session.identity_map["kept"] is kept


# ---------------------------------------------------------------------------
# Row locking: find_attendance_record applies FOR UPDATE
# ---------------------------------------------------------------------------


class _CapturedStmt:
    def scalar_one_or_none(self):
        return None


class _CaptureStmtSession:
    def __init__(self) -> None:
        self.stmt = None

    async def execute(self, stmt, **_kwargs):
        self.stmt = stmt
        return _CapturedStmt()


async def test_find_attendance_record_for_update_adds_row_lock():
    tenant_id = uuid4()
    employee_id = uuid4()
    calendar_date = date(2026, 1, 5)

    locked = _CaptureStmtSession()
    await find_attendance_record(
        locked, tenant_id, employee_id, calendar_date, for_update=True
    )
    assert locked.stmt is not None
    assert locked.stmt._for_update_arg is not None

    unlocked = _CaptureStmtSession()
    await find_attendance_record(unlocked, tenant_id, employee_id, calendar_date)
    assert unlocked.stmt is not None
    assert unlocked.stmt._for_update_arg is None


class _SqlSession:
    def __init__(self) -> None:
        self.calls: list[tuple[str, object]] = []

    async def execute(self, stmt, params=None, **_kwargs):
        self.calls.append((str(stmt), params))
        return _CapturedStmt()


async def test_lock_employee_day_uses_a_transaction_advisory_lock():
    """The first insert has no row to lock, so the day is reserved up front."""
    session = _SqlSession()
    tenant_id = uuid4()
    employee_id = uuid4()
    calendar_date = date(2026, 1, 5)
    await lock_employee_attendance_day(session, tenant_id, employee_id, calendar_date)
    assert len(session.calls) == 1
    sql, params = session.calls[0]
    assert "pg_advisory_xact_lock" in sql
    assert "hashtextextended(CAST(:key AS text), 0)" in sql
    assert params == {"key": f"{tenant_id}:{employee_id}:{calendar_date.isoformat()}"}


async def test_validate_ot_caps_rejects_minutes_over_the_daily_cap(monkeypatch):
    """The daily cap check sees the minutes it is given, before any earlier trim."""

    class _Policy:
        max_ot_minutes_per_day = 120
        quarterly_ot_cap_minutes = None

    async def _policy(*_args, **_kwargs):
        return _Policy()

    async def _used(*_args, **_kwargs):
        return 0

    monkeypatch.setattr("app.modules.overtime.service._policy_for_day", _policy)
    monkeypatch.setattr(
        "app.modules.overtime.service.get_quarterly_approved_ot_minutes",
        _used,
    )
    with pytest.raises(ProblemError) as caught:
        await validate_ot_caps(object(), uuid4(), uuid4(), date(2026, 11, 6), 180)
    assert caught.value.title == "Daily overtime cap exceeded"
