"""Paid and unpaid treatment for a holiday or weekly off.

A weekly off or holiday stays a non-working day. When the admin marks it unpaid,
an unworked day is stored as its own attendance status so muster can count it
as unpaid. Work that was actually recorded is left unchanged.
"""

UNPAID_HOLIDAY_STATUS = "UNPAID_HOLIDAY"
UNPAID_WEEKLY_OFF_STATUS = "UNPAID_WEEKLY_OFF"

_WORKED_STATUSES = {"PRESENT", "HALF_DAY", "POST_DUTY_REST", "NEEDS_REVIEW"}


def apply_unpaid_calendar(
    status: str,
    worked_minutes: int,
    *,
    is_rest_day: bool,
    weekly_off_paid: bool,
    holiday_is_paid: bool | None,
) -> tuple[str, str | None]:
    """Return the status to store and a replacement explanation.

    ``holiday_is_paid`` is None when the date is not a holiday.
    The explanation is None when the calculated status should stay.
    """
    if status in _WORKED_STATUSES or worked_minutes > 0:
        return status, None
    if holiday_is_paid is False:
        return (
            UNPAID_HOLIDAY_STATUS,
            "Unpaid holiday. The day is not a paid holiday and no work was recorded.",
        )
    if is_rest_day and not weekly_off_paid:
        return (
            UNPAID_WEEKLY_OFF_STATUS,
            "Unpaid weekly off. The weekly off is configured as unpaid and no work was recorded.",
        )
    return status, None
