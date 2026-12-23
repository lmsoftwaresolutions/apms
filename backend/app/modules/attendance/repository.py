from collections.abc import Sequence
from datetime import date
from uuid import UUID

from sqlalchemy import and_, func, or_, select, text
from sqlalchemy.ext.asyncio import AsyncSession

from app.models.attendance import AttendanceDailyRecord, AttendanceExplanationTrace
from app.models.rollup_failure import AttendanceRollupFailure
from app.models.shift import ShiftTemplate
from app.models.roster import DatedShiftInstance


async def lock_employee_attendance_day(
    session: AsyncSession,
    tenant_id: UUID,
    employee_id: UUID,
    calendar_date: date,
) -> None:
    """Wait until this transaction is the only writer of one employee-day.

    ``SELECT ... FOR UPDATE`` locks a row only after that row exists. Two
    calculations that both see no row can both insert. The advisory lock is
    taken first, so the second calculation waits, then reads the row the
    first one stored. PostgreSQL releases it when the transaction ends.
    """
    key = f"{tenant_id}:{employee_id}:{calendar_date.isoformat()}"
    await session.execute(
        text("SELECT pg_advisory_xact_lock(hashtextextended(CAST(:key AS text), 0))"),
        {"key": key},
    )


async def find_attendance_record(
    session: AsyncSession,
    tenant_id: UUID,
    employee_id: UUID,
    calendar_date: date,
    *,
    for_update: bool = False,
) -> AttendanceDailyRecord | None:
    stmt = select(AttendanceDailyRecord).where(
        AttendanceDailyRecord.tenant_id == tenant_id,
        AttendanceDailyRecord.employee_id == employee_id,
        AttendanceDailyRecord.calendar_date == calendar_date,
    )
    if for_update:
        # Held together with lock_employee_attendance_day. This waits on a row
        # that is already stored. The advisory lock covers the first insert.
        stmt = stmt.with_for_update()
    result = await session.execute(stmt)
    return result.scalar_one_or_none()


async def get_attendance_record_by_id(
    session: AsyncSession,
    tenant_id: UUID,
    record_id: UUID,
) -> AttendanceDailyRecord | None:
    stmt = select(AttendanceDailyRecord).where(
        AttendanceDailyRecord.tenant_id == tenant_id,
        AttendanceDailyRecord.id == record_id,
    )
    result = await session.execute(stmt)
    return result.scalar_one_or_none()


async def list_attendance_durations(
    session: AsyncSession,
    tenant_id: UUID,
    record_ids: Sequence[UUID],
) -> dict[UUID, tuple[int, int]]:
    if not record_ids:
        return {}
    stmt = select(
        AttendanceDailyRecord.id,
        AttendanceDailyRecord.worked_duration_minutes,
        AttendanceDailyRecord.scheduled_duration_minutes,
    ).where(
        AttendanceDailyRecord.tenant_id == tenant_id,
        AttendanceDailyRecord.id.in_(list(record_ids)),
    )
    rows = (await session.execute(stmt)).all()
    return {row.id: (row.worked_duration_minutes, row.scheduled_duration_minutes) for row in rows}


async def get_trace_by_record_id(
    session: AsyncSession,
    tenant_id: UUID,
    record_id: UUID,
) -> AttendanceExplanationTrace | None:
    stmt = (
        select(AttendanceExplanationTrace)
        .where(
            AttendanceExplanationTrace.tenant_id == tenant_id,
            AttendanceExplanationTrace.attendance_record_id == record_id,
        )
        .order_by(AttendanceExplanationTrace.evaluated_at.desc())
        .limit(1)
    )
    result = await session.execute(stmt)
    return result.scalar_one_or_none()


async def list_traces_by_record_ids(
    session: AsyncSession,
    tenant_id: UUID,
    record_ids: Sequence[UUID],
) -> dict[UUID, AttendanceExplanationTrace]:
    """Batch-fetch the latest explanation trace for each record id (no N+1)."""
    if not record_ids:
        return {}
    stmt = (
        select(AttendanceExplanationTrace)
        .where(
            AttendanceExplanationTrace.tenant_id == tenant_id,
            AttendanceExplanationTrace.attendance_record_id.in_(list(record_ids)),
        )
        .order_by(
            AttendanceExplanationTrace.attendance_record_id,
            AttendanceExplanationTrace.evaluated_at.desc(),
        )
    )
    result = await session.execute(stmt)
    rows = result.scalars().all()
    traces: dict[UUID, AttendanceExplanationTrace] = {}
    for row in rows:
        if row.attendance_record_id not in traces:
            traces[row.attendance_record_id] = row
    return traces


async def list_shift_instances_for_records(
    session: AsyncSession,
    tenant_id: UUID,
    instance_ids: Sequence[UUID],
) -> dict[UUID, tuple[UUID | None, str | None, str | None]]:
    """Batch-fetch DatedShiftInstance joined with ShiftTemplate (no N+1, tenant-scoped).

    Returns a map of dated_shift_instance_id ->
    (shift_template_id, shift_code, shift_name). Missing/null templates yield
    (shift_template_id, None, None).
    """
    if not instance_ids:
        return {}
    stmt = (
        select(
            DatedShiftInstance.id,
            DatedShiftInstance.shift_template_id,
            ShiftTemplate.code,
            ShiftTemplate.name,
        )
        .join(
            ShiftTemplate,
            and_(
                ShiftTemplate.tenant_id == DatedShiftInstance.tenant_id,
                ShiftTemplate.id == DatedShiftInstance.shift_template_id,
            ),
            isouter=True,
        )
        .where(
            DatedShiftInstance.tenant_id == tenant_id,
            DatedShiftInstance.id.in_(list(instance_ids)),
        )
    )
    rows = (await session.execute(stmt)).all()
    return {
        row.id: (row.shift_template_id, row.code, row.name)
        for row in rows
    }


async def save_attendance_record(
    session: AsyncSession,
    record: AttendanceDailyRecord,
) -> AttendanceDailyRecord:
    session.add(record)
    await session.flush()
    return record


async def save_explanation_trace(
    session: AsyncSession,
    trace: AttendanceExplanationTrace,
) -> AttendanceExplanationTrace:
    # Strictly append-only audit trace (Invariant 4, ATT-09)
    session.add(trace)
    await session.flush()
    return trace


async def list_attendance_records(
    session: AsyncSession,
    tenant_id: UUID,
    employee_id: UUID | None = None,
    start_date: date | None = None,
    end_date: date | None = None,
    anomalies_only: bool = False,
) -> Sequence[AttendanceDailyRecord]:
    stmt = select(AttendanceDailyRecord).where(AttendanceDailyRecord.tenant_id == tenant_id)
    if employee_id is not None:
        stmt = stmt.where(AttendanceDailyRecord.employee_id == employee_id)
    if start_date is not None:
        stmt = stmt.where(AttendanceDailyRecord.calendar_date >= start_date)
    if end_date is not None:
        stmt = stmt.where(AttendanceDailyRecord.calendar_date <= end_date)
    if anomalies_only:
        stmt = stmt.where(
            or_(
                AttendanceDailyRecord.status == "NEEDS_REVIEW",
                AttendanceDailyRecord.is_single_punch.is_(True),
                and_(
                    AttendanceDailyRecord.anomaly_code.is_not(None),
                    AttendanceDailyRecord.anomaly_code != "",
                ),
            )
        )
    stmt = stmt.order_by(AttendanceDailyRecord.calendar_date.desc())
    result = await session.execute(stmt)
    return result.scalars().all()


async def find_rollup_failure(
    session: AsyncSession,
    tenant_id: UUID,
    employee_id: UUID,
    calendar_date: date,
    error_title: str,
) -> AttendanceRollupFailure | None:
    stmt = select(AttendanceRollupFailure).where(
        AttendanceRollupFailure.tenant_id == tenant_id,
        AttendanceRollupFailure.employee_id == employee_id,
        AttendanceRollupFailure.calendar_date == calendar_date,
        AttendanceRollupFailure.error_title == error_title,
    )
    return await session.scalar(stmt)


async def list_rollup_failures(
    session: AsyncSession,
    tenant_id: UUID,
    limit: int = 100,
) -> Sequence[AttendanceRollupFailure]:
    stmt = (
        select(AttendanceRollupFailure)
        .where(AttendanceRollupFailure.tenant_id == tenant_id)
        .order_by(AttendanceRollupFailure.created_at.desc())
        .limit(limit)
    )
    result = await session.execute(stmt)
    return result.scalars().all()


async def count_prior_late_days_in_month(
    session: AsyncSession,
    tenant_id: UUID,
    employee_id: UUID,
    calendar_date: date,
) -> int:
    first_of_month = date(calendar_date.year, calendar_date.month, 1)
    stmt = (
        select(func.count(AttendanceDailyRecord.id))
        .where(
            AttendanceDailyRecord.tenant_id == tenant_id,
            AttendanceDailyRecord.employee_id == employee_id,
            AttendanceDailyRecord.calendar_date >= first_of_month,
            AttendanceDailyRecord.calendar_date < calendar_date,
            AttendanceDailyRecord.late_minutes > 0,
        )
    )
    result = await session.execute(stmt)
    return result.scalar_one() or 0



