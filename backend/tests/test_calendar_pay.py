from uuid import uuid4

from app.modules.attendance.calendar_pay import (
    UNPAID_HOLIDAY_STATUS,
    UNPAID_WEEKLY_OFF_STATUS,
    apply_unpaid_calendar,
)
from app.modules.branches.schemas import BranchCreate, BranchOut


def test_branch_weekly_off_starts_empty_and_paid() -> None:
    created = BranchCreate(name="Mill", code="MILL")
    assert created.weekly_off_days == []
    assert created.weekly_off_paid is True
    created_unpaid = BranchCreate(name="Mill", code="MILL2", weekly_off_days=[2], weekly_off_paid=False)
    assert created_unpaid.weekly_off_days == [2]
    assert created_unpaid.weekly_off_paid is False

    listed = BranchOut(
        id=uuid4(),
        name="Mill",
        code="MILL",
        registration_number=None,
        is_active=True,
    )
    assert listed.weekly_off_days == []
    assert listed.weekly_off_paid is True
    assert "weekly_off_paid" in BranchOut.model_fields
    assert list(BranchOut.model_fields).count("weekly_off_paid") == 1


def test_unworked_unpaid_weekly_off_replaces_rest_status() -> None:
    status, explanation = apply_unpaid_calendar(
        "REST_DAY",
        0,
        is_rest_day=True,
        weekly_off_paid=False,
        holiday_is_paid=None,
    )
    assert status == UNPAID_WEEKLY_OFF_STATUS
    assert explanation is not None
    assert "unpaid" in explanation.lower()


def test_paid_weekly_off_keeps_rest_status() -> None:
    status, explanation = apply_unpaid_calendar(
        "REST_DAY",
        0,
        is_rest_day=True,
        weekly_off_paid=True,
        holiday_is_paid=None,
    )
    assert status == "REST_DAY"
    assert explanation is None


def test_unworked_unpaid_holiday_replaces_absent_status() -> None:
    status, explanation = apply_unpaid_calendar(
        "ABSENT",
        0,
        is_rest_day=False,
        weekly_off_paid=True,
        holiday_is_paid=False,
    )
    assert status == UNPAID_HOLIDAY_STATUS
    assert explanation is not None


def test_worked_day_on_unpaid_holiday_keeps_present() -> None:
    status, explanation = apply_unpaid_calendar(
        "PRESENT",
        480,
        is_rest_day=False,
        weekly_off_paid=True,
        holiday_is_paid=False,
    )
    assert status == "PRESENT"
    assert explanation is None


def test_unpaid_holiday_wins_over_unpaid_weekly_off() -> None:
    status, _explanation = apply_unpaid_calendar(
        "REST_DAY",
        0,
        is_rest_day=True,
        weekly_off_paid=False,
        holiday_is_paid=False,
    )
    assert status == UNPAID_HOLIDAY_STATUS
