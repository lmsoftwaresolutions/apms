import io
from typing import Annotated, Literal
from uuid import UUID

from fastapi import APIRouter, Depends, File, Query, Response, UploadFile
from pydantic import BaseModel, Field

from app.api.deps import CurrentUser, IdempotencyDep, SessionDep, require_permission
from app.core.errors import ProblemError
from app.modules.employees import service as emp_service
from app.modules.employees.schemas import (
    BulkAssignPolicyRequest,
    BulkUploadResult,
    DeletedOut,
    EmployeeCreate,
    EmployeeOut,
    EmployeeUpdate,
    PortalAccessIn,
    PortalAccessOut,
)
from app.modules.privacy.service import unmask_employee
from app.services.idempotency import replay_or_reserve, store_response

router = APIRouter(prefix="/employees", tags=["employees"])


class UnmaskRequest(BaseModel):
    fields: list[str] = Field(min_length=1)


@router.post("/{employee_id}/unmask", summary="Reveal encrypted identifiers and write an audit row")
async def unmask(
    employee_id: UUID,
    payload: UnmaskRequest,
    session: SessionDep,
    current: Annotated[CurrentUser, Depends(require_permission("privacy.pii.unmask"))],
) -> dict[str, str | None]:
    return await unmask_employee(
        session, current.tenant_id, employee_id, current.user.id, payload.fields
    )


@router.get("", response_model=list[EmployeeOut], summary="List employees")
async def list_all(
    session: SessionDep,
    current: Annotated[CurrentUser, Depends(require_permission("employee.employee.read"))],
    branch_id: Annotated[UUID | None, Query(description="Filter by branch ID")] = None,
    department_id: Annotated[UUID | None, Query(description="Filter by department ID")] = None,
    is_active: Annotated[bool | None, Query(description="Filter by active status")] = None,
) -> list[EmployeeOut]:
    return await emp_service.list_employees(
        session=session,
        tenant_id=current.tenant_id,
        branch_id=branch_id,
        department_id=department_id,
        is_active=is_active,
    )


@router.get("/bulk-template", summary="Download the employee bulk-upload template (.xlsx)")
async def bulk_template(
    session: SessionDep,
    current: Annotated[CurrentUser, Depends(require_permission("employee.employee.read"))],
) -> Response:
    from openpyxl import Workbook

    workbook = Workbook()
    sheet = workbook.active
    if sheet is None:
        raise ProblemError(400, "Invalid template", "Could not create the template worksheet.")
    sheet.title = "Employee Bulk Upload"
    sheet.append(emp_service.UPLOAD_HEADERS)
    sheet.append(
        [
            "EMP1001",
            "Sample Worker",
            "Main Gate",
            "2026-01-01",
            "Spinning",
            "Machine Operator",
            "DEFAULT",
            "FULL_TIME",
            "1990-05-15",
            "2026-07-01",
            "2026-08-01",
            "ABCDE1234F",
            "999988887766",
            "1122334455667788",
            "HDFC0001234",
            "123456789012",
            "1234567890",
            "TRUE",
            "TRUE",
            "FALSE",
            "sample.worker@example.com",
            "",
        ]
    )
    stream = io.BytesIO()
    workbook.save(stream)
    stream.seek(0)
    return Response(
        content=stream.read(),
        media_type="application/vnd.openxmlformats-officedocument.spreadsheetml.sheet",
        headers={"Content-Disposition": 'attachment; filename="employee_bulk_upload_template.xlsx"'},
    )


@router.post("/bulk-upload", response_model=BulkUploadResult, summary="Bulk upload employees from CSV/XLSX")
async def bulk_upload(
    session: SessionDep,
    current: Annotated[CurrentUser, Depends(require_permission("employee.employee.create"))],
    file: UploadFile = File(...),  # noqa: B008  (FastAPI requires File(...) as the UploadFile default)
    dry_run: Annotated[bool, Query(description="Preview only; do not persist anything")] = True,
    mode: Annotated[Literal["atomic", "partial"], Query(description="atomic: all-or-nothing; partial: create valid rows")] = "atomic",
) -> BulkUploadResult:
    content = await file.read()
    if len(content) > 5 * 1024 * 1024:
        raise ProblemError(400, "File too large", "Maximum upload size is 5 MB.")
    filename = file.filename or "upload"
    rows = emp_service.parse_upload_file(content, filename)
    if len(rows) > 1000:
        raise ProblemError(400, "Too many rows", "Bulk upload supports a maximum of 1000 rows.")
    if any(emp_service._parse_bool(row.get("create_login"), default=False) for row in rows) and "iam.assignment.create" not in current.permissions:
        raise ProblemError(403, "Forbidden", "Missing permission iam.assignment.create required for rows that create a login.")
    return await emp_service.bulk_upload_employees(
        session,
        current.tenant_id,
        rows,
        dry_run,
        mode,
        actor_user_id=current.user.id,
        permissions=current.permissions,
    )


@router.get("/{employee_id}", response_model=EmployeeOut, summary="Get employee details")
async def get_one(
    employee_id: UUID,
    session: SessionDep,
    current: Annotated[CurrentUser, Depends(require_permission("employee.employee.read"))],
) -> EmployeeOut:
    return await emp_service.get_employee(session, current.tenant_id, employee_id)


@router.post("", response_model=EmployeeOut, status_code=201, summary="Create an employee")
async def create(
    payload: EmployeeCreate,
    response: Response,
    session: SessionDep,
    current: Annotated[CurrentUser, Depends(require_permission("employee.employee.create"))],
    idempotency_key: IdempotencyDep = None,
) -> EmployeeOut:
    body_in = payload.model_dump(mode="json")
    replay = await replay_or_reserve(session, current.tenant_id, idempotency_key, "/api/v1/employees", body_in)
    if replay:
        response.status_code = int(replay["status_code"])
        return EmployeeOut.model_validate(replay["body"])

    created = await emp_service.create_employee(
        session, current.tenant_id, payload, actor_user_id=current.user.id
    )
    await store_response(
        session,
        current.tenant_id,
        idempotency_key,
        "/api/v1/employees",
        body_in,
        201,
        created.model_dump(mode="json"),
    )
    return created


@router.patch("/{employee_id}", response_model=EmployeeOut, summary="Update an employee")
async def update(
    employee_id: UUID,
    payload: EmployeeUpdate,
    session: SessionDep,
    current: Annotated[CurrentUser, Depends(require_permission("employee.employee.update"))],
) -> EmployeeOut:
    return await emp_service.update_employee(
        session, current.tenant_id, employee_id, payload, actor_user_id=current.user.id
    )


@router.delete("/{employee_id}", response_model=DeletedOut, summary="Deactivate an employee and keep attendance history")
async def remove(
    employee_id: UUID,
    session: SessionDep,
    current: Annotated[CurrentUser, Depends(require_permission("employee.employee.delete"))],
) -> DeletedOut:
    await emp_service.delete_employee(session, current.tenant_id, employee_id)
    return DeletedOut(id=employee_id)


@router.get("/{employee_id}/portal-access", response_model=PortalAccessOut, summary="Get employee portal login status")
async def get_portal_access(
    employee_id: UUID,
    session: SessionDep,
    current: Annotated[CurrentUser, Depends(require_permission("employee.employee.read"))],
) -> PortalAccessOut:
    return await emp_service.get_portal_access(session, current.tenant_id, employee_id)


@router.post("/{employee_id}/portal-access", response_model=PortalAccessOut, summary="Provision or manage employee portal login")
async def configure_portal_access(
    employee_id: UUID,
    payload: PortalAccessIn,
    session: SessionDep,
    current: Annotated[CurrentUser, Depends(require_permission("employee.employee.update"))],
    _: Annotated[CurrentUser, Depends(require_permission("iam.assignment.create"))],
) -> PortalAccessOut:
    return await emp_service.configure_portal_access(session, current.tenant_id, employee_id, payload)


@router.post("/assign-policy", response_model=dict[str, str | int], summary="Bulk assign attendance policy to employees")
async def assign_policy_bulk(
    payload: BulkAssignPolicyRequest,
    session: SessionDep,
    current: Annotated[CurrentUser, Depends(require_permission("employee.employee.update"))],
) -> dict[str, str | int]:
    updated_count = await emp_service.bulk_assign_policy(session, current.tenant_id, payload, actor_user_id=current.user.id)
    return {"updated": updated_count, "policy_id": str(payload.policy_id)}


@router.get("/{employee_id}/policy-history", summary="List effective-dated policy assignments for an employee")
async def get_employee_policy_history(
    employee_id: UUID,
    session: SessionDep,
    current: Annotated[CurrentUser, Depends(require_permission("employee.employee.read"))],
) -> list[dict[str, object]]:
    from app.core.errors import ProblemError
    from app.modules.employees.repository import get_employee_by_id
    from app.modules.policies.repository import list_policies, list_policy_assignments
    from app.modules.policies.schemas import EmployeePolicyAssignmentOut

    employee = await get_employee_by_id(session, current.tenant_id, employee_id)
    if employee is None:
        raise ProblemError(404, "Employee not found", f"Employee with ID '{employee_id}' does not exist in this tenant.")

    rows = await list_policy_assignments(session, current.tenant_id, employee_id)
    policies = await list_policies(session, current.tenant_id)
    by_id = {p.id: p for p in policies}
    result: list[dict[str, object]] = []
    for row in reversed(rows):
        pol = by_id.get(row.policy_id)
        out = EmployeePolicyAssignmentOut.model_validate(row)
        out.policy_code = pol.code if pol else None
        out.policy_name = pol.name if pol else None
        result.append(out.model_dump(mode="json"))
    return result



