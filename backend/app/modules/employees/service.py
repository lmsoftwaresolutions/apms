import csv
import io
import re
import secrets
import string
from collections.abc import Mapping
from datetime import UTC, date, datetime
from typing import Literal, TypedDict
from uuid import UUID, uuid4

from openpyxl import load_workbook
from pydantic import ValidationError
from sqlalchemy import select
from sqlalchemy.exc import IntegrityError
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.crypto import (
    decrypt_pii,
    encrypt_pii,
    fingerprint_pii,
    mask_aadhaar,
    mask_bank_account,
    mask_bank_ifsc,
    mask_digits,
    mask_pan,
)
from app.core.errors import ProblemError
from app.core.security import hash_password
from app.models.branch import Branch
from app.models.department import Department
from app.models.designation import Designation
from app.models.employee import Employee
from app.models.iam import Role, User, UserRole
from app.models.policy import PolicyMaster
from app.modules.branches import repository as branch_repo
from app.modules.departments import repository as dept_repo
from app.modules.designations import repository as desig_repo
from app.modules.employees import repository as emp_repo
from app.modules.policies.repository import list_policies
from app.modules.privacy.repository import insert_consent_event
from app.modules.privacy.service import consent_action
from app.modules.employees.schemas import (
    BulkAssignPolicyRequest,
    BulkUploadErrorOut,
    BulkUploadResult,
    BulkUploadRowPreviewOut,
    EmployeeCreate,
    EmployeeCredentialOut,
    EmployeeOut,
    EmployeeUpdate,
    PortalAccessIn,
    PortalAccessOut,
)
from app.modules.iam import repository as iam_repo


def employee_to_out(emp: Employee) -> EmployeeOut:
    """Transform an Employee ORM model into an EmployeeOut schema with masked PII."""
    context = str(emp.tenant_id)
    raw_pan = decrypt_pii(emp.pan_encrypted, context=context)
    raw_aadhaar = decrypt_pii(emp.aadhaar_encrypted, context=context)
    raw_bank_account = decrypt_pii(emp.bank_account_encrypted, context=context)
    raw_bank_ifsc = decrypt_pii(emp.bank_ifsc_encrypted, context=context)
    raw_uan = decrypt_pii(emp.epf_uan_encrypted, context=context)
    raw_esic = decrypt_pii(emp.esic_number_encrypted, context=context)

    return EmployeeOut(
        id=emp.id,
        tenant_id=emp.tenant_id,
        user_id=emp.user_id,
        branch_id=emp.branch_id,
        department_id=emp.department_id,
        designation_id=emp.designation_id,
        policy_id=emp.policy_id,
        employee_code=emp.employee_code,
        full_name=emp.full_name,
        designation=emp.designation,
        date_of_joining=emp.date_of_joining,
        date_of_birth=emp.date_of_birth,
        employment_type=emp.employment_type,
        probation_end_date=emp.probation_end_date,
        confirmation_date=emp.confirmation_date,
        pan_masked=mask_pan(raw_pan),
        aadhaar_masked=mask_aadhaar(raw_aadhaar),
        bank_account_masked=mask_bank_account(raw_bank_account),
        bank_ifsc_masked=mask_bank_ifsc(raw_bank_ifsc),
        epf_uan_masked=mask_digits(raw_uan),
        esic_number_masked=mask_digits(raw_esic),
        is_active=emp.is_active,
        biometric_consent_at=emp.biometric_consent_at,
        created_at=emp.created_at,
        updated_at=emp.updated_at,
    )


async def _require_branch(session: AsyncSession, tenant_id: UUID, branch_id: UUID) -> None:
    branch = await branch_repo.get_branch_by_id(session, tenant_id, branch_id)
    if branch is None:
        raise ProblemError(400, "Invalid branch", "Branch does not exist in this tenant.")
    if not branch.is_active:
        raise ProblemError(400, "Inactive branch", "Cannot assign employee to a deactivated branch.")


async def _require_department_in_branch(
    session: AsyncSession,
    tenant_id: UUID,
    department_id: UUID,
    branch_id: UUID,
) -> None:
    dept = await dept_repo.get_department_by_id(session, tenant_id, department_id)
    if dept is None:
        raise ProblemError(400, "Invalid department", "Department does not exist in this tenant.")
    if dept.branch_id != branch_id:
        raise ProblemError(400, "Invalid department", "Department must belong to the employee's branch.")
    if not dept.is_active:
        raise ProblemError(400, "Inactive department", "Cannot assign employee to a deactivated department.")


async def _require_designation_in_department(
    session: AsyncSession,
    tenant_id: UUID,
    designation_id: UUID,
    department_id: UUID | None,
) -> str:
    desig = await desig_repo.get_designation_by_id(session, tenant_id, designation_id)
    if desig is None:
        raise ProblemError(400, "Invalid designation", "Designation does not exist in this tenant.")
    if not desig.is_active:
        raise ProblemError(400, "Inactive designation", "Cannot assign an inactive designation.")
    if department_id is None or desig.department_id != department_id:
        raise ProblemError(400, "Invalid designation", "Designation does not belong to the employee's department.")
    return desig.name


def _assign_identifier(
    emp: Employee,
    fields_set: set[str],
    field_name: str,
    value: str | None,
    context: str,
    encrypted_attr: str,
    fingerprint_attr: str,
) -> None:
    if field_name not in fields_set:
        return
    setattr(emp, encrypted_attr, encrypt_pii(value, context=context))
    setattr(emp, fingerprint_attr, fingerprint_pii(value, context))


async def _require_user(session: AsyncSession, tenant_id: UUID, user_id: UUID) -> None:
    user = await iam_repo.get_user_by_id(session, user_id)
    if user is None or user.tenant_id != tenant_id:
        raise ProblemError(400, "Invalid user", "User does not exist in this tenant.")
    if not user.is_active:
        raise ProblemError(400, "Inactive user", "Cannot link an employee to a deactivated user account.")


async def _require_policy(session: AsyncSession, tenant_id: UUID, policy_id: UUID) -> None:
    from app.modules.policies.repository import get_policy
    policy = await get_policy(session, tenant_id, policy_id)
    if policy is None:
        raise ProblemError(404, "Policy not found", f"Policy with ID '{policy_id}' does not exist in this tenant.")
    if not policy.is_active:
        raise ProblemError(400, "Inactive policy", "Cannot assign a deactivated attendance policy to an employee.")


async def create_employee(
    session: AsyncSession,
    tenant_id: UUID,
    payload: EmployeeCreate,
    actor_user_id: UUID | None = None,
) -> EmployeeOut:
    await _require_branch(session, tenant_id, payload.branch_id)
    if payload.department_id is not None:
        await _require_department_in_branch(session, tenant_id, payload.department_id, payload.branch_id)
    if payload.user_id is not None:
        await _require_user(session, tenant_id, payload.user_id)
    if payload.policy_id is not None:
        await _require_policy(session, tenant_id, payload.policy_id)

    designation_name: str | None = None
    if payload.designation_id is not None:
        designation_name = await _require_designation_in_department(
            session, tenant_id, payload.designation_id, payload.department_id
        )
    elif payload.designation:
        designation_name = payload.designation.strip()

    context = str(tenant_id)
    now = datetime.now(UTC)

    emp = Employee(
        id=uuid4(),
        tenant_id=tenant_id,
        user_id=payload.user_id,
        branch_id=payload.branch_id,
        department_id=payload.department_id,
        designation_id=payload.designation_id,
        policy_id=payload.policy_id,
        employee_code=payload.employee_code.strip(),
        full_name=payload.full_name.strip(),
        designation=designation_name,
        date_of_joining=payload.date_of_joining,
        date_of_birth=payload.date_of_birth,
        employment_type=payload.employment_type,
        probation_end_date=payload.probation_end_date,
        confirmation_date=payload.confirmation_date,
        # Field-level envelope encryption
        pan_encrypted=encrypt_pii(payload.pan, context=context),
        pan_fingerprint=fingerprint_pii(payload.pan, context),
        aadhaar_encrypted=encrypt_pii(payload.aadhaar, context=context),
        aadhaar_fingerprint=fingerprint_pii(payload.aadhaar, context),
        bank_account_encrypted=encrypt_pii(payload.bank_account, context=context),
        bank_ifsc_encrypted=encrypt_pii(payload.bank_ifsc, context=context),
        epf_uan_encrypted=encrypt_pii(payload.epf_uan, context=context),
        epf_uan_fingerprint=fingerprint_pii(payload.epf_uan, context),
        esic_number_encrypted=encrypt_pii(payload.esic_number, context=context),
        esic_number_fingerprint=fingerprint_pii(payload.esic_number, context),
        is_active=payload.is_active,
        biometric_consent_at=now if payload.biometric_consent else None,
        created_at=now,
        updated_at=now,
    )

    try:
        await emp_repo.insert_employee(session, emp)
    except IntegrityError as exc:
        raise ProblemError(
            409,
            "Employee already exists",
            "An employee with this code or linked user already exists in this tenant.",
        ) from exc

    if payload.policy_id is not None:
        from app.modules.policies.service import assign_policy_with_effective_date

        await assign_policy_with_effective_date(
            session,
            tenant_id,
            emp,
            payload.policy_id,
            effective_from=payload.policy_effective_from or payload.date_of_joining,
            reason=payload.policy_reason or "Initial assignment on employee creation",
            actor_user_id=actor_user_id,
        )

    if payload.biometric_consent:
        await insert_consent_event(session, tenant_id, emp.id, "GRANTED", actor_user_id)

    return employee_to_out(emp)


async def get_employee(session: AsyncSession, tenant_id: UUID, employee_id: UUID) -> EmployeeOut:
    emp = await emp_repo.get_employee_by_id(session, tenant_id, employee_id)
    if emp is None:
        raise ProblemError(404, "Employee not found", "No employee with that id exists in this tenant.")
    return employee_to_out(emp)


async def list_employees(
    session: AsyncSession,
    tenant_id: UUID,
    branch_id: UUID | None = None,
    department_id: UUID | None = None,
    is_active: bool | None = None,
) -> list[EmployeeOut]:
    rows = await emp_repo.list_employees_by_tenant(
        session,
        tenant_id,
        branch_id=branch_id,
        department_id=department_id,
        is_active=is_active,
    )
    return [employee_to_out(emp) for emp in rows]


async def update_employee(
    session: AsyncSession,
    tenant_id: UUID,
    employee_id: UUID,
    payload: EmployeeUpdate,
    actor_user_id: UUID | None = None,
) -> EmployeeOut:
    emp = await emp_repo.get_employee_by_id(session, tenant_id, employee_id)
    if emp is None:
        raise ProblemError(404, "Employee not found", "No employee with that id exists in this tenant.")

    original_branch_id = emp.branch_id
    original_department_id = emp.department_id
    had_consent = emp.biometric_consent_at is not None
    reactivating = payload.is_active is True and not emp.is_active
    target_branch_id = payload.branch_id if payload.branch_id is not None else original_branch_id
    if (payload.branch_id is not None and payload.branch_id != original_branch_id) or reactivating:
        await _require_branch(session, tenant_id, target_branch_id)

    if "department_id" in payload.model_fields_set:
        new_department_id = payload.department_id
    else:
        new_department_id = emp.department_id
    if new_department_id is not None:
        if new_department_id != original_department_id or payload.branch_id is not None or reactivating:
            await _require_department_in_branch(session, tenant_id, new_department_id, target_branch_id)
        else:
            dept = await dept_repo.get_department_by_id(session, tenant_id, new_department_id)
            if dept is None or dept.branch_id != target_branch_id:
                raise ProblemError(400, "Invalid department", "Department must belong to the employee's branch.")

    if "user_id" in payload.model_fields_set and payload.user_id is not None:
        if payload.user_id != emp.user_id or reactivating:
            await _require_user(session, tenant_id, payload.user_id)
    elif reactivating and emp.user_id is not None:
        await _require_user(session, tenant_id, emp.user_id)

    if "designation_id" not in payload.model_fields_set and original_department_id != new_department_id:
        if emp.designation_id is not None:
            cur_desig = await desig_repo.get_designation_by_id(session, tenant_id, emp.designation_id)
            if cur_desig is None or cur_desig.department_id != new_department_id:
                raise ProblemError(
                    400,
                    "Invalid designation",
                    "Existing employee designation does not belong to the new department. Reassign or clear designation first.",
                )
    elif "designation_id" not in payload.model_fields_set and reactivating and emp.designation_id is not None:
        await _require_designation_in_department(session, tenant_id, emp.designation_id, new_department_id)

    if "policy_id" in payload.model_fields_set and payload.policy_id is not None:
        await _require_policy(session, tenant_id, payload.policy_id)

    if payload.branch_id is not None:
        emp.branch_id = payload.branch_id
    if "department_id" in payload.model_fields_set:
        emp.department_id = payload.department_id
    if "user_id" in payload.model_fields_set:
        emp.user_id = payload.user_id
    if "policy_id" in payload.model_fields_set:
        if payload.policy_id is not None:
            from app.modules.policies.service import assign_policy_with_effective_date

            await assign_policy_with_effective_date(
                session,
                tenant_id,
                emp,
                payload.policy_id,
                effective_from=payload.policy_effective_from,
                reason=payload.policy_reason,
                actor_user_id=actor_user_id,
            )
        else:
            emp.policy_id = None

    if payload.full_name is not None:
        emp.full_name = payload.full_name.strip()
    if "designation_id" in payload.model_fields_set:
        if payload.designation_id is not None:
            desig_name = await _require_designation_in_department(
                session, tenant_id, payload.designation_id, new_department_id
            )
            emp.designation_id = payload.designation_id
            emp.designation = desig_name
        else:
            emp.designation_id = None
            if "designation" in payload.model_fields_set and payload.designation:
                emp.designation = payload.designation.strip()
            else:
                emp.designation = None
    elif payload.designation is not None:
        emp.designation = payload.designation.strip()
    if payload.date_of_joining is not None:
        emp.date_of_joining = payload.date_of_joining
    if payload.date_of_birth is not None:
        emp.date_of_birth = payload.date_of_birth
    if payload.employment_type is not None:
        emp.employment_type = payload.employment_type
    if payload.probation_end_date is not None:
        emp.probation_end_date = payload.probation_end_date
    if payload.confirmation_date is not None:
        emp.confirmation_date = payload.confirmation_date

    context = str(tenant_id)
    _assign_identifier(emp, payload.model_fields_set, "pan", payload.pan, context, "pan_encrypted", "pan_fingerprint")
    _assign_identifier(
        emp, payload.model_fields_set, "aadhaar", payload.aadhaar, context, "aadhaar_encrypted", "aadhaar_fingerprint"
    )
    if "bank_account" in payload.model_fields_set:
        emp.bank_account_encrypted = encrypt_pii(payload.bank_account, context=context)
    if "bank_ifsc" in payload.model_fields_set:
        emp.bank_ifsc_encrypted = encrypt_pii(payload.bank_ifsc, context=context)
    _assign_identifier(
        emp, payload.model_fields_set, "epf_uan", payload.epf_uan, context, "epf_uan_encrypted", "epf_uan_fingerprint"
    )
    _assign_identifier(
        emp,
        payload.model_fields_set,
        "esic_number",
        payload.esic_number,
        context,
        "esic_number_encrypted",
        "esic_number_fingerprint",
    )

    if payload.biometric_consent is True:
        emp.biometric_consent_at = datetime.now(UTC)
    elif payload.biometric_consent is False:
        emp.biometric_consent_at = None

    if payload.is_active is not None:
        emp.is_active = payload.is_active

    emp.updated_at = datetime.now(UTC)

    try:
        await emp_repo.flush_employee(session)
    except IntegrityError as exc:
        raise ProblemError(
            409,
            "Employee update conflict",
            "Update failed due to unique constraint conflict.",
        ) from exc

    action = consent_action(had_consent, payload.biometric_consent)
    if action is not None:
        await insert_consent_event(session, tenant_id, emp.id, action, actor_user_id)

    return employee_to_out(emp)


async def delete_employee(session: AsyncSession, tenant_id: UUID, employee_id: UUID) -> None:
    """Offboarding keeps the row. Attendance traces and consent history cannot be deleted."""
    emp = await emp_repo.get_employee_by_id(session, tenant_id, employee_id)
    if emp is None:
        raise ProblemError(404, "Employee not found", "No employee with that id exists in this tenant.")
    emp.is_active = False
    emp.updated_at = datetime.now(UTC)
    await emp_repo.flush_employee(session)


async def _find_employee_role(session: AsyncSession, tenant_id: UUID) -> Role | None:
    roles = await iam_repo.list_roles(session, tenant_id)
    return next((r for r in roles if r.code == "EMPLOYEE"), None)


async def get_portal_access(
    session: AsyncSession, tenant_id: UUID, employee_id: UUID
) -> PortalAccessOut:
    emp = await emp_repo.get_employee_by_id(session, tenant_id, employee_id)
    if emp is None:
        raise ProblemError(404, "Employee not found", "No employee with that id exists in this tenant.")
    if emp.user_id is None:
        return PortalAccessOut(employee_id=emp.id, has_login=False)

    user = await iam_repo.get_user_by_id(session, emp.user_id)
    if user is None or user.tenant_id != tenant_id:
        return PortalAccessOut(employee_id=emp.id, has_login=False)
    roles = await iam_repo.get_role_codes_for_user(session, tenant_id, user.id)
    return PortalAccessOut(
        employee_id=emp.id,
        has_login=True,
        user_id=user.id,
        email=user.email,
        is_active=user.is_active,
        must_change_password=bool(user.must_change_password),
        roles=roles,
    )


async def configure_portal_access(
    session: AsyncSession,
    tenant_id: UUID,
    employee_id: UUID,
    payload: PortalAccessIn,
) -> PortalAccessOut:
    emp = await emp_repo.get_employee_by_id(session, tenant_id, employee_id)
    if emp is None:
        raise ProblemError(404, "Employee not found", "No employee with that id exists in this tenant.")

    if payload.action == "CREATE":
        if not emp.is_active:
            raise ProblemError(400, "Inactive employee", "Cannot create portal login for a deactivated employee.")
        if emp.user_id is not None:
            raise ProblemError(409, "Login already linked", "This employee already has a linked user account.")
        if not payload.email or not payload.password:
            raise ProblemError(422, "Email and password required", "Provide both email and initial password.")

        now = datetime.now(UTC)
        user = User(
            id=uuid4(),
            tenant_id=tenant_id,
            email=payload.email.strip().lower(),
            full_name=emp.full_name,
            hashed_password=hash_password(payload.password),
            is_active=True,
            must_change_password=payload.must_change_password,
            created_at=now,
        )
        session.add(user)
        try:
            await session.flush()
        except IntegrityError as exc:
            raise ProblemError(409, "Email already exists", "A user with this email address already exists.") from exc

        emp_role = await _find_employee_role(session, tenant_id)
        if emp_role is not None:
            session.add(UserRole(id=uuid4(), tenant_id=tenant_id, user_id=user.id, role_id=emp_role.id))
            await session.flush()

        emp.user_id = user.id
        emp.updated_at = now
        await emp_repo.flush_employee(session)

    elif payload.action == "LINK":
        if payload.user_id is None:
            raise ProblemError(422, "User ID required", "Select an existing user to link.")
        await _require_user(session, tenant_id, payload.user_id)
        existing_emp = await emp_repo.get_employee_by_user_id(session, tenant_id, payload.user_id)
        if existing_emp is not None and existing_emp.id != emp.id:
            raise ProblemError(
                409,
                "User already linked",
                f"This user is already linked to employee {existing_emp.employee_code}.",
            )
        emp.user_id = payload.user_id
        emp.updated_at = datetime.now(UTC)
        await emp_repo.flush_employee(session)
        roles = await iam_repo.get_role_codes_for_user(session, tenant_id, payload.user_id)
        if not roles:
            emp_role = await _find_employee_role(session, tenant_id)
            if emp_role is not None:
                session.add(
                    UserRole(id=uuid4(), tenant_id=tenant_id, user_id=payload.user_id, role_id=emp_role.id)
                )
                await session.flush()

    else:
        if emp.user_id is None:
            raise ProblemError(404, "No linked login", "This employee does not have a linked portal account.")
        account = await iam_repo.get_user_by_id(session, emp.user_id)
        if account is None or account.tenant_id != tenant_id:
            raise ProblemError(404, "User not found", "Linked user account was not found in this tenant.")
        if payload.action == "DISABLE":
            account.is_active = False
        elif payload.action == "ENABLE":
            account.is_active = True
        elif payload.action == "RESET_PASSWORD":
            if not payload.password:
                raise ProblemError(422, "Password required", "Provide a new temporary password.")
            account.hashed_password = hash_password(payload.password)
            account.must_change_password = payload.must_change_password
        await session.flush()

    return await get_portal_access(session, tenant_id, emp.id)


async def bulk_assign_policy(
    session: AsyncSession,
    tenant_id: UUID,
    payload: BulkAssignPolicyRequest,
    actor_user_id: UUID | None = None,
) -> int:
    """Assign a policy to multiple employees with effective date & overlap enforcement."""
    await _require_policy(session, tenant_id, payload.policy_id)

    employee_ids = await emp_repo.list_active_employee_ids(
        session,
        tenant_id,
        employee_ids=payload.employee_ids,
        branch_ids=payload.branch_ids,
        department_ids=payload.department_ids,
        designation_ids=payload.designation_ids,
    )

    if not employee_ids:
        return 0

    from app.modules.policies.service import assign_policy_with_effective_date

    stmt = select(Employee).where(
        Employee.tenant_id == tenant_id,
        Employee.id.in_(list(employee_ids)),
    )
    employees = list((await session.scalars(stmt)).all())
    for emp in employees:
        await assign_policy_with_effective_date(
            session,
            tenant_id,
            emp,
            payload.policy_id,
            effective_from=payload.effective_from,
            reason=payload.reason,
            actor_user_id=actor_user_id,
        )

    return len(employees)


def _generate_temp_password() -> str:
    alphabet = string.ascii_letters + string.digits
    return "".join(secrets.choice(alphabet) for _ in range(12))


def _parse_bool(value: object, default: bool = False) -> bool:
    if value is None:
        return default
    if isinstance(value, bool):
        return value
    text = str(value).strip().lower()
    if text in {"true", "1", "yes", "y", "on"}:
        return True
    if text in {"false", "0", "no", "n", "off", ""}:
        return False
    return default


def _parse_date(value: object) -> date | None:
    if value is None or value == "":
        return None
    if isinstance(value, datetime):
        return value.date()
    if isinstance(value, date):
        return value
    text = str(value).strip()
    if not text:
        return None
    # Excel stores a date as a datetime. str() of that value is "YYYY-MM-DD HH:MM:SS".
    day_text = text.split(" ", 1)[0].split("T", 1)[0]
    try:
        return date.fromisoformat(day_text)
    except ValueError:
        return None


def _cell_text(cell: object) -> str | None:
    """Turn a spreadsheet cell into text, keeping Excel dates as YYYY-MM-DD."""
    if cell is None:
        return None
    if isinstance(cell, datetime):
        return cell.date().isoformat()
    if isinstance(cell, date):
        return cell.isoformat()
    text = str(cell).strip()
    return text or None


def _digits_only(value: object) -> str | None:
    if value is None:
        return None
    text = "".join(ch for ch in str(value) if ch.isdigit())
    return text or None


UPLOAD_HEADERS = [
    "employee_code",
    "full_name",
    "branch_name",
    "date_of_joining",
    "department_name",
    "designation_name",
    "policy_code",
    "employment_type",
    "date_of_birth",
    "probation_end_date",
    "confirmation_date",
    "pan",
    "aadhaar",
    "bank_account",
    "bank_ifsc",
    "epf_uan",
    "esic_number",
    "biometric_consent",
    "is_active",
    "create_login",
    "email",
    "password",
]


def _norm_name(value: object) -> str:
    """Trim an org name read from a upload row."""
    return str(value or "").strip()


def _slugify(value: str) -> str:
    """Slugify a display name into a code-friendly stem."""
    text = value.strip().lower()
    text = re.sub(r"[^a-z0-9]+", "-", text)
    return text.strip("-") or "org"


def _next_code(used: set[str], base: str, max_len: int | None = None) -> str:
    """Return a unique uppercase code not already in ``used``, adding a suffix if taken."""
    base = _slugify(base)
    if max_len is not None:
        base = base[: max(1, max_len)]
    code = base.upper()
    if max_len is not None:
        code = code[:max_len]
    if code not in used:
        used.add(code)
        return code
    suffix = 1
    while True:
        candidate = f"{code}-{suffix}"
        if max_len is not None and len(candidate) > max_len:
            room = max_len - len(str(suffix)) - 1
            code_part = code[: room] if room > 0 else code[:1]
            candidate = f"{code_part}-{suffix}"
        if candidate not in used:
            used.add(candidate)
            return candidate
        suffix += 1


def parse_upload_file(file_content: bytes, filename: str) -> list[dict[str, str | None]]:
    """Parse a .csv or .xlsx upload into a list of header-keyed row dicts."""
    name = (filename or "upload").lower()
    if name.endswith(".csv"):
        text = file_content.decode("utf-8-sig")
        reader = csv.DictReader(io.StringIO(text))
        return [dict(row) for row in reader]
    if name.endswith(".xlsx"):
        workbook = load_workbook(io.BytesIO(file_content), data_only=True)
        sheet = workbook.active
        if sheet is None:
            raise ProblemError(400, "Invalid workbook", "The xlsx file contains no worksheets.")
        all_rows = list(sheet.iter_rows(values_only=True))
        if not all_rows:
            return []
        headers = [str(h).strip() if h is not None else "" for h in all_rows[0]]
        rows: list[dict[str, str | None]] = []
        for row in all_rows[1:]:
            if not any(cell is not None and str(cell).strip() for cell in row):
                continue
            row_dict: dict[str, str | None] = {}
            for header, cell in zip(headers, row, strict=False):
                row_dict[header] = _cell_text(cell)
            rows.append(row_dict)
        return rows
    raise ProblemError(400, "Unsupported file type", "Only .csv and .xlsx files are supported.")


class _RowResult(TypedDict):
    row: int
    employee_code: str | None
    full_name: str
    errors: list[str]
    valid: bool
    create: EmployeeCreate | None
    create_login: bool
    email: str | None
    password: str | None
    branch_name: str
    department_name: str
    designation_name: str


class _OrgPlan:
    """Which org names already exist, and which this upload is allowed to create."""

    def __init__(
        self,
        branches: list[Branch],
        departments: list[Department],
        designations: list[Designation],
        permissions: set[str],
    ) -> None:
        self.known_branches = {branch.name.strip().lower() for branch in branches if branch.is_active}
        branch_names = {branch.id: branch.name.strip().lower() for branch in branches if branch.is_active}
        self.known_departments: set[tuple[str, str]] = set()
        department_names: dict[UUID, tuple[str, str]] = {}
        for department in departments:
            if not department.is_active:
                continue
            branch_name = branch_names.get(department.branch_id)
            if branch_name is None:
                continue
            key = (branch_name, department.name.strip().lower())
            self.known_departments.add(key)
            department_names[department.id] = key
        self.known_designations: set[tuple[str, str, str]] = set()
        for designation in designations:
            if not designation.is_active:
                continue
            parent = department_names.get(designation.department_id)
            if parent is None:
                continue
            self.known_designations.add((parent[0], parent[1], designation.name.strip().lower()))
        self.planned_branches: set[str] = set()
        self.planned_departments: set[tuple[str, str]] = set()
        self.planned_designations: set[tuple[str, str, str]] = set()
        self.can_branch = "org.branch.create" in permissions
        self.can_department = "org.department.create" in permissions
        self.can_designation = "org.designation.create" in permissions

    def errors(self, branch_name: str, department_name: str, designation_name: str) -> list[str]:
        found: list[str] = []
        if not branch_name:
            return found
        branch_key = branch_name.lower()
        branch_ready = branch_key in self.known_branches or branch_key in self.planned_branches
        if not branch_ready:
            if self.can_branch:
                self.planned_branches.add(branch_key)
                branch_ready = True
            else:
                found.append(
                    f"Branch '{branch_name}' was not found. Creating a branch requires org.branch.create."
                )
        if department_name and branch_ready:
            department_key = (branch_key, department_name.lower())
            department_ready = (
                department_key in self.known_departments or department_key in self.planned_departments
            )
            if not department_ready:
                if self.can_department:
                    self.planned_departments.add(department_key)
                    department_ready = True
                else:
                    found.append(
                        f"Department '{department_name}' was not found. "
                        "Creating a department requires org.department.create."
                    )
            if designation_name and department_ready:
                designation_key = (branch_key, department_name.lower(), designation_name.lower())
                designation_ready = (
                    designation_key in self.known_designations or designation_key in self.planned_designations
                )
                if not designation_ready:
                    if self.can_designation:
                        self.planned_designations.add(designation_key)
                    else:
                        found.append(
                            f"Designation '{designation_name}' was not found. "
                            "Creating a designation requires org.designation.create."
                        )
        return found


def _validate_upload_row(
    raw: dict[str, str | None],
    row_no: int,
    policies_by_code: Mapping[str, PolicyMaster],
    existing_codes: set[str],
    existing_emails: set[str],
    in_file_codes: set[str],
    in_file_emails: set[str],
    org_plan: _OrgPlan,
) -> _RowResult:
    errors: list[str] = []

    employee_code = str(raw.get("employee_code") or "").strip()
    full_name = str(raw.get("full_name") or "").strip()
    branch_name = _norm_name(raw.get("branch_name"))
    department_name = _norm_name(raw.get("department_name"))
    designation_name = _norm_name(raw.get("designation_name"))
    policy_code = str(raw.get("policy_code") or "").strip().upper()
    employment_type = str(raw.get("employment_type") or "FULL_TIME").strip()
    date_of_joining = _parse_date(raw.get("date_of_joining"))
    date_of_birth = _parse_date(raw.get("date_of_birth"))
    probation_end_date = _parse_date(raw.get("probation_end_date"))
    confirmation_date = _parse_date(raw.get("confirmation_date"))
    pan = str(raw.get("pan") or "").strip().upper() or None
    aadhaar = _digits_only(raw.get("aadhaar"))
    bank_account = _digits_only(raw.get("bank_account"))
    bank_ifsc = str(raw.get("bank_ifsc") or "").strip().upper() or None
    epf_uan = _digits_only(raw.get("epf_uan"))
    esic_number = _digits_only(raw.get("esic_number"))
    biometric_consent = _parse_bool(raw.get("biometric_consent"))
    is_active = _parse_bool(raw.get("is_active"), default=True)
    create_login = _parse_bool(raw.get("create_login"), default=False)
    email = str(raw.get("email") or "").strip().lower() or None
    password = str(raw.get("password") or "").strip() or None

    if not employee_code:
        errors.append("employee_code is required")
    if not full_name:
        errors.append("full_name is required")
    if not date_of_joining:
        errors.append("date_of_joining is required")
    if not branch_name:
        errors.append("branch_name is required")

    if department_name and not branch_name:
        errors.append("department_name requires a valid branch_name")
    if designation_name and not department_name:
        errors.append("designation_name requires a valid department_name")
    errors.extend(org_plan.errors(branch_name, department_name, designation_name))

    policy_id: UUID | None = None
    if policy_code:
        policy = policies_by_code.get(policy_code)
        if not policy:
            errors.append(f"Policy '{policy_code}' not found or inactive in this tenant")
        else:
            policy_id = policy.id

    if employee_code:
        if employee_code in existing_codes:
            errors.append(f"Employee code '{employee_code}' already exists in this tenant")
        if employee_code in in_file_codes:
            errors.append(f"Duplicate employee code '{employee_code}' within the file")
        in_file_codes.add(employee_code)

    if create_login:
        if not email:
            errors.append("email is required when create_login is true")
        elif email is not None and ("@" not in email or "." not in email.rsplit("@", 1)[-1]):
            errors.append(f"Invalid email address '{email}'")
        elif email in existing_emails:
            errors.append(f"Email '{email}' already exists in this tenant")
        elif email in in_file_emails:
            errors.append(f"Duplicate email '{email}' within the file")
        else:
            if email is not None:
                in_file_emails.add(email)
        if not password:
            password = _generate_temp_password()

    if errors:
        return {
            "row": row_no,
            "employee_code": employee_code or None,
            "full_name": full_name,
            "errors": errors,
            "valid": False,
            "create": None,
            "create_login": create_login,
            "email": email,
            "password": password,
            "branch_name": branch_name,
            "department_name": department_name,
            "designation_name": designation_name,
        }

    assert date_of_joining is not None
    try:
        employee_create = EmployeeCreate(
            employee_code=employee_code,
            full_name=full_name,
            branch_id=UUID(int=0),  # placeholder; resolved during creation
            department_id=None,
            designation_id=None,
            policy_id=policy_id,
            designation=designation_name or None,
            date_of_joining=date_of_joining,
            date_of_birth=date_of_birth,
            employment_type=employment_type,
            probation_end_date=probation_end_date,
            confirmation_date=confirmation_date,
            pan=pan,
            aadhaar=aadhaar,
            bank_account=bank_account,
            bank_ifsc=bank_ifsc,
            epf_uan=epf_uan,
            esic_number=esic_number,
            biometric_consent=biometric_consent,
            is_active=is_active,
        )
    except ValidationError as exc:
        return {
            "row": row_no,
            "employee_code": employee_code or None,
            "full_name": full_name,
            "errors": [f"{err['loc'][0]}: {err['msg']}" for err in exc.errors()],
            "valid": False,
            "create": None,
            "create_login": create_login,
            "email": email,
            "password": password,
            "branch_name": branch_name,
            "department_name": department_name,
            "designation_name": designation_name,
        }

    return {
        "row": row_no,
        "employee_code": employee_code,
        "full_name": full_name,
        "errors": [],
        "valid": True,
        "create": employee_create,
        "create_login": create_login,
        "email": email,
        "password": password,
        "branch_name": branch_name,
        "department_name": department_name,
        "designation_name": designation_name,
    }


async def _ensure_branch(
    session: AsyncSession,
    tenant_id: UUID,
    branch_name: str,
    used_codes: set[str],
    cache: dict[str, Branch],
    max_len: int = 20,
) -> Branch:
    key = branch_name.lower()
    if key in cache:
        return cache[key]
    code = _next_code(used_codes, branch_name, max_len=max_len)
    branch = Branch(
        id=uuid4(),
        tenant_id=tenant_id,
        name=branch_name.strip(),
        code=code,
        is_active=True,
        created_at=datetime.now(UTC),
    )
    session.add(branch)
    await session.flush()
    cache[key] = branch
    return branch


async def _ensure_department(
    session: AsyncSession,
    tenant_id: UUID,
    branch_id: UUID,
    dept_name: str,
    used_codes: set[str],
    cache: dict[tuple[str, UUID], Department],
    max_len: int = 20,
) -> Department:
    key = (dept_name.lower(), branch_id)
    if key in cache:
        return cache[key]
    code = _next_code(used_codes, dept_name, max_len=max_len)
    department = Department(
        id=uuid4(),
        tenant_id=tenant_id,
        branch_id=branch_id,
        name=dept_name.strip(),
        code=code,
        is_active=True,
        created_at=datetime.now(UTC),
    )
    session.add(department)
    await session.flush()
    cache[key] = department
    return department


async def _ensure_designation(
    session: AsyncSession,
    tenant_id: UUID,
    department_id: UUID,
    desig_name: str,
    used_codes: set[str],
    cache: dict[tuple[str, UUID], Designation],
) -> Designation:
    key = (desig_name.lower(), department_id)
    if key in cache:
        return cache[key]
    now = datetime.now(UTC)
    code = _next_code(used_codes, desig_name, max_len=30)
    designation = Designation(
        id=uuid4(),
        tenant_id=tenant_id,
        department_id=department_id,
        code=code,
        name=desig_name.strip(),
        is_active=True,
        created_at=now,
        updated_at=now,
    )
    session.add(designation)
    await session.flush()
    cache[key] = designation
    return designation


async def _create_employee_record(
    session: AsyncSession,
    tenant_id: UUID,
    payload: EmployeeCreate,
    actor_user_id: UUID | None,
) -> Employee:
    context = str(tenant_id)
    now = datetime.now(UTC)
    designation_name = payload.designation
    emp = Employee(
        id=uuid4(),
        tenant_id=tenant_id,
        user_id=None,
        branch_id=payload.branch_id,
        department_id=payload.department_id,
        designation_id=payload.designation_id,
        policy_id=payload.policy_id,
        employee_code=payload.employee_code.strip(),
        full_name=payload.full_name.strip(),
        designation=designation_name,
        date_of_joining=payload.date_of_joining,
        date_of_birth=payload.date_of_birth,
        employment_type=payload.employment_type,
        probation_end_date=payload.probation_end_date,
        confirmation_date=payload.confirmation_date,
        pan_encrypted=encrypt_pii(payload.pan, context=context),
        pan_fingerprint=fingerprint_pii(payload.pan, context),
        aadhaar_encrypted=encrypt_pii(payload.aadhaar, context=context),
        aadhaar_fingerprint=fingerprint_pii(payload.aadhaar, context),
        bank_account_encrypted=encrypt_pii(payload.bank_account, context=context),
        bank_ifsc_encrypted=encrypt_pii(payload.bank_ifsc, context=context),
        epf_uan_encrypted=encrypt_pii(payload.epf_uan, context=context),
        epf_uan_fingerprint=fingerprint_pii(payload.epf_uan, context),
        esic_number_encrypted=encrypt_pii(payload.esic_number, context=context),
        esic_number_fingerprint=fingerprint_pii(payload.esic_number, context),
        is_active=payload.is_active,
        biometric_consent_at=datetime.now(UTC) if payload.biometric_consent else None,
        created_at=now,
        updated_at=now,
    )
    await emp_repo.insert_employee(session, emp)
    if payload.policy_id is not None:
        from app.modules.policies.service import assign_policy_with_effective_date

        await assign_policy_with_effective_date(
            session,
            tenant_id,
            emp,
            payload.policy_id,
            effective_from=payload.policy_effective_from or payload.date_of_joining,
            reason=payload.policy_reason or "Initial assignment on import",
            actor_user_id=actor_user_id,
        )
    if payload.biometric_consent:
        await insert_consent_event(session, tenant_id, emp.id, "GRANTED", actor_user_id)
    return emp


async def _provision_portal_login(
    session: AsyncSession,
    tenant_id: UUID,
    emp: Employee,
    email: str,
    password: str,
) -> None:
    now = datetime.now(UTC)
    user = User(
        id=uuid4(),
        tenant_id=tenant_id,
        email=email.strip().lower(),
        full_name=emp.full_name,
        hashed_password=hash_password(password),
        is_active=True,
        must_change_password=True,
        created_at=now,
    )
    session.add(user)
    try:
        await session.flush()
    except IntegrityError as exc:
        raise ProblemError(409, "Email already exists", f"A user with email '{email}' already exists.") from exc

    emp_role = await _find_employee_role(session, tenant_id)
    if emp_role is not None:
        session.add(UserRole(id=uuid4(), tenant_id=tenant_id, user_id=user.id, role_id=emp_role.id))
        await session.flush()

    emp.user_id = user.id
    emp.updated_at = now
    await emp_repo.flush_employee(session)


class _RowFailed(Exception):
    """One uploaded row could not be saved. The message never includes a password."""

    def __init__(self, row: _RowResult, message: str) -> None:
        super().__init__(message)
        self.row = row
        self.message = message


def _org_snapshot(
    branches: dict[str, Branch],
    departments: dict[tuple[str, UUID], Department],
    designations: dict[tuple[str, UUID], Designation],
    branch_codes: set[str],
    department_codes: set[str],
    designation_codes: set[str],
) -> tuple[set[str], set[tuple[str, UUID]], set[tuple[str, UUID]], set[str], set[str], set[str]]:
    return (
        set(branches),
        set(departments),
        set(designations),
        set(branch_codes),
        set(department_codes),
        set(designation_codes),
    )


def _restore_org_snapshot(
    snapshot: tuple[set[str], set[tuple[str, UUID]], set[tuple[str, UUID]], set[str], set[str], set[str]],
    branches: dict[str, Branch],
    departments: dict[tuple[str, UUID], Department],
    designations: dict[tuple[str, UUID], Designation],
    branch_codes: set[str],
    department_codes: set[str],
    designation_codes: set[str],
) -> None:
    branch_keys, department_keys, designation_keys, saved_branch_codes, saved_dept_codes, saved_desig_codes = snapshot
    for branch_key in list(branches):
        if branch_key not in branch_keys:
            del branches[branch_key]
    for department_key in list(departments):
        if department_key not in department_keys:
            del departments[department_key]
    for designation_key in list(designations):
        if designation_key not in designation_keys:
            del designations[designation_key]
    branch_codes.intersection_update(saved_branch_codes)
    department_codes.intersection_update(saved_dept_codes)
    designation_codes.intersection_update(saved_desig_codes)


def _record_import_failure(
    invalid_rows: list[_RowResult],
    preview_rows: list[BulkUploadRowPreviewOut],
    row: _RowResult,
    message: str,
) -> None:
    invalid_rows.append(
        {
            "row": row["row"],
            "employee_code": row["employee_code"],
            "full_name": row["full_name"],
            "errors": [message],
            "valid": False,
            "create": None,
            "create_login": False,
            "email": None,
            "password": None,
            "branch_name": row["branch_name"],
            "department_name": row["department_name"],
            "designation_name": row["designation_name"],
        }
    )
    for preview in preview_rows:
        if preview.row == row["row"]:
            preview.status = "ERROR"
            preview.errors = [*preview.errors, message]
            return


def _failure_detail(exc: Exception) -> str:
    """A row-failure message that never includes a password."""
    if isinstance(exc, _RowFailed):
        return exc.message
    if isinstance(exc, ProblemError):
        return exc.detail
    return "This row could not be saved."


async def _write_uploaded_row(
    session: AsyncSession,
    tenant_id: UUID,
    row: _RowResult,
    actor_user_id: UUID | None,
    used_branch_codes: set[str],
    used_dept_codes: set[str],
    used_desig_codes: set[str],
    created_branches: dict[str, Branch],
    created_departments: dict[tuple[str, UUID], Department],
    created_designations: dict[tuple[str, UUID], Designation],
) -> EmployeeCredentialOut | None:
    base_create = row["create"]
    if base_create is None:
        raise _RowFailed(row, "This row could not be saved.")
    branch = await _ensure_branch(
        session, tenant_id, row["branch_name"], used_branch_codes, created_branches, max_len=20
    )
    department_id: UUID | None = None
    designation_id: UUID | None = None
    designation_name: str | None = base_create.designation
    if row["department_name"]:
        department = await _ensure_department(
            session,
            tenant_id,
            branch.id,
            row["department_name"],
            used_dept_codes,
            created_departments,
            max_len=20,
        )
        department_id = department.id
        if row["designation_name"]:
            designation = await _ensure_designation(
                session,
                tenant_id,
                department_id,
                row["designation_name"],
                used_desig_codes,
                created_designations,
            )
            designation_id = designation.id
            designation_name = designation.name
    employee_create = EmployeeCreate(
        employee_code=base_create.employee_code,
        full_name=base_create.full_name,
        branch_id=branch.id,
        department_id=department_id,
        designation_id=designation_id,
        policy_id=base_create.policy_id,
        designation=designation_name,
        date_of_joining=base_create.date_of_joining,
        date_of_birth=base_create.date_of_birth,
        employment_type=base_create.employment_type,
        probation_end_date=base_create.probation_end_date,
        confirmation_date=base_create.confirmation_date,
        pan=base_create.pan,
        aadhaar=base_create.aadhaar,
        bank_account=base_create.bank_account,
        bank_ifsc=base_create.bank_ifsc,
        epf_uan=base_create.epf_uan,
        esic_number=base_create.esic_number,
        biometric_consent=base_create.biometric_consent,
        is_active=base_create.is_active,
    )
    employee = await _create_employee_record(session, tenant_id, employee_create, actor_user_id)
    if not row["create_login"]:
        return None
    email = row["email"]
    if email is None:
        raise _RowFailed(row, "email is required when create_login is true.")
    password = row["password"] or _generate_temp_password()
    await _provision_portal_login(session, tenant_id, employee, email, password)
    return EmployeeCredentialOut(
        employee_code=row["employee_code"] or "",
        full_name=employee_create.full_name,
        email=email,
        password=password,
    )


async def bulk_upload_employees(
    session: AsyncSession,
    tenant_id: UUID,
    rows: list[dict[str, str | None]],
    dry_run: bool,
    mode: Literal["atomic", "partial"],
    actor_user_id: UUID | None = None,
    permissions: set[str] | None = None,
) -> BulkUploadResult:
    """Validate and (optionally) create employees from parsed bulk-upload rows."""
    if len(rows) > 1000:
        raise ProblemError(400, "Too many rows", "Bulk upload supports a maximum of 1000 rows.")

    branches = await branch_repo.list_branches_by_tenant(session, tenant_id)
    used_branch_codes: set[str] = {b.code.strip().upper() for b in branches}

    departments = await dept_repo.list_departments_by_tenant(session, tenant_id)
    used_dept_codes: set[str] = set()
    for dept in departments:
        if dept.is_active:
            used_dept_codes.add(dept.code.strip().upper())

    designations = await desig_repo.list_designations_by_tenant(session, tenant_id)
    used_desig_codes: set[str] = set()
    for designation in designations:
        if designation.is_active:
            used_desig_codes.add(designation.code.strip().upper())

    policies = await list_policies(session, tenant_id, is_active=True)
    policies_by_code: Mapping[str, PolicyMaster] = {p.code.strip().upper(): p for p in policies}

    existing_codes = set(
        (await session.scalars(select(Employee.employee_code).where(Employee.tenant_id == tenant_id))).all()
    )
    existing_emails = set(
        (await session.scalars(select(User.email).where(User.tenant_id == tenant_id))).all()
    )
    in_file_codes: set[str] = set()
    in_file_emails: set[str] = set()
    results: list[_RowResult] = []
    org_plan = _OrgPlan(branches, departments, designations, set(permissions or ()))

    created_branches: dict[str, Branch] = {
        b.name.strip().lower(): b for b in branches if b.is_active
    }
    created_departments: dict[tuple[str, UUID], Department] = {
        (dept.name.strip().lower(), dept.branch_id): dept for dept in departments if dept.is_active
    }
    created_designations: dict[tuple[str, UUID], Designation] = {
        (designation.name.strip().lower(), designation.department_id): designation
        for designation in designations
        if designation.is_active
    }

    for index, raw in enumerate(rows, start=2):
        results.append(
            _validate_upload_row(
                raw,
                index,
                policies_by_code,
                existing_codes,
                existing_emails,
                in_file_codes,
                in_file_emails,
                org_plan,
            )
        )

    valid_rows = [r for r in results if r["valid"]]
    invalid_rows = [r for r in results if not r["valid"]]

    preview_rows: list[BulkUploadRowPreviewOut] = [
        BulkUploadRowPreviewOut(
            row=r["row"],
            employee_code=r["employee_code"] or "",
            full_name=r["full_name"],
            branch_name=r["branch_name"] or None,
            department_name=r["department_name"] or None,
            designation_name=r["designation_name"] or None,
            create_login=bool(r["create_login"]),
            status="VALID" if r["valid"] else "ERROR",
            errors=list(r["errors"]),
        )
        for r in results
    ]
    valid_count = len(valid_rows)

    created_count = 0
    credentials: list[EmployeeCredentialOut] = []

    if not dry_run:
        if mode == "atomic" and invalid_rows:
            return BulkUploadResult(
                dry_run=False,
                mode=mode,
                total_rows=len(rows),
                created_count=0,
                valid_count=valid_count,
                error_count=len(invalid_rows),
                preview_rows=preview_rows,
                errors=[
                    BulkUploadErrorOut(row=r["row"], employee_code=r["employee_code"], message=msg)
                    for r in invalid_rows
                    for msg in r["errors"]
                ],
                created_credentials=[],
            )

        async def _save_row(row: _RowResult) -> EmployeeCredentialOut | None:
            return await _write_uploaded_row(
                session,
                tenant_id,
                row,
                actor_user_id,
                used_branch_codes,
                used_dept_codes,
                used_desig_codes,
                created_branches,
                created_departments,
                created_designations,
            )

        if mode == "atomic" and valid_rows:
            current = valid_rows[0]
            try:
                async with session.begin_nested():
                    for current in valid_rows:
                        credential = await _save_row(current)
                        created_count += 1
                        if credential is not None:
                            credentials.append(credential)
            except (IntegrityError, ProblemError, _RowFailed) as exc:
                created_count = 0
                credentials = []
                _record_import_failure(
                    invalid_rows,
                    preview_rows,
                    current,
                    f"{_failure_detail(exc)} No rows from this file were saved.",
                )
        else:
            for row in valid_rows:
                snapshot = _org_snapshot(
                    created_branches,
                    created_departments,
                    created_designations,
                    used_branch_codes,
                    used_dept_codes,
                    used_desig_codes,
                )
                try:
                    async with session.begin_nested():
                        credential = await _save_row(row)
                except (IntegrityError, ProblemError, _RowFailed) as exc:
                    _restore_org_snapshot(
                        snapshot,
                        created_branches,
                        created_departments,
                        created_designations,
                        used_branch_codes,
                        used_dept_codes,
                        used_desig_codes,
                    )
                    _record_import_failure(invalid_rows, preview_rows, row, _failure_detail(exc))
                    continue
                created_count += 1
                if credential is not None:
                    credentials.append(credential)

    error_entries: list[BulkUploadErrorOut] = []
    for row in invalid_rows:
        for msg in row["errors"]:
            error_entries.append(
                BulkUploadErrorOut(row=row["row"], employee_code=row["employee_code"], message=msg)
            )

    return BulkUploadResult(
        dry_run=dry_run,
        mode=mode,
        total_rows=len(rows),
        created_count=created_count,
        valid_count=valid_count,
        error_count=len(error_entries),
        preview_rows=preview_rows,
        errors=error_entries,
        created_credentials=credentials,
    )


