from datetime import UTC, date, datetime, timedelta
from decimal import Decimal
from uuid import UUID, uuid4

from sqlalchemy.exc import IntegrityError
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.errors import ProblemError
from app.models.leave import Holiday, LeaveRequest, LeaveTransaction, LeaveType
from app.modules.branches import repository as branch_repo
from app.modules.employees.repository import get_employee_by_id
from app.modules.leave.ledger import (
    balance,
    choose_sandwich_leave_type,
    request_span,
    sandwich_outstanding,
    sandwiched_dates,
    split_shortfall,
)
from app.modules.leave.repository import (
    delete_leave_type_row,
    get_holiday,
    get_leave_type,
    get_request,
    insert_holiday,
    insert_leave_type,
    insert_request,
    insert_transaction,
    list_holidays,
    list_leave_types,
    list_transactions,
)


async def create_leave_type(
    session: AsyncSession,
    tenant_id: UUID,
    code: str,
    name: str,
    allow_negative_balance: bool,
    sandwich_enabled: bool,
    is_paid: bool = True,
) -> LeaveType:
    row = LeaveType(
        id=uuid4(),
        tenant_id=tenant_id,
        code=code.strip().upper(),
        name=name.strip(),
        allow_negative_balance=allow_negative_balance,
        sandwich_enabled=sandwich_enabled,
        is_paid=is_paid,
    )
    try:
        return await insert_leave_type(session, row)
    except IntegrityError as exc:
        raise ProblemError(409, "Duplicate leave type", "A leave type with this code already exists.") from exc


async def update_leave_type(
    session: AsyncSession,
    tenant_id: UUID,
    leave_type_id: UUID,
    *,
    code: str | None = None,
    name: str | None = None,
    allow_negative_balance: bool | None = None,
    sandwich_enabled: bool | None = None,
    is_paid: bool | None = None,
) -> LeaveType:
    row = await get_leave_type(session, tenant_id, leave_type_id)
    if row is None:
        raise ProblemError(404, "Leave type not found", "The leave type is not in this tenant.")
    if code is not None:
        row.code = code.strip().upper()
    if name is not None:
        row.name = name.strip()
    if allow_negative_balance is not None:
        row.allow_negative_balance = allow_negative_balance
    if sandwich_enabled is not None:
        row.sandwich_enabled = sandwich_enabled
    if is_paid is not None:
        row.is_paid = is_paid
    try:
        await session.flush()
    except IntegrityError as exc:
        raise ProblemError(409, "Duplicate leave type", "A leave type with this code already exists.") from exc
    return row


async def delete_leave_type(session: AsyncSession, tenant_id: UUID, leave_type_id: UUID) -> None:
    row = await get_leave_type(session, tenant_id, leave_type_id)
    if row is None:
        raise ProblemError(404, "Leave type not found", "The leave type is not in this tenant.")
    try:
        await delete_leave_type_row(session, row)
    except IntegrityError as exc:
        raise ProblemError(
            409,
            "Leave type in use",
            "Cannot delete a leave type that is referenced by requests, balances, or policies.",
        ) from exc


async def create_holiday(
    session: AsyncSession, tenant_id: UUID, branch_id: UUID, calendar_date: date, name: str, is_paid: bool = True
) -> Holiday:
    branch = await branch_repo.get_branch_by_id(session, tenant_id, branch_id)
    if branch is None:
        raise ProblemError(400, "Invalid branch", "Branch does not exist in this tenant.")
    if not branch.is_active:
        raise ProblemError(400, "Inactive branch", "Cannot add a holiday to a deactivated branch.")
    row = Holiday(
        id=uuid4(),
        tenant_id=tenant_id,
        branch_id=branch_id,
        calendar_date=calendar_date,
        name=name.strip(),
        is_paid=is_paid,
        updated_at=datetime.now(UTC),
        deleted_at=None,
    )
    try:
        return await insert_holiday(session, row)
    except IntegrityError as exc:
        raise ProblemError(409, "Duplicate holiday", "A holiday already exists for this branch and date.") from exc


async def update_holiday(
    session: AsyncSession,
    tenant_id: UUID,
    holiday_id: UUID,
    *,
    branch_id: UUID | None = None,
    calendar_date: date | None = None,
    name: str | None = None,
    is_paid: bool | None = None,
) -> Holiday:
    row = await get_holiday(session, tenant_id, holiday_id)
    if row is None:
        raise ProblemError(404, "Holiday not found", "The holiday is not in this tenant.")
    previous_branch = row.branch_id
    previous_date = row.calendar_date
    previous_name = row.name
    previous_paid = row.is_paid
    if branch_id is not None:
        branch = await branch_repo.get_branch_by_id(session, tenant_id, branch_id)
        if branch is None:
            raise ProblemError(400, "Invalid branch", "Branch does not exist in this tenant.")
        if not branch.is_active:
            raise ProblemError(400, "Inactive branch", "Cannot assign a holiday to a deactivated branch.")
        row.branch_id = branch_id
    if calendar_date is not None:
        row.calendar_date = calendar_date
    if name is not None:
        row.name = name.strip()
    if is_paid is not None:
        row.is_paid = is_paid
    now = datetime.now(UTC)
    moved = row.branch_id != previous_branch or row.calendar_date != previous_date
    if moved:
        session.add(
            Holiday(
                id=uuid4(),
                tenant_id=tenant_id,
                branch_id=previous_branch,
                calendar_date=previous_date,
                name=previous_name,
                is_paid=previous_paid,
                updated_at=now,
                deleted_at=now,
            )
        )
    row.updated_at = now
    try:
        await session.flush()
    except IntegrityError as exc:
        raise ProblemError(409, "Duplicate holiday", "A holiday already exists for this branch and date.") from exc
    return row


async def delete_holiday(session: AsyncSession, tenant_id: UUID, holiday_id: UUID) -> None:
    row = await get_holiday(session, tenant_id, holiday_id)
    if row is None:
        raise ProblemError(404, "Holiday not found", "The holiday is not in this tenant.")
    now = datetime.now(UTC)
    row.deleted_at = now
    row.updated_at = now
    await session.flush()


async def create_leave_request(
    session: AsyncSession,
    tenant_id: UUID,
    employee_id: UUID,
    leave_type_id: UUID,
    start_date: date,
    end_date: date,
    portion: str,
    reason: str,
) -> LeaveRequest:
    employee = await get_employee_by_id(session, tenant_id, employee_id)
    if employee is None:
        raise ProblemError(404, "Employee not found", "The employee is not in this tenant.")
    if not employee.is_active:
        raise ProblemError(400, "Inactive employee", "Cannot credit leave to a deactivated employee.")
    if not employee.is_active:
        raise ProblemError(400, "Inactive employee", "Cannot create a leave request for a deactivated employee.")
    leave_type = await get_leave_type(session, tenant_id, leave_type_id)
    if leave_type is None:
        raise ProblemError(404, "Leave type not found", "The leave type is not in this tenant.")
    try:
        days = request_span(start_date, end_date, portion)
    except ValueError as exc:
        raise ProblemError(422, "Invalid leave span", str(exc)) from exc
    now = datetime.now(UTC)
    row = LeaveRequest(
        id=uuid4(),
        tenant_id=tenant_id,
        employee_id=employee_id,
        leave_type_id=leave_type_id,
        start_date=start_date,
        end_date=end_date,
        portion=portion,
        days=days,
        reason=reason.strip(),
        status="PENDING",
        created_at=now,
        updated_at=now,
    )
    return await insert_request(session, row)


async def credit_leave(
    session: AsyncSession,
    tenant_id: UUID,
    employee_id: UUID,
    leave_type_id: UUID,
    days: Decimal,
    calendar_date: date,
    entry_type: str,
) -> LeaveTransaction:
    if entry_type not in {"ACCRUAL", "CREDIT"}:
        raise ProblemError(422, "Invalid credit", "A credit must be ACCRUAL or CREDIT.")
    if days <= 0:
        raise ProblemError(422, "Invalid days", "Credit days must be positive.")
    employee = await get_employee_by_id(session, tenant_id, employee_id)
    if employee is None:
        raise ProblemError(404, "Employee not found", "The employee is not in this tenant.")
    if not employee.is_active:
        raise ProblemError(400, "Inactive employee", "Cannot credit leave to a deactivated employee.")
    leave_type = await get_leave_type(session, tenant_id, leave_type_id)
    if leave_type is None:
        raise ProblemError(404, "Leave type not found", "The leave type is not in this tenant.")
    row = LeaveTransaction(
        id=uuid4(),
        tenant_id=tenant_id,
        employee_id=employee_id,
        leave_type_id=leave_type_id,
        calendar_date=calendar_date,
        entry_type=entry_type,
        days=days,
        created_at=datetime.now(UTC),
    )
    return await insert_transaction(session, row)


async def employee_balances(session: AsyncSession, tenant_id: UUID, employee_id: UUID) -> list[dict[str, str]]:
    rows = await list_transactions(session, tenant_id, employee_id)
    grouped: dict[UUID, list[tuple[str, Decimal]]] = {}
    for row in rows:
        grouped.setdefault(row.leave_type_id, []).append((row.entry_type, Decimal(row.days)))
    return [
        {"leave_type_id": str(leave_type_id), "balance_days": str(balance(entries))}
        for leave_type_id, entries in grouped.items()
    ]


LATE_PENALTY_MARKER = "LATE_PENALTY"


async def post_late_penalty(
    session: AsyncSession,
    tenant_id: UUID,
    employee_id: UUID,
    leave_type_id: UUID | None,
    calendar_date: date,
    action: str,
) -> str:
    """Post one half-day ledger row for a late penalty. A second run for the same day does nothing."""
    if action not in {"DEDUCT_LEAVE_HALF_DAY", "LOSS_OF_PAY"}:
        return "skipped"
    if leave_type_id is None:
        return "missing_leave_type"
    leave_type = await get_leave_type(session, tenant_id, leave_type_id)
    if leave_type is None:
        return "missing_leave_type"
    existing = [
        row
        for row in await list_transactions(session, tenant_id, employee_id)
        if row.calendar_date == calendar_date and row.source == LATE_PENALTY_MARKER
    ]
    if existing:
        return "already_posted"
    now = datetime.now(UTC)
    requested = Decimal("0.5")
    if action == "LOSS_OF_PAY":
        await insert_transaction(
            session,
            LeaveTransaction(
                id=uuid4(),
                tenant_id=tenant_id,
                employee_id=employee_id,
                leave_type_id=leave_type_id,
                calendar_date=calendar_date,
                entry_type="LOP",
                days=requested,
                session_target=None,
                source=LATE_PENALTY_MARKER,
                created_at=now,
            ),
        )
        return "lop"
    current = balance(
        [
            (item.entry_type, Decimal(item.days))
            for item in await list_transactions(session, tenant_id, employee_id)
            if item.leave_type_id == leave_type_id
        ]
    )
    debit_days, lop_days = split_shortfall(current, requested, leave_type.allow_negative_balance)
    if debit_days > 0:
        await insert_transaction(
            session,
            LeaveTransaction(
                id=uuid4(),
                tenant_id=tenant_id,
                employee_id=employee_id,
                leave_type_id=leave_type_id,
                calendar_date=calendar_date,
                entry_type="DEBIT",
                days=debit_days,
                session_target=None,
                source=LATE_PENALTY_MARKER,
                created_at=now,
            ),
        )
    if lop_days > 0:
        await insert_transaction(
            session,
            LeaveTransaction(
                id=uuid4(),
                tenant_id=tenant_id,
                employee_id=employee_id,
                leave_type_id=leave_type_id,
                calendar_date=calendar_date,
                entry_type="LOP",
                days=lop_days,
                session_target=None,
                source=LATE_PENALTY_MARKER,
                created_at=now,
            ),
        )
    return "debited" if debit_days > 0 else "lop"


async def review_leave_request(
    session: AsyncSession,
    tenant_id: UUID,
    request_id: UUID,
    approver_user_id: UUID,
    approve: bool,
    comment: str | None = None,
) -> LeaveRequest:
    row = await get_request(session, tenant_id, request_id)
    if row is None:
        raise ProblemError(404, "Leave request not found", "The request is not in this tenant.")
    if row.status != "PENDING":
        raise ProblemError(409, "Leave request is closed", "Only a pending request can be reviewed.")
    now = datetime.now(UTC)
    row.approver_user_id = approver_user_id
    row.approver_comment = comment.strip() if comment and comment.strip() else None
    row.updated_at = now
    if not approve:
        row.status = "REJECTED"
        await session.flush()
        return row
    leave_type = await get_leave_type(session, tenant_id, row.leave_type_id)
    if leave_type is None:
        raise ProblemError(404, "Leave type not found", "The leave type is not in this tenant.")
    if not leave_type.is_paid:
        debit_days, lop_days = Decimal("0"), Decimal(row.days)
    else:
        current = balance(
            [
                (item.entry_type, Decimal(item.days))
                for item in await list_transactions(session, tenant_id, row.employee_id)
                if item.leave_type_id == row.leave_type_id
            ]
        )
        debit_days, lop_days = split_shortfall(current, Decimal(row.days), leave_type.allow_negative_balance)
    session_target = row.portion if row.portion in {"FIRST_HALF", "SECOND_HALF"} else None
    if debit_days > 0:
        await insert_transaction(
            session,
            LeaveTransaction(
                id=uuid4(),
                tenant_id=tenant_id,
                employee_id=row.employee_id,
                leave_type_id=row.leave_type_id,
                request_id=row.id,
                calendar_date=row.start_date,
                entry_type="DEBIT",
                days=debit_days,
                session_target=session_target,
                created_at=now,
            ),
        )
    if lop_days > 0:
        await insert_transaction(
            session,
            LeaveTransaction(
                id=uuid4(),
                tenant_id=tenant_id,
                employee_id=row.employee_id,
                leave_type_id=row.leave_type_id,
                request_id=row.id,
                calendar_date=row.start_date,
                entry_type="LOP",
                days=lop_days,
                session_target=session_target,
                created_at=now,
            ),
        )
    row.status = "APPROVED"
    await session.flush()
    return row


SANDWICH_SOURCE = "SANDWICH"
SANDWICH_LOOKAROUND_DAYS = 45


async def _build_sandwich_days(
    session: AsyncSession,
    tenant_id: UUID,
    employee_id: UUID,
    start: date,
    end: date,
) -> tuple[list[tuple[date, str, str]], object | None]:
    """Build the (calendar_date, kind, status) table for the sandwich window.

    A WORK day with no attendance record is "UNKNOWN" and is never treated as
    ABSENT. Returns ``(days, employee)`` where ``employee`` is None when the
    employee does not exist.
    """
    employee = await get_employee_by_id(session, tenant_id, employee_id)
    if employee is None:
        return [], None

    from app.modules.attendance.repository import list_attendance_records
    from app.modules.roster.repository import list_dated_shift_instances

    shifts = await list_dated_shift_instances(
        session,
        tenant_id,
        employee_id=employee_id,
        start_date=start,
        end_date=end,
        published_only=True,
    )
    rest_dates = {row.calendar_date for row in shifts if row.is_rest_day or row.status == "REST_DAY"}
    holidays = await list_holidays(session, tenant_id, employee.branch_id, start, end)
    holiday_dates = {row.calendar_date for row in holidays}
    records = await list_attendance_records(
        session, tenant_id, employee_id=employee_id, start_date=start, end_date=end
    )
    status_by_date = {row.calendar_date: row.status for row in records}
    from app.modules.leave.repository import approved_leave_marks

    marks = await approved_leave_marks(session, tenant_id, start, end)
    leave_dates: set[date] = set()
    for request, _leave_type in marks:
        if request.employee_id != employee_id:
            continue
        cursor = max(request.start_date, start)
        last = min(request.end_date, end)
        while cursor <= last:
            leave_dates.add(cursor)
            cursor += timedelta(days=1)

    days: list[tuple[date, str, str]] = []
    cursor = start
    while cursor <= end:
        if cursor in holiday_dates:
            kind = "HOLIDAY"
        elif cursor in rest_dates:
            kind = "WEEKLY_OFF"
        else:
            kind = "WORK"
        if cursor in leave_dates:
            status = "LEAVE"
        elif kind == "WORK":
            status = status_by_date.get(cursor, "UNKNOWN")
        else:
            status = ""
        days.append((cursor, kind, status))
        cursor += timedelta(days=1)
    return days, employee


def _sandwich_window_rows(
    transactions: list[LeaveTransaction],
    start: date,
    end: date,
) -> dict[tuple[UUID, date], list[LeaveTransaction]]:
    grouped: dict[tuple[UUID, date], list[LeaveTransaction]] = {}
    for row in transactions:
        if row.source != SANDWICH_SOURCE or row.calendar_date is None:
            continue
        if start <= row.calendar_date <= end:
            grouped.setdefault((row.leave_type_id, row.calendar_date), []).append(row)
    return grouped


async def _post_sandwich_entry(
    session: AsyncSession,
    tenant_id: UUID,
    employee_id: UUID,
    leave_type_id: UUID,
    calendar_date: date,
    entry_type: str,
    days: Decimal,
    created_at: datetime,
) -> LeaveTransaction:
    return await insert_transaction(
        session,
        LeaveTransaction(
            id=uuid4(),
            tenant_id=tenant_id,
            employee_id=employee_id,
            leave_type_id=leave_type_id,
            calendar_date=calendar_date,
            entry_type=entry_type,
            days=days,
            source=SANDWICH_SOURCE,
            created_at=created_at,
        ),
    )


async def _reconcile_sandwich_window(
    session: AsyncSession,
    tenant_id: UUID,
    employee_id: UUID,
    start: date,
    end: date,
) -> tuple[list[date], list[date]]:
    """Reconcile SANDWICH lines across ``[start, end]``.

    A rest or holiday day that is no longer sandwiched is reversed by a new
    CREDIT (and a LOP_REVERSAL when the original charge was loss of pay). The
    original debit stays in the ledger. Debits are then posted for newly
    sandwiched dates that have no open charge. A WORK day with no attendance
    record ("UNKNOWN") is never treated as ABSENT, so it never bounds a gap.

    Returns ``(posted_dates, reversed_dates)``.
    """
    types = [row for row in await list_leave_types(session, tenant_id) if row.sandwich_enabled]
    if not types:
        return [], []
    days, employee = await _build_sandwich_days(session, tenant_id, employee_id, start, end)
    if employee is None:
        return [], []

    sandwiched = set(sandwiched_dates(days))
    transactions = await list_transactions(session, tenant_id, employee_id)
    now = datetime.now(UTC)
    reversed_dates: list[date] = []
    seen_reversed: set[date] = set()
    for (leave_type_id, gap_date), rows in _sandwich_window_rows(transactions, start, end).items():
        if gap_date in sandwiched:
            continue
        debit_days, lop_days = sandwich_outstanding([(row.entry_type, Decimal(row.days)) for row in rows])
        if debit_days <= 0 and lop_days <= 0:
            continue
        if debit_days > 0:
            transactions.append(
                await _post_sandwich_entry(
                    session,
                    tenant_id,
                    employee_id,
                    leave_type_id,
                    gap_date,
                    "CREDIT",
                    debit_days,
                    now,
                )
            )
        if lop_days > 0:
            transactions.append(
                await _post_sandwich_entry(
                    session,
                    tenant_id,
                    employee_id,
                    leave_type_id,
                    gap_date,
                    "LOP_REVERSAL",
                    lop_days,
                    now,
                )
            )
        if gap_date not in seen_reversed:
            seen_reversed.add(gap_date)
            reversed_dates.append(gap_date)

    balances = {
        leave_type.id: balance(
            [
                (item.entry_type, Decimal(item.days))
                for item in transactions
                if item.leave_type_id == leave_type.id
            ]
        )
        for leave_type in types
    }
    chosen_id = choose_sandwich_leave_type(
        [(str(leave_type.id), balances[leave_type.id], leave_type.allow_negative_balance) for leave_type in types]
    )
    if chosen_id is None:
        return [], reversed_dates
    leave_type = next(row for row in types if str(row.id) == chosen_id)
    current = balances[leave_type.id]

    existing: set[date] = set()
    for (_leave_type_id, gap_date), rows in _sandwich_window_rows(transactions, start, end).items():
        if gap_date not in sandwiched:
            continue
        debit_days, lop_days = sandwich_outstanding([(row.entry_type, Decimal(row.days)) for row in rows])
        if debit_days > 0 or lop_days > 0:
            existing.add(gap_date)
    posted: list[date] = []
    for gap_date in sorted(sandwiched):
        if gap_date in existing:
            continue
        debit_days, lop_days = split_shortfall(current, Decimal("1"), leave_type.allow_negative_balance)
        if debit_days > 0:
            await insert_transaction(
                session,
                LeaveTransaction(
                    id=uuid4(),
                    tenant_id=tenant_id,
                    employee_id=employee_id,
                    leave_type_id=leave_type.id,
                    calendar_date=gap_date,
                    entry_type="DEBIT",
                    days=debit_days,
                    source=SANDWICH_SOURCE,
                    created_at=now,
                ),
            )
            current -= debit_days
        if lop_days > 0:
            await insert_transaction(
                session,
                LeaveTransaction(
                    id=uuid4(),
                    tenant_id=tenant_id,
                    employee_id=employee_id,
                    leave_type_id=leave_type.id,
                    calendar_date=gap_date,
                    entry_type="LOP",
                    days=lop_days,
                    source=SANDWICH_SOURCE,
                    created_at=now,
                ),
            )
        posted.append(gap_date)
    return posted, reversed_dates


async def post_sandwich_gap(
    session: AsyncSession,
    tenant_id: UUID,
    employee_id: UUID,
    calendar_date: date,
) -> list[date]:
    """Debit leave for weekly offs and holidays between two stored absences.

    A day with no attendance record is not treated as absent. An approved leave
    on either side does not sandwich the gap. A charge that no longer sits in a
    gap is reversed with a new ledger line. The original debit stays.
    """
    start = calendar_date - timedelta(days=SANDWICH_LOOKAROUND_DAYS)
    end = calendar_date + timedelta(days=SANDWICH_LOOKAROUND_DAYS)
    posted, _reversed = await _reconcile_sandwich_window(session, tenant_id, employee_id, start, end)
    return posted


async def reverse_sandwich_gap(
    session: AsyncSession,
    tenant_id: UUID,
    employee_id: UUID,
    calendar_date: date,
) -> list[date]:
    """Post reversing lines for sandwich charges around ``calendar_date``.

    Used when that day is no longer an absent bound (for example it was
    recalculated from ABSENT to PRESENT). The original debit stays, and a
    CREDIT brings the balance back.
    """
    start = calendar_date - timedelta(days=SANDWICH_LOOKAROUND_DAYS)
    end = calendar_date + timedelta(days=SANDWICH_LOOKAROUND_DAYS)
    _posted, reversed_dates = await _reconcile_sandwich_window(session, tenant_id, employee_id, start, end)
    return reversed_dates
