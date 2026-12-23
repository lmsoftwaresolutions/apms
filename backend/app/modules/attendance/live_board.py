"""Who is in, late, or missing, and who has been absent for three scheduled days.

The board reads punches and stored attendance. It does not recalculate a day.
"""

from __future__ import annotations

from dataclasses import dataclass
from datetime import date, datetime, time, tzinfo

from app.core.time import IST

ABSENT_STREAK_DAYS = 3


@dataclass(frozen=True)
class BoardPerson:
    employee_id: str
    employee_code: str
    full_name: str
    branch_name: str
    department_name: str


@dataclass(frozen=True)
class WorkShift:
    employee_id: str
    calendar_date: date
    start: datetime | None


@dataclass(frozen=True)
class PunchMark:
    employee_id: str
    punch_time: datetime
    direction: str


@dataclass(frozen=True)
class DayMark:
    employee_id: str
    calendar_date: date
    status: str
    late_minutes: int


@dataclass(frozen=True)
class BoardCard:
    employee_id: str
    employee_code: str
    full_name: str
    branch_name: str
    department_name: str
    bucket: str
    detail: str


def shift_start(calendar_date: date, sessions: list[object], tz: tzinfo) -> datetime | None:
    """First session start on that calendar date, or nothing when the roster has no clock time."""
    if not sessions or not isinstance(sessions[0], dict):
        return None
    raw = sessions[0].get("start_time")
    if not raw:
        return None
    parts = str(raw).split(":")
    hour = int(parts[0])
    minute = int(parts[1]) if len(parts) > 1 else 0
    second = int(float(parts[2])) if len(parts) > 2 else 0
    return datetime.combine(calendar_date, time(hour, minute, second), tzinfo=tz)


def classify_live_board(
    people: list[BoardPerson],
    shifts: list[WorkShift],
    punches: list[PunchMark],
    days: list[DayMark],
    excused_today: set[str],
    now: datetime,
    today: date,
) -> list[BoardCard]:
    """One card per bucket. A person who is in and late appears in both lists."""
    today_shifts = {
        shift.employee_id: shift for shift in shifts if shift.calendar_date == today
    }
    punches_by_employee: dict[str, list[PunchMark]] = {}
    for punch in punches:
        punches_by_employee.setdefault(punch.employee_id, []).append(punch)
    for marks in punches_by_employee.values():
        marks.sort(key=lambda mark: mark.punch_time)

    day_status = {(day.employee_id, day.calendar_date): day for day in days}
    cards: list[BoardCard] = []

    for person in people:
        own_punches = punches_by_employee.get(person.employee_id, [])
        shift = today_shifts.get(person.employee_id)
        today_mark = day_status.get((person.employee_id, today))
        if _is_in(own_punches):
            last = own_punches[-1]
            cards.append(
                _card(
                    person,
                    "IN",
                    f"Last punch {_clock(last.punch_time)} {last.direction or 'UNKNOWN'}",
                )
            )
        if _is_late(own_punches, shift, today_mark):
            minutes = today_mark.late_minutes if today_mark is not None else 0
            detail = (
                f"{minutes} minutes late"
                if minutes > 0
                else f"First punch {_clock(own_punches[0].punch_time)} is after the shift start"
            )
            cards.append(_card(person, "LATE", detail))
        if _is_missing(person.employee_id, own_punches, shift, excused_today, now):
            start = shift.start if shift is not None else None
            when = _clock(start) if start is not None else "the scheduled start"
            cards.append(_card(person, "MISSING", f"No punch since the shift started at {when}"))
        streak = _absent_streak(person.employee_id, shifts, day_status, today)
        if len(streak) >= ABSENT_STREAK_DAYS:
            shown = ", ".join(day.isoformat() for day in streak)
            cards.append(_card(person, "ABSENT_3_DAY", f"Absent on the last 3 scheduled days ({shown})"))

    order = {"MISSING": 0, "ABSENT_3_DAY": 1, "LATE": 2, "IN": 3}
    cards.sort(key=lambda card: (order[card.bucket], card.full_name.lower(), card.employee_code))
    return cards


def _card(person: BoardPerson, bucket: str, detail: str) -> BoardCard:
    return BoardCard(
        employee_id=person.employee_id,
        employee_code=person.employee_code,
        full_name=person.full_name,
        branch_name=person.branch_name,
        department_name=person.department_name,
        bucket=bucket,
        detail=detail,
    )


def _is_in(punches: list[PunchMark]) -> bool:
    if not punches:
        return False
    return punches[-1].direction.upper() != "OUT"


def _is_late(punches: list[PunchMark], shift: WorkShift | None, today_mark: DayMark | None) -> bool:
    if today_mark is not None and today_mark.late_minutes > 0:
        return True
    if not punches or shift is None or shift.start is None:
        return False
    return punches[0].punch_time > shift.start


def _is_missing(
    employee_id: str,
    punches: list[PunchMark],
    shift: WorkShift | None,
    excused_today: set[str],
    now: datetime,
) -> bool:
    if punches or employee_id in excused_today or shift is None or shift.start is None:
        return False
    return now >= shift.start


def _absent_streak(
    employee_id: str,
    shifts: list[WorkShift],
    day_status: dict[tuple[str, date], DayMark],
    today: date,
) -> list[date]:
    workdays = sorted(
        {shift.calendar_date for shift in shifts if shift.employee_id == employee_id and shift.calendar_date < today},
        reverse=True,
    )
    streak: list[date] = []
    for day in workdays:
        mark = day_status.get((employee_id, day))
        if mark is None or mark.status != "ABSENT":
            break
        streak.append(day)
        if len(streak) == ABSENT_STREAK_DAYS:
            return list(reversed(streak))
    return []


def _clock(value: datetime) -> str:
    local = value.astimezone(IST) if value.tzinfo is not None else value
    return local.strftime("%H:%M")
