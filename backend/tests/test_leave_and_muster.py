from datetime import UTC, date, datetime
from decimal import Decimal
from uuid import uuid4

import pytest

from app.modules.attendance.engine.pairing import DailyPairingResult, SessionPairingResult
from app.modules.attendance.engine.rollup import evaluate_daily_rollup
from app.modules.leave.ledger import (
    balance,
    choose_sandwich_leave_type,
    leave_session_target,
    request_span,
    sandwiched_dates,
    split_shortfall,
)
from app.modules.muster.rows import muster_lines


def test_balance_is_the_sum_of_the_ledger() -> None:
    entries = [
        ("ACCRUAL", Decimal("12")),
        ("DEBIT", Decimal("1.5")),
        ("LOP", Decimal("0.5")),
        ("LAPSE", Decimal("1")),
        ("CREDIT", Decimal("0.5")),
    ]
    assert balance(entries) == Decimal("10.0")


def test_shortfall_becomes_loss_of_pay_unless_advance_is_allowed() -> None:
    assert split_shortfall(Decimal("1"), Decimal("2.5"), False) == (Decimal("1"), Decimal("1.5"))
    assert split_shortfall(Decimal("0"), Decimal("1"), False) == (Decimal("0"), Decimal("1"))
    assert split_shortfall(Decimal("1"), Decimal("2.5"), True) == (Decimal("2.5"), Decimal("0"))


def test_half_day_is_one_session_and_a_full_span_counts_inclusive_dates() -> None:
    day = date(2026, 11, 24)
    assert request_span(day, day, "FIRST_HALF") == Decimal("0.5")
    assert request_span(day, date(2026, 11, 26), "FULL") == Decimal("3")
    with pytest.raises(ValueError):
        request_span(day, date(2026, 11, 25), "SECOND_HALF")


def _pairing(worked: int, punches: int, single: bool) -> DailyPairingResult:
    start = datetime(2026, 11, 24, 3, 30, tzinfo=UTC)
    end = datetime(2026, 11, 24, 11, 30, tzinfo=UTC)
    session = SessionPairingResult(
        session_order=1,
        session_name="Day",
        scheduled_start=start,
        scheduled_end=end,
        scheduled_minutes=480,
        window_start=start,
        window_end=end,
        worked_minutes=worked,
        is_single_punch=single,
    )
    return DailyPairingResult(
        calendar_date="2026-11-24",
        is_rest_day=False,
        is_cancelled_paid=False,
        sessions=[session],
        total_scheduled_minutes=480,
        total_worked_minutes=worked,
        total_punches_matched=punches,
        has_single_punch=single,
    )


def test_approved_leave_targets_one_session_and_a_full_day_covers_both() -> None:
    assert leave_session_target("FIRST_HALF", None) == "FIRST_HALF"
    assert leave_session_target("FULL", None) == "BOTH"
    assert leave_session_target("SECOND_HALF", "FIRST_HALF") == "FIRST_HALF"
    assert leave_session_target("FULL", "BOTH") == "BOTH"


def test_one_punch_does_not_wipe_an_approved_leave_credit() -> None:
    full_day = evaluate_daily_rollup(_pairing(0, 1, True), session_target="BOTH")
    assert full_day.status == "PRESENT"
    assert full_day.worked_minutes == 480
    assert full_day.anomaly_code is None

    half_day = evaluate_daily_rollup(_pairing(0, 1, True), session_target="FIRST_HALF")
    assert half_day.status == "NEEDS_REVIEW"
    assert half_day.worked_minutes == 240
    assert half_day.anomaly_code == "LONE_PUNCH_ANOMALY"

    plain = evaluate_daily_rollup(_pairing(100, 1, True), session_target=None)
    assert plain.status == "NEEDS_REVIEW"
    assert plain.worked_minutes == 0


def test_sandwich_uses_the_leave_type_that_can_cover_the_day() -> None:
    casual = "cl"
    privilege = "pl"
    assert choose_sandwich_leave_type([(casual, Decimal("0"), False), (privilege, Decimal("5"), False)]) == privilege
    assert choose_sandwich_leave_type([(casual, Decimal("2"), False), (privilege, Decimal("12"), False)]) == privilege
    assert choose_sandwich_leave_type([(casual, Decimal("0"), True), (privilege, Decimal("0"), False)]) == casual
    assert choose_sandwich_leave_type([]) is None


def test_sandwich_converts_the_gap_only_when_both_workdays_are_absent() -> None:
    friday = date(2026, 11, 20)
    saturday = date(2026, 11, 21)
    sunday = date(2026, 11, 22)
    monday = date(2026, 11, 23)
    gap = [
        (friday, "WORK", "ABSENT"),
        (saturday, "WEEKLY_OFF", "PRESENT"),
        (sunday, "HOLIDAY", "PRESENT"),
        (monday, "WORK", "ABSENT"),
    ]
    assert sandwiched_dates(gap) == [saturday, sunday]
    worked = gap[:-1] + [(monday, "WORK", "PRESENT")]
    assert sandwiched_dates(worked) == []


def test_muster_joins_attendance_and_leave_without_wages() -> None:
    employee_id = uuid4()
    day = date(2026, 11, 24)
    lines = muster_lines(
        [(employee_id, "E-1")],
        [(employee_id, day, "HALF_DAY", 240, 0, None)],
        [(employee_id, day, "CL", Decimal("0.5"), "SECOND_HALF")],
    )
    assert lines == [
        {
            "employee_id": str(employee_id),
            "employee_code": "E-1",
            "calendar_date": "2026-11-24",
            "attendance_status": "HALF_DAY",
            "worked_minutes": 240,
            "overtime_minutes": 0,
            "anomaly_code": None,
            "leave_type_code": "CL",
            "leave_days": "0.5",
            "leave_portion": "SECOND_HALF",
        }
    ]
    assert "wage" not in lines[0]
    assert "salary" not in lines[0]
