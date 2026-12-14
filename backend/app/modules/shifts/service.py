from datetime import datetime, timezone
from typing import Any
from uuid import UUID, uuid4

from sqlalchemy.exc import IntegrityError
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.errors import ProblemError
from app.models.shift import ShiftSession, ShiftTemplate
from app.modules.shifts.repository import (
    create_shift_template,
    delete_shift_template,
    get_shift_template_by_code,
    get_shift_template_by_id,
    list_shift_templates,
    update_shift_template,
)
from app.modules.shifts.schemas import (
    ShiftSessionCreate,
    ShiftTemplateCreate,
    ShiftTemplateRead,
    ShiftTemplateUpdate,
)

_SHIFT_TYPES = frozenset({"FIXED", "FLEXI", "OVERNIGHT", "SPLIT", "CONTINUOUS"})


def _normalize_shift_type(raw: str, *, is_overnight: bool) -> str:
    shift_type = raw.strip().upper()
    if shift_type not in _SHIFT_TYPES:
        raise ProblemError(
            422,
            "Invalid shift type",
            "Shift type must be FIXED, FLEXI, OVERNIGHT, SPLIT, or CONTINUOUS.",
        )
    # A split keeps its type. Overnight is also stored on is_overnight.
    if is_overnight and shift_type not in {"OVERNIGHT", "SPLIT", "CONTINUOUS"}:
        return "OVERNIGHT"
    return shift_type


def _duty_hours(shift_type: str, hours: int | None) -> int | None:
    if shift_type != "CONTINUOUS":
        return None
    if hours not in {24, 36, 48}:
        raise ProblemError(
            422,
            "Continuous duty length required",
            "A continuous tour must be 24, 36, or 48 hours.",
        )
    return hours


def _net_scheduled_minutes(
    sessions: list[ShiftSessionCreate] | list[ShiftSession],
    *,
    shift_type: str,
    duty_hours: int | None,
) -> int:
    """Net worked minutes the template schedules, after unpaid breaks."""
    if shift_type == "CONTINUOUS" and duty_hours and len(sessions) == 1:
        return max(0, duty_hours * 60 - int(sessions[0].break_duration_minutes))
    total = 0
    for s in sessions:
        start = s.start_time.hour * 60 + s.start_time.minute
        end = s.end_time.hour * 60 + s.end_time.minute
        span = end - start
        if span < 0:
            span += 24 * 60
        total += max(0, span - int(s.break_duration_minutes))
    return total


def _validate_half_day_minutes(half_day_minutes: int | None, scheduled_minutes: int) -> None:
    if half_day_minutes is None:
        return
    if half_day_minutes <= 0:
        raise ProblemError(
            422,
            "Invalid half-day minutes",
            "Half-day minutes must be greater than zero.",
        )
    if scheduled_minutes > 0 and half_day_minutes > scheduled_minutes:
        raise ProblemError(
            422,
            "Invalid half-day minutes",
            "Half-day minutes cannot exceed the template's net scheduled minutes "
            f"({scheduled_minutes}).",
        )


def _validate_and_build_sessions(
    tenant_id: UUID,
    template_id: UUID,
    sessions_in: list[ShiftSessionCreate],
) -> tuple[list[ShiftSession], bool]:
    if not sessions_in:
        raise ProblemError(
            422,
            "Invalid sessions",
            "Shift template must contain at least one session.",
        )

    # Sort sessions by session_order
    sorted_sessions = sorted(sessions_in, key=lambda s: s.session_order)

    # Check for duplicate session orders
    orders = [s.session_order for s in sorted_sessions]
    if len(orders) != len(set(orders)):
        raise ProblemError(
            422,
            "Duplicate session orders",
            "Session orders must be distinct.",
        )

    # Check for overlaps: only skip if either of the two compared sessions straddles midnight
    is_template_overnight = False
    now = datetime.now(timezone.utc)
    models: list[ShiftSession] = []

    for i, s in enumerate(sorted_sessions):
        is_session_overnight = s.end_time < s.start_time
        if is_session_overnight:
            is_template_overnight = True

        if i > 0:
            prev = sorted_sessions[i - 1]
            prev_is_overnight = prev.end_time < prev.start_time
            if not is_session_overnight and not prev_is_overnight:
                if prev.end_time > s.start_time:
                    raise ProblemError(
                        422,
                        "Session overlap",
                        f"Session {prev.session_order} overlaps with session {s.session_order}.",
                    )

        models.append(
            ShiftSession(
                id=uuid4(),
                tenant_id=tenant_id,
                shift_template_id=template_id,
                session_order=s.session_order,
                name=s.name,
                start_time=s.start_time,
                end_time=s.end_time,
                pre_window_minutes=s.pre_window_minutes,
                post_window_minutes=s.post_window_minutes,
                min_presence_ratio=s.min_presence_ratio,
                break_duration_minutes=s.break_duration_minutes,
                is_overnight=is_session_overnight,
                created_at=now,
            )
        )

    return models, is_template_overnight


async def create_template(
    session: AsyncSession,
    tenant_id: UUID,
    payload: ShiftTemplateCreate,
) -> ShiftTemplateRead:
    existing = await get_shift_template_by_code(session, tenant_id, payload.code)
    if existing is not None:
        raise ProblemError(
            409,
            "Shift template code conflict",
            f"Shift template with code '{payload.code}' already exists.",
        )

    template_id = uuid4()
    now = datetime.now(timezone.utc)

    session_models, is_overnight = _validate_and_build_sessions(
        tenant_id=tenant_id,
        template_id=template_id,
        sessions_in=payload.sessions,
    )

    shift_type = _normalize_shift_type(payload.shift_type, is_overnight=is_overnight)
    duty_hours = _duty_hours(shift_type, payload.continuous_duty_hours)
    scheduled_minutes = _net_scheduled_minutes(
        session_models, shift_type=shift_type, duty_hours=duty_hours
    )
    _validate_half_day_minutes(payload.half_day_minutes, scheduled_minutes)

    template = ShiftTemplate(
        id=template_id,
        tenant_id=tenant_id,
        code=payload.code,
        name=payload.name,
        shift_type=shift_type,
        is_overnight=is_overnight,
        continuous_duty_hours=duty_hours,
        half_day_minutes=payload.half_day_minutes,
        is_active=True,
        color_code=payload.color_code,
        created_at=now,
        updated_at=now,
    )

    try:
        created = await create_shift_template(session, tenant_id, template, session_models)
    except IntegrityError as exc:
        raise ProblemError(
            409,
            "Shift template code conflict",
            f"Shift template with code '{payload.code}' already exists.",
        ) from exc

    return ShiftTemplateRead.model_validate(created)


async def get_template(
    session: AsyncSession,
    tenant_id: UUID,
    template_id: UUID,
) -> ShiftTemplateRead:
    template = await get_shift_template_by_id(session, tenant_id, template_id)
    if template is None:
        raise ProblemError(
            404,
            "Shift template not found",
            "No shift template with that id exists in this tenant.",
        )
    return ShiftTemplateRead.model_validate(template)


async def list_templates(
    session: AsyncSession,
    tenant_id: UUID,
    active_only: bool = False,
) -> list[ShiftTemplateRead]:
    templates = await list_shift_templates(session, tenant_id, active_only=active_only)
    return [ShiftTemplateRead.model_validate(t) for t in templates]


async def update_template(
    session: AsyncSession,
    tenant_id: UUID,
    template_id: UUID,
    payload: ShiftTemplateUpdate,
) -> ShiftTemplateRead:
    template = await get_shift_template_by_id(session, tenant_id, template_id)
    if template is None:
        raise ProblemError(
            404,
            "Shift template not found",
            "No shift template with that id exists in this tenant.",
        )

    updates: dict[str, Any] = {"updated_at": datetime.now(timezone.utc)}
    if payload.name is not None:
        updates["name"] = payload.name
    if payload.shift_type is not None:
        updates["shift_type"] = payload.shift_type
    if "continuous_duty_hours" in payload.model_fields_set:
        updates["continuous_duty_hours"] = payload.continuous_duty_hours
    if payload.is_active is not None:
        updates["is_active"] = payload.is_active
    if "color_code" in payload.model_fields_set:
        updates["color_code"] = payload.color_code

    new_session_models = None
    if payload.sessions is not None:
        new_session_models, is_overnight = _validate_and_build_sessions(
            tenant_id=tenant_id,
            template_id=template_id,
            sessions_in=payload.sessions,
        )
        updates["is_overnight"] = is_overnight

    if "shift_type" in updates or "is_overnight" in updates:
        updates["shift_type"] = _normalize_shift_type(
            str(updates.get("shift_type", template.shift_type)),
            is_overnight=bool(updates.get("is_overnight", template.is_overnight)),
        )
    if "shift_type" in updates or "continuous_duty_hours" in updates or "is_overnight" in updates:
        next_type = str(updates.get("shift_type", template.shift_type))
        requested = updates.get("continuous_duty_hours", template.continuous_duty_hours)
        updates["continuous_duty_hours"] = _duty_hours(next_type, requested if isinstance(requested, int) or requested is None else None)

    if "half_day_minutes" in payload.model_fields_set:
        updates["half_day_minutes"] = payload.half_day_minutes
    next_sessions = new_session_models if new_session_models is not None else template.sessions
    next_type = str(updates.get("shift_type", template.shift_type))
    next_duty = updates.get("continuous_duty_hours", template.continuous_duty_hours)
    scheduled_minutes = _net_scheduled_minutes(
        next_sessions,
        shift_type=next_type,
        duty_hours=next_duty if isinstance(next_duty, int) else None,
    )
    next_half_day = updates.get("half_day_minutes", template.half_day_minutes)
    _validate_half_day_minutes(
        next_half_day if isinstance(next_half_day, int) else None,
        scheduled_minutes,
    )

    updated = await update_shift_template(
        session, tenant_id, template, updates, new_session_models
    )
    return ShiftTemplateRead.model_validate(updated)


async def delete_template(
    session: AsyncSession,
    tenant_id: UUID,
    template_id: UUID,
) -> None:
    template = await get_shift_template_by_id(session, tenant_id, template_id)
    if template is None:
        raise ProblemError(
            404,
            "Shift template not found",
            "No shift template with that id exists in this tenant.",
        )
    await delete_shift_template(session, tenant_id, template)
