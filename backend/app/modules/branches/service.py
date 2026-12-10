from datetime import UTC, datetime
from uuid import UUID, uuid4

from sqlalchemy.exc import IntegrityError
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.errors import ProblemError
from app.models.branch import Branch
from app.modules.branches import repository as branch_repo
from app.modules.branches.schemas import BranchCreate, BranchOut, BranchUpdate


def _uuid_list(values: list[str] | None) -> list[UUID]:
    return [UUID(str(item)) for item in values or []]


def branch_to_out(branch: Branch) -> BranchOut:
    return BranchOut(
        id=branch.id,
        name=branch.name,
        code=branch.code,
        registration_number=branch.registration_number,
        geofence_latitude=branch.geofence_latitude,
        geofence_longitude=branch.geofence_longitude,
        geofence_radius_m=branch.geofence_radius_m,
        geofence_department_ids=_uuid_list(branch.geofence_department_ids),
        geofence_employee_ids=_uuid_list(branch.geofence_employee_ids),
        allowed_bssids=branch.allowed_bssids,
        weekly_off_days=list(branch.weekly_off_days) if branch.weekly_off_days is not None else [],
        weekly_off_paid=bool(branch.weekly_off_paid),
        is_active=branch.is_active,
    )


async def list_branches(session: AsyncSession, tenant_id: UUID) -> list[BranchOut]:
    rows = await branch_repo.list_branches_by_tenant(session, tenant_id)
    return [branch_to_out(row) for row in rows]


async def create_branch(session: AsyncSession, tenant_id: UUID, payload: BranchCreate) -> BranchOut:
    branch = Branch(
        id=uuid4(),
        tenant_id=tenant_id,
        name=payload.name,
        code=payload.code,
        registration_number=payload.registration_number,
        geofence_latitude=payload.geofence_latitude,
        geofence_longitude=payload.geofence_longitude,
        geofence_radius_m=payload.geofence_radius_m,
        allowed_bssids=payload.allowed_bssids,
        weekly_off_days=payload.weekly_off_days,
        weekly_off_paid=payload.weekly_off_paid,
        is_active=True,
        created_at=datetime.now(UTC),
    )
    try:
        saved = await branch_repo.insert_branch(session, branch)
    except IntegrityError as exc:
        raise ProblemError(409, "Branch already exists", "A branch with this code already exists.") from exc
    return branch_to_out(saved)


async def update_branch(
    session: AsyncSession,
    tenant_id: UUID,
    branch_id: UUID,
    payload: BranchUpdate,
) -> BranchOut:
    branch = await branch_repo.get_branch_by_id(session, tenant_id, branch_id)
    if branch is None:
        raise ProblemError(404, "Branch not found", "No branch with that id exists in this tenant.")
    if "geofence_department_ids" in payload.model_fields_set or "geofence_employee_ids" in payload.model_fields_set:
        await _require_geofence_targets(
            session,
            tenant_id,
            branch_id,
            payload.geofence_department_ids or [],
            payload.geofence_employee_ids or [],
        )

    try:
        updated = await branch_repo.update_branch_fields(
            session,
            branch,
            name=payload.name,
            code=payload.code,
            is_active=payload.is_active,
            registration_number=payload.registration_number,
            update_registration="registration_number" in payload.model_fields_set,
            geofence_latitude=payload.geofence_latitude,
            geofence_longitude=payload.geofence_longitude,
            geofence_radius_m=payload.geofence_radius_m,
            geofence_department_ids=[str(item) for item in payload.geofence_department_ids or []],
            geofence_employee_ids=[str(item) for item in payload.geofence_employee_ids or []],
            allowed_bssids=payload.allowed_bssids,
            weekly_off_days=payload.weekly_off_days,
            weekly_off_paid=payload.weekly_off_paid,
            update_geofence_fields=payload.model_fields_set,
        )
    except IntegrityError as exc:
        raise ProblemError(409, "Branch already exists", "A branch with this code already exists.") from exc

    if "weekly_off_days" in payload.model_fields_set and payload.weekly_off_days is not None:
        from app.modules.roster.service import sync_weekly_offs_for_scope

        await sync_weekly_offs_for_scope(session, tenant_id, branch_id=updated.id)

    return branch_to_out(updated)


async def _require_geofence_targets(
    session: AsyncSession,
    tenant_id: UUID,
    branch_id: UUID,
    department_ids: list[UUID],
    employee_ids: list[UUID],
) -> None:
    from app.modules.departments.repository import get_department_by_id
    from app.modules.employees.repository import get_employee_by_id

    for department_id in department_ids:
        department = await get_department_by_id(session, tenant_id, department_id)
        if department is None or department.branch_id != branch_id:
            raise ProblemError(
                422,
                "Department is not in this branch",
                "Choose departments that belong to the branch whose geofence you are editing.",
            )
    for employee_id in employee_ids:
        employee = await get_employee_by_id(session, tenant_id, employee_id)
        if employee is None or employee.branch_id != branch_id:
            raise ProblemError(
                422,
                "Employee is not in this branch",
                "Choose employees that belong to the branch whose geofence you are editing.",
            )


async def delete_branch(session: AsyncSession, tenant_id: UUID, branch_id: UUID) -> None:
    branch = await branch_repo.get_branch_by_id(session, tenant_id, branch_id)
    if branch is None:
        raise ProblemError(404, "Branch not found", "No branch with that id exists in this tenant.")
    try:
        await branch_repo.delete_branch_record(session, branch)
    except IntegrityError as exc:
        raise ProblemError(
            409,
            "Branch in use",
            "This branch still has employees or other records. Deactivate it instead of deleting it.",
        ) from exc
