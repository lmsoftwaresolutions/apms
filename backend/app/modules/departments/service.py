from datetime import UTC, datetime
from uuid import UUID, uuid4

from sqlalchemy.exc import IntegrityError
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.errors import ProblemError
from app.models.department import Department
from app.modules.branches import repository as branch_repo
from app.modules.departments import repository as dept_repo
from app.modules.departments.schemas import (
    DepartmentCreate,
    DepartmentOut,
    DepartmentUpdate,
)


MAX_DEPT_DEPTH = 50


def department_to_out(dept: Department) -> DepartmentOut:
    return DepartmentOut(
        id=dept.id,
        branch_id=dept.branch_id,
        name=dept.name,
        code=dept.code,
        parent_dept_id=dept.parent_dept_id,
        weekly_off_days=list(dept.weekly_off_days) if dept.weekly_off_days is not None else None,
        weekly_off_paid=dept.weekly_off_paid,
        is_active=dept.is_active,
    )


async def list_departments(
    session: AsyncSession,
    tenant_id: UUID,
    branch_id: UUID | None = None,
) -> list[DepartmentOut]:
    rows = await dept_repo.list_departments_by_tenant(session, tenant_id, branch_id)
    return [department_to_out(row) for row in rows]


async def _require_active_branch(
    session: AsyncSession,
    tenant_id: UUID,
    branch_id: UUID,
    action_detail: str = "Cannot assign department to a deactivated branch.",
) -> None:
    branch = await branch_repo.get_branch_by_id(session, tenant_id, branch_id)
    if branch is None:
        raise ProblemError(400, "Invalid branch", "Branch does not exist in this tenant.")
    if not branch.is_active:
        raise ProblemError(400, "Inactive branch", action_detail)


async def create_department(
    session: AsyncSession,
    tenant_id: UUID,
    payload: DepartmentCreate,
) -> DepartmentOut:
    await _require_active_branch(
        session, tenant_id, payload.branch_id, "Cannot create a department under a deactivated branch."
    )

    if payload.parent_dept_id is not None:
        parent = await dept_repo.get_department_by_id(session, tenant_id, payload.parent_dept_id)
        if parent is None:
            raise ProblemError(400, "Invalid parent department", "Parent department does not exist in this tenant.")
        if parent.branch_id != payload.branch_id:
            raise ProblemError(400, "Invalid parent department", "Parent department must belong to the same branch.")
        if not parent.is_active:
            raise ProblemError(400, "Inactive parent department", "Cannot assign a deactivated department as parent.")

    department = Department(
        id=uuid4(),
        tenant_id=tenant_id,
        branch_id=payload.branch_id,
        name=payload.name,
        code=payload.code,
        parent_dept_id=payload.parent_dept_id,
        weekly_off_days=payload.weekly_off_days,
        weekly_off_paid=payload.weekly_off_paid,
        is_active=True,
        created_at=datetime.now(UTC),
    )
    try:
        saved = await dept_repo.insert_department(session, department)
    except IntegrityError as exc:
        raise ProblemError(
            409, "Department already exists", "A department with this code already exists in this branch."
        ) from exc
    return department_to_out(saved)


async def update_department(
    session: AsyncSession,
    tenant_id: UUID,
    department_id: UUID,
    payload: DepartmentUpdate,
) -> DepartmentOut:
    department = await dept_repo.get_department_by_id(session, tenant_id, department_id)
    if department is None:
        raise ProblemError(404, "Department not found", "No department with that id exists in this tenant.")

    moved_branch_id = payload.branch_id
    target_branch_id = moved_branch_id if moved_branch_id is not None else department.branch_id
    branch_changed = moved_branch_id is not None and moved_branch_id != department.branch_id
    reactivating = payload.is_active is True and not department.is_active

    if moved_branch_id is not None and moved_branch_id != department.branch_id:
        await _require_active_branch(
            session, tenant_id, moved_branch_id, "Cannot move a department to a deactivated branch."
        )
        if await dept_repo.has_sub_departments(session, tenant_id, department_id):
            raise ProblemError(
                409,
                "Department has sub-departments",
                "Cannot move a department with sub-departments to a different branch. "
                "Move or re-parent its children first.",
            )
    elif payload.branch_id is not None:
        if await branch_repo.get_branch_by_id(session, tenant_id, payload.branch_id) is None:
            raise ProblemError(400, "Invalid branch", "Branch does not exist in this tenant.")

    if reactivating:
        await _require_active_branch(
            session,
            tenant_id,
            target_branch_id,
            "Cannot activate a department while its branch is deactivated.",
        )

    update_parent = "parent_dept_id" in payload.model_fields_set
    new_parent_id = payload.parent_dept_id if update_parent else department.parent_dept_id
    parent_changed = update_parent and new_parent_id != department.parent_dept_id

    if update_parent and payload.parent_dept_id is None:
        pass
    elif new_parent_id is not None:
        parent = await dept_repo.get_department_by_id(session, tenant_id, new_parent_id)
        if parent is None:
            raise ProblemError(400, "Invalid parent department", "Parent department does not exist in this tenant.")
        if parent.branch_id != target_branch_id:
            raise ProblemError(400, "Invalid parent department", "Parent department must belong to the same branch.")
        if (parent_changed or branch_changed or reactivating) and not parent.is_active:
            raise ProblemError(
                400, "Inactive parent department", "Cannot assign or activate under a deactivated parent department."
            )

        # Cycle detection: traverse parent hierarchy
        curr: Department | None = parent
        visited: set[UUID] = set()
        depth = 0
        while curr is not None and depth < MAX_DEPT_DEPTH:
            if curr.id == department_id:
                raise ProblemError(400, "Cyclic department hierarchy", "A department cannot be a descendant of itself.")
            if curr.parent_dept_id is None or curr.id in visited:
                break
            visited.add(curr.id)
            depth += 1
            curr = await dept_repo.get_department_by_id(session, tenant_id, curr.parent_dept_id)
        else:
            if curr is not None:
                raise ProblemError(
                    400,
                    "Department hierarchy too deep",
                    "Parent chain exceeds the maximum depth.",
                )

    try:
        updated = await dept_repo.update_department_fields(
            session,
            department,
            branch_id=payload.branch_id,
            name=payload.name,
            code=payload.code,
            parent_dept_id=payload.parent_dept_id,
            update_parent_dept_id=update_parent,
            weekly_off_days=payload.weekly_off_days,
            update_weekly_off_days="weekly_off_days" in payload.model_fields_set,
            weekly_off_paid=payload.weekly_off_paid,
            update_weekly_off_paid="weekly_off_paid" in payload.model_fields_set,
            is_active=payload.is_active,
        )
    except IntegrityError as exc:
        raise ProblemError(
            409, "Department already exists", "A department with this code already exists in this branch."
        ) from exc

    if "weekly_off_days" in payload.model_fields_set or (
        "branch_id" in payload.model_fields_set and payload.branch_id is not None
    ):
        from app.modules.roster.service import sync_weekly_offs_for_scope

        await sync_weekly_offs_for_scope(session, tenant_id, department_id=updated.id)

    return department_to_out(updated)


async def delete_department(
    session: AsyncSession,
    tenant_id: UUID,
    department_id: UUID,
) -> None:
    department = await dept_repo.get_department_by_id(session, tenant_id, department_id)
    if department is None:
        raise ProblemError(404, "Department not found", "No department with that id exists in this tenant.")

    if await dept_repo.has_sub_departments(session, tenant_id, department_id):
        raise ProblemError(
            409, "Department has sub-departments", "Cannot delete a department that has sub-departments."
        )

    try:
        await dept_repo.delete_department_record(session, department)
    except IntegrityError as exc:
        raise ProblemError(
            409, "Department has sub-departments", "Cannot delete a department that has sub-departments."
        ) from exc

