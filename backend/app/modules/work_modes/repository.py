import calendar
from datetime import date, timedelta
from decimal import Decimal
from uuid import UUID

from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.models.work_mode import WorkModeRequest

WEEKDAY_INDEX: dict[str, int] = {
    "MONDAY": 0,
    "TUESDAY": 1,
    "WEDNESDAY": 2,
    "THURSDAY": 3,
    "FRIDAY": 4,
    "SATURDAY": 5,
    "SUNDAY": 6,
}


def week_bounds(target_date: date, week_start_day: str = "MONDAY") -> tuple[date, date]:
    """Return inclusive (week_start, week_end) for target_date using the configured start weekday."""
    start_idx = WEEKDAY_INDEX.get(week_start_day.upper(), 0)
    offset = (target_date.weekday() - start_idx) % 7
    week_start = target_date - timedelta(days=offset)
    return week_start, week_start + timedelta(days=6)


async def insert_work_mode_request(session: AsyncSession, row: WorkModeRequest) -> WorkModeRequest:
    session.add(row)
    await session.flush()
    return row


async def get_work_mode_request(
    session: AsyncSession,
    tenant_id: UUID,
    request_id: UUID,
) -> WorkModeRequest | None:
    stmt = select(WorkModeRequest).where(
        WorkModeRequest.tenant_id == tenant_id,
        WorkModeRequest.id == request_id,
    )
    res = await session.execute(stmt)
    return res.scalar_one_or_none()


async def get_work_mode_by_date_session(
    session: AsyncSession,
    tenant_id: UUID,
    employee_id: UUID,
    calendar_date: date,
    session_target: str,
) -> WorkModeRequest | None:
    stmt = select(WorkModeRequest).where(
        WorkModeRequest.tenant_id == tenant_id,
        WorkModeRequest.employee_id == employee_id,
        WorkModeRequest.calendar_date == calendar_date,
        WorkModeRequest.session_target == session_target,
        WorkModeRequest.status != "REJECTED",
    )
    res = await session.execute(stmt)
    return res.scalar_one_or_none()


async def list_open_work_modes_for_date(
    session: AsyncSession,
    tenant_id: UUID,
    employee_id: UUID,
    calendar_date: date,
) -> list[WorkModeRequest]:
    stmt = select(WorkModeRequest).where(
        WorkModeRequest.tenant_id == tenant_id,
        WorkModeRequest.employee_id == employee_id,
        WorkModeRequest.calendar_date == calendar_date,
        WorkModeRequest.status != "REJECTED",
    )
    res = await session.execute(stmt)
    return list(res.scalars().all())


async def list_work_mode_requests(
    session: AsyncSession,
    tenant_id: UUID,
    employee_id: UUID | None = None,
    status: str | None = None,
    calendar_date: date | None = None,
    start_date: date | None = None,
    end_date: date | None = None,
) -> list[WorkModeRequest]:
    stmt = select(WorkModeRequest).where(WorkModeRequest.tenant_id == tenant_id)
    if employee_id is not None:
        stmt = stmt.where(WorkModeRequest.employee_id == employee_id)
    if status is not None:
        stmt = stmt.where(WorkModeRequest.status == status)
    if calendar_date is not None:
        stmt = stmt.where(WorkModeRequest.calendar_date == calendar_date)
    if start_date is not None:
        stmt = stmt.where(WorkModeRequest.calendar_date >= start_date)
    if end_date is not None:
        stmt = stmt.where(WorkModeRequest.calendar_date <= end_date)
    stmt = stmt.order_by(WorkModeRequest.calendar_date.desc(), WorkModeRequest.created_at.desc())
    res = await session.execute(stmt)
    return list(res.scalars().all())


async def count_approved_wfh_days_in_range(
    session: AsyncSession,
    tenant_id: UUID,
    employee_id: UUID,
    start_date: date,
    end_date: date,
) -> Decimal:
    """Sum approved WFH days in [start_date, end_date].

    FULL counts as 1.0, FIRST_HALF / SECOND_HALF count as 0.5 each, capped at 1.0 per date.
    """
    stmt = select(WorkModeRequest.calendar_date, WorkModeRequest.session_target).where(
        WorkModeRequest.tenant_id == tenant_id,
        WorkModeRequest.employee_id == employee_id,
        WorkModeRequest.work_mode == "WFH",
        WorkModeRequest.status == "APPROVED",
        WorkModeRequest.calendar_date >= start_date,
        WorkModeRequest.calendar_date <= end_date,
    )
    res = await session.execute(stmt)
    per_day: dict[date, Decimal] = {}
    for cal_date, target in res.all():
        weight = Decimal("1.0") if target == "FULL" else Decimal("0.5")
        per_day[cal_date] = min(Decimal("1.0"), per_day.get(cal_date, Decimal("0")) + weight)
    return sum(per_day.values(), Decimal("0"))


async def count_approved_wfh_days_in_week(
    session: AsyncSession,
    tenant_id: UUID,
    employee_id: UUID,
    target_date: date,
    week_start_day: str = "MONDAY",
) -> Decimal:
    start_date, end_date = week_bounds(target_date, week_start_day)
    return await count_approved_wfh_days_in_range(session, tenant_id, employee_id, start_date, end_date)


async def count_approved_wfh_days_in_month(
    session: AsyncSession,
    tenant_id: UUID,
    employee_id: UUID,
    year: int,
    month: int,
) -> Decimal:
    last_day = calendar.monthrange(year, month)[1]
    start_date = date(year, month, 1)
    end_date = date(year, month, last_day)
    return await count_approved_wfh_days_in_range(session, tenant_id, employee_id, start_date, end_date)


async def list_approved_work_modes(
    session: AsyncSession,
    tenant_id: UUID,
    employee_id: UUID,
    calendar_date: date,
) -> list[WorkModeRequest]:
    stmt = (
        select(WorkModeRequest)
        .where(
            WorkModeRequest.tenant_id == tenant_id,
            WorkModeRequest.employee_id == employee_id,
            WorkModeRequest.calendar_date == calendar_date,
            WorkModeRequest.status == "APPROVED",
        )
        .order_by(WorkModeRequest.created_at.desc())
    )
    res = await session.execute(stmt)
    return list(res.scalars().all())
