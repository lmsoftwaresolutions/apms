from datetime import date, datetime, timedelta, timezone
from typing import Any
from uuid import UUID, uuid4

from decimal import Decimal

from sqlalchemy import select
from sqlalchemy.exc import IntegrityError
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.errors import ProblemError
from app.core.time import ist_today
from app.models.employee import Employee
from app.models.roster import DatedShiftInstance, RosterPattern
from app.models.shift import ShiftTemplate
from app.modules.branches import repository as branch_repo
from app.modules.departments import repository as dept_repo
from app.modules.employees import repository as employee_repo
from app.modules.roster.repository import (
    create_roster_pattern,
    get_dated_shift_instance_by_employee_and_date,
    get_dated_shift_instance_by_id,
    get_roster_pattern_by_code,
    get_roster_pattern_by_id,
    list_dated_shift_instances,
    list_roster_patterns,
    resolve_user_display_names,
    save_dated_shift_instance,
)
from app.modules.roster.schemas import (
    AdHocOverrideRequest,
    CancelShiftRequest,
    DatedShiftInstanceRead,
    MaterializeRosterRequest,
    MaterializeRosterResponse,
    PublishRosterRequest,
    PublishRosterResponse,
    RosterPatternCreate,
    RosterPatternRead,
)
from app.modules.shifts.repository import get_shift_template_by_id


def _snapshot_template_sessions(template: ShiftTemplate) -> list[dict[str, Any]]:
    return [
        {
            "session_order": s.session_order,
            "name": s.name,
            "start_time": s.start_time.strftime("%H:%M:%S"),
            "end_time": s.end_time.strftime("%H:%M:%S"),
            "pre_window_minutes": s.pre_window_minutes,
            "post_window_minutes": s.post_window_minutes,
            "min_presence_ratio": format(Decimal(s.min_presence_ratio), "f"),
            "break_duration_minutes": s.break_duration_minutes,
            "is_overnight": s.is_overnight,
        }
        for s in template.sessions
    ]


def _validate_day_mapping(payload: RosterPatternCreate) -> None:
    indices = [m.day_index for m in payload.day_shift_mapping]
    if any(i >= payload.cycle_length_days for i in indices):
        raise ProblemError(
            422,
            "Invalid day_index",
            f"All day_index values must be < cycle_length_days ({payload.cycle_length_days}).",
        )
    if len(set(indices)) != len(indices):
        raise ProblemError(
            422,
            "Duplicate day_index",
            "Each day_index must appear exactly once in day_shift_mapping.",
        )


async def _validate_employees_in_tenant(
    session: AsyncSession,
    tenant_id: UUID,
    employee_ids: list[UUID],
) -> None:
    found = await employee_repo.list_active_employee_ids(session, tenant_id, employee_ids)
    missing = set(employee_ids) - found
    if missing:
        raise ProblemError(
            404,
            "Employee not found",
            f"{len(missing)} employee id(s) not found in this tenant.",
        )


async def create_pattern(
    session: AsyncSession,
    tenant_id: UUID,
    payload: RosterPatternCreate,
) -> RosterPatternRead:
    _validate_day_mapping(payload)
    for mapping in payload.day_shift_mapping:
        if mapping.shift_template_id is None:
            continue
        template = await get_shift_template_by_id(session, tenant_id, mapping.shift_template_id)
        if template is None:
            raise ProblemError(
                422,
                "Shift template not found",
                "A day in this pattern references a shift template that does not exist in this tenant.",
            )
        if not template.is_active:
            raise ProblemError(
                400,
                "Inactive shift template",
                "Cannot include a deactivated shift template in a roster pattern.",
            )

    existing = await get_roster_pattern_by_code(session, tenant_id, payload.code)
    if existing is not None:
        raise ProblemError(
            409,
            "Roster pattern code conflict",
            f"Roster pattern with code '{payload.code}' already exists.",
        )

    now = datetime.now(timezone.utc)
    pattern = RosterPattern(
        id=uuid4(),
        tenant_id=tenant_id,
        code=payload.code,
        name=payload.name,
        cycle_length_days=payload.cycle_length_days,
        cycle_anchor_date=payload.cycle_anchor_date,
        day_shift_mapping=[m.model_dump(mode="json") for m in payload.day_shift_mapping],
        is_active=True,
        created_at=now,
        updated_at=now,
    )
    try:
        created = await create_roster_pattern(session, tenant_id, pattern)
    except IntegrityError as exc:
        raise ProblemError(
            409,
            "Roster pattern code conflict",
            f"Roster pattern with code '{payload.code}' already exists.",
        ) from exc

    return RosterPatternRead.model_validate(created)


async def get_pattern(
    session: AsyncSession,
    tenant_id: UUID,
    pattern_id: UUID,
) -> RosterPatternRead:
    pattern = await get_roster_pattern_by_id(session, tenant_id, pattern_id)
    if pattern is None:
        raise ProblemError(
            404,
            "Roster pattern not found",
            "No roster pattern with that id exists in this tenant.",
        )
    return RosterPatternRead.model_validate(pattern)


async def list_patterns(
    session: AsyncSession,
    tenant_id: UUID,
) -> list[RosterPatternRead]:
    patterns = await list_roster_patterns(session, tenant_id)
    return [RosterPatternRead.model_validate(p) for p in patterns]


async def materialize_roster(
    session: AsyncSession,
    tenant_id: UUID,
    payload: MaterializeRosterRequest,
    current_user_id: UUID | None = None,
) -> MaterializeRosterResponse:
    if payload.shift_template_id is None and payload.roster_pattern_id is None:
        raise ProblemError(
            422,
            "Missing shift source",
            "Either shift_template_id or roster_pattern_id must be provided.",
        )
    if payload.shift_template_id is not None and payload.roster_pattern_id is not None:
        raise ProblemError(
            422,
            "Conflicting shift sources",
            "Provide either shift_template_id or roster_pattern_id, not both.",
        )

    # Pre-validate that all employee_ids exist in this tenant and are active (DESIGN-06)
    await _validate_employees_in_tenant(session, tenant_id, payload.employee_ids)

    template_cache: dict[UUID, ShiftTemplate] = {}

    # Pre-fetch single template if fixed assignment
    single_template: ShiftTemplate | None = None
    if payload.shift_template_id is not None:
        single_template = await get_shift_template_by_id(session, tenant_id, payload.shift_template_id)
        if single_template is None:
            raise ProblemError(
                404,
                "Shift template not found",
                f"Shift template {payload.shift_template_id} not found in this tenant.",
            )
        if not single_template.is_active:
            raise ProblemError(
                400,
                "Inactive shift template",
                "Cannot materialize roster using a deactivated shift template.",
            )
        template_cache[single_template.id] = single_template

    # Pre-fetch pattern and its referenced templates
    pattern: RosterPattern | None = None
    if payload.roster_pattern_id is not None:
        pattern = await get_roster_pattern_by_id(session, tenant_id, payload.roster_pattern_id)
        if pattern is None:
            raise ProblemError(
                404,
                "Roster pattern not found",
                f"Roster pattern {payload.roster_pattern_id} not found in this tenant.",
            )
        if not pattern.is_active:
            raise ProblemError(
                400,
                "Inactive roster pattern",
                "Cannot materialize roster using a deactivated roster pattern.",
            )
        for m in pattern.day_shift_mapping:
            tid = m.get("shift_template_id")
            if tid:
                t_uuid = UUID(tid) if isinstance(tid, str) else tid
                if t_uuid not in template_cache:
                    t = await get_shift_template_by_id(session, tenant_id, t_uuid)
                    if t is None:
                        raise ProblemError(
                            422,
                            "Shift template not found",
                            "A shift template referenced by this roster pattern no longer exists.",
                        )
                    if not t.is_active:
                        raise ProblemError(
                            400,
                            "Inactive shift template",
                            "Cannot materialize roster using a pattern that references a deactivated shift template.",
                        )
                    template_cache[t_uuid] = t

    total_created = 0
    now = datetime.now(timezone.utc)
    emp_rest_cache: dict[UUID, list[int]] = {}
    branch_off_cache: dict[UUID, list[int]] = {}
    dept_off_cache: dict[UUID, list[int] | None] = {}

    async def _effective_rest_weekdays(employee_id: UUID) -> list[int]:
        if payload.rest_weekdays is not None:
            return payload.rest_weekdays
        if employee_id in emp_rest_cache:
            return emp_rest_cache[employee_id]
        emp = await employee_repo.get_employee_by_id(session, tenant_id, employee_id)
        days: list[int] = []
        if emp is not None:
            if emp.department_id is not None:
                if emp.department_id not in dept_off_cache:
                    dept = await dept_repo.get_department_by_id(session, tenant_id, emp.department_id)
                    dept_off_cache[emp.department_id] = (
                        list(dept.weekly_off_days) if dept is not None and dept.weekly_off_days is not None else None
                    )
                dept_days = dept_off_cache[emp.department_id]
                if dept_days is not None:
                    emp_rest_cache[employee_id] = dept_days
                    return dept_days
            if emp.branch_id is not None:
                if emp.branch_id not in branch_off_cache:
                    branch = await branch_repo.get_branch_by_id(session, tenant_id, emp.branch_id)
                    branch_off_cache[emp.branch_id] = (
                        list(branch.weekly_off_days) if branch is not None and branch.weekly_off_days is not None else []
                    )
                days = branch_off_cache[emp.branch_id]
        emp_rest_cache[employee_id] = days
        return days

    for emp_id in payload.employee_ids:
        employee_rest_weekdays = await _effective_rest_weekdays(emp_id) if single_template is not None else []
        for day_idx in range(payload.days):
            current_date = payload.start_date + timedelta(days=day_idx)

            existing = await get_dated_shift_instance_by_employee_and_date(
                session, tenant_id, emp_id, current_date
            )

            # Ad-hoc overrides and employer cancellations stay on that date.
            if existing is not None and (existing.is_adhoc_modified or existing.status == "CANCELLED_PAID"):
                continue

            target_template_id: UUID | None = None
            is_rest_day = False
            status_val = "SCHEDULED"
            resolution_mode = "DIRECT_ASSIGNMENT"

            if pattern is not None:
                resolution_mode = "ROSTER_PATTERN"
                offset = (current_date - pattern.cycle_anchor_date).days % pattern.cycle_length_days
                mapping_entry = next(
                    (m for m in pattern.day_shift_mapping if m.get("day_index") == offset),
                    None,
                )
                if mapping_entry is None or mapping_entry.get("is_rest_day") or not mapping_entry.get("shift_template_id"):
                    is_rest_day = True
                    status_val = "REST_DAY"
                else:
                    raw_tid = mapping_entry["shift_template_id"]
                    target_template_id = UUID(raw_tid) if isinstance(raw_tid, str) else raw_tid
            elif single_template is not None:
                if employee_rest_weekdays and current_date.weekday() in employee_rest_weekdays:
                    is_rest_day = True
                    status_val = "REST_DAY"
                else:
                    target_template_id = single_template.id

            sessions_snapshot: list[dict[str, Any]] = []
            if not is_rest_day:
                template = template_cache.get(target_template_id) if target_template_id is not None else None
                if template is None:
                    raise ProblemError(
                        422,
                        "Shift template not found",
                        "The shift template for this roster day does not exist in this tenant.",
                    )
                sessions_snapshot = _snapshot_template_sessions(template)

            if existing is not None:
                # Re-materializing hides the row again. The last publish time and
                # publisher stay on the row.
                existing.shift_template_id = target_template_id
                existing.roster_pattern_id = payload.roster_pattern_id
                existing.status = status_val
                existing.resolution_mode = resolution_mode
                existing.sessions = sessions_snapshot
                existing.is_rest_day = is_rest_day
                existing.is_published = False
                existing.modified_by_user_id = current_user_id
                existing.modified_at = now
                existing.updated_at = now
                await save_dated_shift_instance(session, tenant_id, existing)
            else:
                new_instance = DatedShiftInstance(
                    id=uuid4(),
                    tenant_id=tenant_id,
                    employee_id=emp_id,
                    calendar_date=current_date,
                    shift_template_id=target_template_id,
                    roster_pattern_id=payload.roster_pattern_id,
                    status=status_val,
                    resolution_mode=resolution_mode,
                    sessions=sessions_snapshot,
                    is_rest_day=is_rest_day,
                    is_adhoc_modified=False,
                    created_at=now,
                    updated_at=now,
                )
                await save_dated_shift_instance(session, tenant_id, new_instance)

            total_created += 1

    return MaterializeRosterResponse(
        total_materialized=total_created,
        employees_count=len(payload.employee_ids),
        start_date=payload.start_date,
        end_date=payload.start_date + timedelta(days=payload.days - 1),
    )


async def _attach_display_names(
    session: AsyncSession,
    tenant_id: UUID,
    instances: list[DatedShiftInstance],
) -> None:
    user_ids: list[UUID] = []
    for inst in instances:
        if inst.published_by_user_id is not None:
            user_ids.append(inst.published_by_user_id)
        if inst.modified_by_user_id is not None:
            user_ids.append(inst.modified_by_user_id)
    names = await resolve_user_display_names(session, tenant_id, list(set(user_ids)))
    for inst in instances:
        inst.published_by_name = (  # type: ignore[attr-defined]
            names.get(inst.published_by_user_id)
            if inst.published_by_user_id is not None
            else None
        )
        inst.modified_by_name = (  # type: ignore[attr-defined]
            names.get(inst.modified_by_user_id)
            if inst.modified_by_user_id is not None
            else None
        )


async def get_instance(
    session: AsyncSession,
    tenant_id: UUID,
    instance_id: UUID,
) -> DatedShiftInstanceRead:
    instance = await get_dated_shift_instance_by_id(session, tenant_id, instance_id)
    if instance is None:
        raise ProblemError(
            404,
            "Dated shift instance not found",
            "No dated shift instance with that id exists in this tenant.",
        )
    await _attach_display_names(session, tenant_id, [instance])
    return DatedShiftInstanceRead.model_validate(instance)


async def list_instances(
    session: AsyncSession,
    tenant_id: UUID,
    employee_id: UUID | None = None,
    start_date: date | None = None,
    end_date: date | None = None,
    published_only: bool = False,
) -> list[DatedShiftInstanceRead]:
    instances = await list_dated_shift_instances(
        session, tenant_id, employee_id, start_date, end_date, published_only=published_only
    )
    if not instances:
        return []
    await _attach_display_names(session, tenant_id, list(instances))
    return [DatedShiftInstanceRead.model_validate(i) for i in instances]


async def override_shift_instance(
    session: AsyncSession,
    tenant_id: UUID,
    instance_id: UUID,
    payload: AdHocOverrideRequest,
    current_user_id: UUID | None = None,
) -> DatedShiftInstanceRead:
    """N67 supervisor direct override: modifies target date's instance without touching recurring templates."""
    instance = await get_dated_shift_instance_by_id(session, tenant_id, instance_id)
    if instance is None:
        raise ProblemError(
            404,
            "Dated shift instance not found",
            "No dated shift instance with that id exists in this tenant.",
        )

    now = datetime.now(timezone.utc)
    sessions_snapshot: list[dict[str, Any]] = []

    if payload.is_rest_day:
        instance.shift_template_id = None
        instance.status = "REST_DAY"
        instance.is_rest_day = True
        instance.sessions = []
    else:
        if payload.shift_template_id is None:
            raise ProblemError(
                422,
                "Missing shift template",
                "shift_template_id is required when is_rest_day is False.",
            )
        template = await get_shift_template_by_id(session, tenant_id, payload.shift_template_id)
        if template is None:
            raise ProblemError(
                404,
                "Shift template not found",
                f"Shift template {payload.shift_template_id} not found in this tenant.",
            )
        if not template.is_active:
            raise ProblemError(
                400,
                "Inactive shift template",
                "Cannot override a shift instance with a deactivated shift template.",
            )
        sessions_snapshot = _snapshot_template_sessions(template)
        instance.shift_template_id = template.id
        instance.status = "SCHEDULED"
        instance.is_rest_day = False
        instance.sessions = sessions_snapshot

    instance.is_adhoc_modified = True
    instance.resolution_mode = "ADHOC_OVERRIDE"
    instance.modified_by_user_id = current_user_id
    instance.modification_reason = payload.reason
    instance.modified_at = now
    instance.updated_at = now

    saved = await save_dated_shift_instance(session, tenant_id, instance)

    # Only evaluate attendance for published, non-future instances.
    # Draft shifts must not raise 422 (calculate uses published_only=True), and
    # future published shifts must not be marked ABSENT ahead of time.
    if saved.is_published and saved.calendar_date <= ist_today():
        from app.modules.attendance.service import calculate_and_save_daily_attendance

        await calculate_and_save_daily_attendance(
            session=session,
            tenant_id=tenant_id,
            employee_id=saved.employee_id,
            calendar_date=saved.calendar_date,
        )

    await _attach_display_names(session, tenant_id, [saved])
    return DatedShiftInstanceRead.model_validate(saved)


async def sync_weekly_offs_for_scope(
    session: AsyncSession,
    tenant_id: UUID,
    *,
    branch_id: UUID | None = None,
    department_id: UUID | None = None,
) -> int:
    """Sync non-adhoc DIRECT_ASSIGNMENT instances when branch/department weekly_off_days change."""
    if branch_id is None and department_id is None:
        return 0

    stmt = (
        select(DatedShiftInstance, Employee.branch_id, Employee.department_id)
        .join(
            Employee,
            (Employee.tenant_id == DatedShiftInstance.tenant_id)
            & (Employee.id == DatedShiftInstance.employee_id),
        )
        .where(
            DatedShiftInstance.tenant_id == tenant_id,
            DatedShiftInstance.resolution_mode == "DIRECT_ASSIGNMENT",
            DatedShiftInstance.is_adhoc_modified.is_(False),
            DatedShiftInstance.status != "CANCELLED_PAID",
        )
    )
    if department_id is not None:
        stmt = stmt.where(Employee.department_id == department_id)
    elif branch_id is not None:
        stmt = stmt.where(Employee.branch_id == branch_id)

    rows = (await session.execute(stmt)).all()
    if not rows:
        return 0

    by_employee: dict[UUID, list[DatedShiftInstance]] = {}
    emp_scope: dict[UUID, tuple[UUID | None, UUID | None]] = {}
    for inst, row_branch_id, row_dept_id in rows:
        by_employee.setdefault(inst.employee_id, []).append(inst)
        emp_scope[inst.employee_id] = (row_branch_id, row_dept_id)

    branch_off_cache: dict[UUID, set[int]] = {}
    dept_off_cache: dict[UUID, set[int] | None] = {}
    template_cache: dict[UUID, ShiftTemplate | None] = {}
    now = datetime.now(timezone.utc)
    updated_count = 0

    for emp_id, emp_instances in by_employee.items():
        scope = emp_scope[emp_id]
        emp_branch_id: UUID | None = scope[0]
        emp_dept_id: UUID | None = scope[1]
        effective_days: set[int] = set()
        if emp_dept_id is not None:
            if emp_dept_id not in dept_off_cache:
                dept = await dept_repo.get_department_by_id(session, tenant_id, emp_dept_id)
                dept_off_cache[emp_dept_id] = (
                    set(dept.weekly_off_days) if dept is not None and dept.weekly_off_days is not None else None
                )
            dept_days = dept_off_cache[emp_dept_id]
            if dept_days is not None:
                effective_days = dept_days
            elif emp_branch_id is not None:
                if emp_branch_id not in branch_off_cache:
                    branch = await branch_repo.get_branch_by_id(session, tenant_id, emp_branch_id)
                    branch_off_cache[emp_branch_id] = (
                        set(branch.weekly_off_days) if branch is not None and branch.weekly_off_days is not None else set()
                    )
                effective_days = branch_off_cache[emp_branch_id]
        elif emp_branch_id is not None:
            if emp_branch_id not in branch_off_cache:
                branch = await branch_repo.get_branch_by_id(session, tenant_id, emp_branch_id)
                branch_off_cache[emp_branch_id] = (
                    set(branch.weekly_off_days) if branch is not None and branch.weekly_off_days is not None else set()
                )
            effective_days = branch_off_cache[emp_branch_id]

        ref_template_id = next(
            (inst.shift_template_id for inst in emp_instances if not inst.is_rest_day and inst.shift_template_id is not None),
            None,
        )
        ref_template: ShiftTemplate | None = None
        if ref_template_id is not None:
            if ref_template_id not in template_cache:
                template_cache[ref_template_id] = await get_shift_template_by_id(session, tenant_id, ref_template_id)
            ref_template = template_cache[ref_template_id]

        for inst in emp_instances:
            should_be_rest = inst.calendar_date.weekday() in effective_days
            if should_be_rest and not inst.is_rest_day:
                inst.shift_template_id = None
                inst.status = "REST_DAY"
                inst.is_rest_day = True
                inst.sessions = []
                inst.updated_at = now
                updated_count += 1
            elif not should_be_rest and inst.is_rest_day and ref_template is not None:
                inst.shift_template_id = ref_template.id
                inst.status = "SCHEDULED"
                inst.is_rest_day = False
                inst.sessions = _snapshot_template_sessions(ref_template)
                inst.updated_at = now
                updated_count += 1

    if updated_count > 0:
        await session.flush()
    return updated_count


async def cancel_shift_instance(
    session: AsyncSession,
    tenant_id: UUID,
    instance_id: UUID,
    payload: CancelShiftRequest,
    current_user_id: UUID | None = None,
) -> DatedShiftInstanceRead:
    """N66d / ROS-10 employer cancellation: marks instance CANCELLED_PAID.

    Note (DESIGN-01): Employer cancellation does NOT set is_adhoc_modified = True,
    so that cancellation is distinct from N67 supervisor overrides and can be
    re-scheduled/re-materialized.
    """
    instance = await get_dated_shift_instance_by_id(session, tenant_id, instance_id)
    if instance is None:
        raise ProblemError(
            404,
            "Dated shift instance not found",
            "No dated shift instance with that id exists in this tenant.",
        )

    now = datetime.now(timezone.utc)
    instance.status = "CANCELLED_PAID"
    # DO NOT set instance.is_adhoc_modified = True (DESIGN-01)
    instance.modified_by_user_id = current_user_id
    instance.modification_reason = payload.reason
    instance.modified_at = now
    instance.updated_at = now

    saved = await save_dated_shift_instance(session, tenant_id, instance)

    # Only evaluate attendance for published, non-future instances.
    # Draft shifts must not raise 422 (calculate uses published_only=True), and
    # future published shifts must not be marked ABSENT ahead of time.
    if saved.is_published and saved.calendar_date <= ist_today():
        from app.modules.attendance.service import calculate_and_save_daily_attendance

        await calculate_and_save_daily_attendance(
            session=session,
            tenant_id=tenant_id,
            employee_id=saved.employee_id,
            calendar_date=saved.calendar_date,
        )

    await _attach_display_names(session, tenant_id, [saved])
    return DatedShiftInstanceRead.model_validate(saved)


async def _roster_publish_scope(
    session: AsyncSession,
    tenant_id: UUID,
    start_date: date,
    end_date: date,
    employee_ids: list[UUID] | None,
    department_id: UUID | None,
) -> list[DatedShiftInstance]:
    """Existing assigned DatedShiftInstance rows within the date range."""
    stmt = select(DatedShiftInstance).where(
        DatedShiftInstance.tenant_id == tenant_id,
        DatedShiftInstance.calendar_date >= start_date,
        DatedShiftInstance.calendar_date <= end_date,
    )
    if employee_ids:
        stmt = stmt.where(DatedShiftInstance.employee_id.in_(employee_ids))
    if department_id is not None:
        stmt = stmt.join(
            Employee,
            (Employee.tenant_id == DatedShiftInstance.tenant_id)
            & (Employee.id == DatedShiftInstance.employee_id),
        ).where(Employee.department_id == department_id)
    stmt = stmt.order_by(DatedShiftInstance.calendar_date, DatedShiftInstance.employee_id)
    return list((await session.scalars(stmt)).all())


async def publish_roster(
    session: AsyncSession,
    tenant_id: UUID,
    payload: PublishRosterRequest,
    current_user_id: UUID,
) -> PublishRosterResponse:
    """Publish (make visible to ESS) existing roster instances in a date range."""
    now = datetime.now(timezone.utc)
    instances = await _roster_publish_scope(
        session, tenant_id, payload.start_date, payload.end_date,
        payload.employee_ids, payload.department_id,
    )
    for inst in instances:
        inst.is_published = True
        inst.published_at = now
        inst.published_by_user_id = current_user_id
        inst.modified_by_user_id = current_user_id
        inst.modified_at = now
        inst.updated_at = now
    if instances:
        await session.flush()
    names = await resolve_user_display_names(session, tenant_id, [current_user_id])
    return PublishRosterResponse(
        updated_count=len(instances),
        start_date=payload.start_date,
        end_date=payload.end_date,
        is_published=True,
        published_at=now,
        published_by_user_id=current_user_id,
        published_by_name=names.get(current_user_id),
    )


async def unpublish_roster(
    session: AsyncSession,
    tenant_id: UUID,
    payload: PublishRosterRequest,
    current_user_id: UUID,
) -> PublishRosterResponse:
    """Unpublish (hide from ESS) existing roster instances in a date range."""
    instances = await _roster_publish_scope(
        session, tenant_id, payload.start_date, payload.end_date,
        payload.employee_ids, payload.department_id,
    )
    unpublish_now = datetime.now(timezone.utc)
    last_published = max(
        (inst for inst in instances if inst.published_at is not None),
        key=lambda inst: inst.published_at or unpublish_now,
        default=None,
    )
    for inst in instances:
        inst.is_published = False
        inst.modified_by_user_id = current_user_id
        inst.modified_at = unpublish_now
        inst.updated_at = unpublish_now
    if instances:
        await session.flush()
    publisher_id = last_published.published_by_user_id if last_published is not None else None
    names = await resolve_user_display_names(
        session, tenant_id, [publisher_id] if publisher_id is not None else []
    )
    return PublishRosterResponse(
        updated_count=len(instances),
        start_date=payload.start_date,
        end_date=payload.end_date,
        is_published=False,
        published_at=last_published.published_at if last_published is not None else None,
        published_by_user_id=publisher_id,
        published_by_name=names.get(publisher_id) if publisher_id is not None else None,
    )
