"""Load today's floor and the three-day absence queue for one tenant."""

from datetime import UTC, datetime, time, timedelta
from uuid import UUID

from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.time import IST
from app.models.attendance import AttendanceDailyRecord
from app.models.branch import Branch
from app.models.department import Department
from app.models.employee import Employee
from app.models.leave import Holiday, LeaveRequest
from app.models.punch import PunchEvent
from app.models.roster import DatedShiftInstance
from app.modules.attendance.live_board import (
    BoardPerson,
    DayMark,
    PunchMark,
    WorkShift,
    classify_live_board,
    shift_start,
)
from app.modules.attendance.schemas import LiveBoardCard, LiveBoardRead

LOOKBACK_DAYS = 21


async def live_board(
    session: AsyncSession,
    tenant_id: UUID,
    *,
    now: datetime | None = None,
    branch_id: UUID | None = None,
    department_id: UUID | None = None,
) -> LiveBoardRead:
    moment = now or datetime.now(UTC)
    if moment.tzinfo is None:
        moment = moment.replace(tzinfo=UTC)
    today = moment.astimezone(IST).date()
    window_start = today - timedelta(days=LOOKBACK_DAYS)

    employee_query = select(Employee).where(Employee.tenant_id == tenant_id, Employee.is_active.is_(True))
    if branch_id is not None:
        employee_query = employee_query.where(Employee.branch_id == branch_id)
    if department_id is not None:
        employee_query = employee_query.where(Employee.department_id == department_id)
    employees = list(await session.scalars(employee_query))
    employee_ids = [employee.id for employee in employees]

    branches = {
        branch.id: branch.name
        for branch in await session.scalars(select(Branch).where(Branch.tenant_id == tenant_id))
    }
    departments = {
        department.id: department.name
        for department in await session.scalars(select(Department).where(Department.tenant_id == tenant_id))
    }
    people = [
        BoardPerson(
            employee_id=str(employee.id),
            employee_code=employee.employee_code,
            full_name=employee.full_name,
            branch_name=branches.get(employee.branch_id, ""),
            department_name=departments.get(employee.department_id, "") if employee.department_id else "",
        )
        for employee in employees
    ]

    shifts: list[WorkShift] = []
    if employee_ids:
        instances = list(
            await session.scalars(
                select(DatedShiftInstance).where(
                    DatedShiftInstance.tenant_id == tenant_id,
                    DatedShiftInstance.employee_id.in_(employee_ids),
                    DatedShiftInstance.calendar_date >= window_start,
                    DatedShiftInstance.calendar_date <= today,
                    DatedShiftInstance.is_rest_day.is_(False),
                    DatedShiftInstance.is_published.is_(True),
                    DatedShiftInstance.status.notin_(("REST_DAY", "CANCELLED_PAID")),
                )
            )
        )
        shifts = [
            WorkShift(
                employee_id=str(instance.employee_id),
                calendar_date=instance.calendar_date,
                start=shift_start(instance.calendar_date, list(instance.sessions or []), IST),
            )
            for instance in instances
        ]

    punches = [
        PunchMark(
            employee_id=str(punch.employee_id),
            punch_time=punch.punch_time,
            direction=punch.punch_direction or "UNKNOWN",
        )
        for punch in await session.scalars(
            select(PunchEvent).where(
                PunchEvent.tenant_id == tenant_id,
                PunchEvent.status == "ACTIVE",
                PunchEvent.punch_time >= datetime.combine(today, time.min, tzinfo=IST),
                PunchEvent.punch_time < datetime.combine(today + timedelta(days=1), time.min, tzinfo=IST),
            )
        )
        if punch.employee_id in set(employee_ids)
    ]

    days = [
        DayMark(
            employee_id=str(record.employee_id),
            calendar_date=record.calendar_date,
            status=record.status,
            late_minutes=record.late_minutes,
        )
        for record in await session.scalars(
            select(AttendanceDailyRecord).where(
                AttendanceDailyRecord.tenant_id == tenant_id,
                AttendanceDailyRecord.calendar_date >= window_start,
                AttendanceDailyRecord.calendar_date <= today,
            )
        )
        if record.employee_id in set(employee_ids)
    ]

    excused = {
        str(request.employee_id)
        for request in await session.scalars(
            select(LeaveRequest).where(
                LeaveRequest.tenant_id == tenant_id,
                LeaveRequest.status == "APPROVED",
                LeaveRequest.start_date <= today,
                LeaveRequest.end_date >= today,
            )
        )
        if request.employee_id in set(employee_ids)
    }
    holiday_branches = {
        holiday.branch_id
        for holiday in await session.scalars(
            select(Holiday).where(
                Holiday.tenant_id == tenant_id,
                Holiday.calendar_date == today,
                Holiday.deleted_at.is_(None),
            )
        )
    }
    excused.update(
        str(employee.id) for employee in employees if employee.branch_id in holiday_branches
    )

    cards = classify_live_board(people, shifts, punches, days, excused, moment, today)
    return LiveBoardRead(
        as_of=moment,
        in_count=sum(1 for card in cards if card.bucket == "IN"),
        late_count=sum(1 for card in cards if card.bucket == "LATE"),
        missing_count=sum(1 for card in cards if card.bucket == "MISSING"),
        absent_3_day_count=sum(1 for card in cards if card.bucket == "ABSENT_3_DAY"),
        cards=[
            LiveBoardCard(
                employee_id=UUID(card.employee_id),
                employee_code=card.employee_code,
                full_name=card.full_name,
                branch_name=card.branch_name,
                department_name=card.department_name,
                bucket=card.bucket,
                detail=card.detail,
            )
            for card in cards
        ],
    )
