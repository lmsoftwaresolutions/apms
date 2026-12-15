import asyncio
from datetime import UTC, date, datetime
from typing import TypedDict
from uuid import UUID, uuid4

from sqlalchemy import select, text

from app.core.database import MigrateSession
from app.core.security import hash_password
from app.models.branch import Branch
from app.models.employee import Employee
from app.models.iam import Permission, Role, RolePermission, Tenant, User, UserRole
from app.modules.tenancy.features import DEFAULT_EDITION, DEFAULT_PLAN
from app.models.policy import PolicyMaster
from app.modules.departments.repository import get_department_by_code
from app.modules.departments.schemas import DepartmentCreate
from app.modules.departments.service import create_department

class SeedTenant(TypedDict):
    name: str
    subdomain: str
    display_name: str
    users: tuple[tuple[str, str, str, str], ...]
    branch: tuple[str, str]
    departments: tuple[tuple[str, str], ...]
    employees: tuple[tuple[str, str, str, str | None], ...]


PASSWORD = "ChangeMe-Admin-1"
SUPERVISOR_PASSWORD = "ChangeMe-Supervisor-1"
EMPLOYEE_PASSWORD = "ChangeMe-Worker-1"

TENANTS: tuple[SeedTenant, ...] = (
    {
        "name": "North Mill",
        "subdomain": "northmill",
        "display_name": "North Mill",
        "users": (
            ("admin@northmill.example", "North Mill Admin", PASSWORD, "TENANT_ADMIN"),
            ("supervisor@northmill.example", "Shift Supervisor", SUPERVISOR_PASSWORD, "SUPERVISOR"),
            ("worker1@northmill.example", "Aarav Sharma", EMPLOYEE_PASSWORD, "EMPLOYEE"),
        ),
        "branch": ("Main Gate", "MAIN"),
        "departments": (("Spinning", "SPIN"), ("Weaving", "WEAV")),
        "employees": (
            ("EMP001", "Aarav Sharma", "SPIN", "worker1@northmill.example"),
            ("EMP002", "Priya Verma", "WEAV", None),
        ),
    },
    {
        "name": "South Mill",
        "subdomain": "southmill",
        "display_name": "South Mill",
        "users": (("admin@southmill.example", "South Mill Admin", PASSWORD, "TENANT_ADMIN"),),
        "branch": ("Dock", "DOCK"),
        "departments": (("Logistics", "LOG"),),
        "employees": (),
    },
)

ROLE_NAMES = {
    "TENANT_ADMIN": "Tenant admin",
    "SUPERVISOR": "Shift supervisor",
    "EMPLOYEE": "Employee",
}


async def seed() -> None:
    async with MigrateSession() as session:
        privileged = await session.scalar(
            text("SELECT rolsuper OR rolbypassrls FROM pg_roles WHERE rolname = current_user")
        )
        if not privileged:
            raise SystemExit("DATABASE_URL_MIGRATE must be a superuser or BYPASSRLS role so seed can see every tenant.")

        catalog = list((await session.scalars(select(Permission))).all())
        by_code = {row.code: row for row in catalog}
        bundles = {
            "TENANT_ADMIN": list(by_code),
            "SUPERVISOR": [
                "org.branch.read",
                "org.branch.update",
                "org.department.read",
                "org.department.update",
                "org.designation.read",
                "org.designation.update",
                "attendance.regularization.create",
                "attendance.regularization.read",
                "attendance.regularization.review",
                "attendance.rollup.read",
                "leave.holiday.manage",
                "leave.request.read",
                "leave.request.review",
                "muster.export.read",
                "policy.master.read",
                "work_mode.request.read",
                "work_mode.request.review",
                "policy_override:read",
                "overtime_record:create",
                "overtime_record:read",
                "overtime_record:update",
                "policy.override.read",
                "overtime.record.create",
                "overtime.record.read",
                "overtime.record.update",
            ],
            "EMPLOYEE": [
                "org.branch.read",
                "org.department.read",
                "org.designation.read",
                "ess.calendar.read",
                "attendance.regularization.create",
                "attendance.regularization.read",
                "leave.request.create",
                "leave.request.read",
                "work_mode.request.create",
                "work_mode.request.read",
                "overtime_record:read",
                "overtime.record.read",
            ],
        }

        for spec in TENANTS:
            tenant = await session.scalar(select(Tenant).where(Tenant.subdomain == spec["subdomain"]))
            if tenant is None:
                tenant = Tenant(
                    id=uuid4(),
                    name=spec["name"],
                    subdomain=spec["subdomain"],
                    display_name=spec["display_name"],
                    logo_url=None,
                    is_active=True,
                    edition=DEFAULT_EDITION,
                    plan_code=DEFAULT_PLAN,
                    status="ACTIVE",
                    trial_ends_at=None,
                    created_at=datetime.now(UTC),
                )
                session.add(tenant)
                await session.flush()

            roles: dict[str, Role] = {}
            for code, name in ROLE_NAMES.items():
                role = await session.scalar(select(Role).where(Role.tenant_id == tenant.id, Role.code == code))
                if role is None:
                    role = Role(
                        id=uuid4(),
                        tenant_id=tenant.id,
                        code=code,
                        name=name,
                        is_system=True,
                        created_at=tenant.created_at,
                    )
                    session.add(role)
                    await session.flush()
                roles[code] = role

                existing_perm_ids = set(
                    (
                        await session.scalars(
                            select(RolePermission.permission_id).where(
                                RolePermission.tenant_id == tenant.id,
                                RolePermission.role_id == role.id,
                            )
                        )
                    ).all()
                )
                for permission_code in bundles[code]:
                    if permission_code in by_code and by_code[permission_code].id not in existing_perm_ids:
                        session.add(
                            RolePermission(
                                id=uuid4(),
                                tenant_id=tenant.id,
                                role_id=role.id,
                                permission_id=by_code[permission_code].id,
                            )
                        )

            for email, full_name, password, role_code in spec["users"]:
                user = await session.scalar(select(User).where(User.email == email))
                if user is None:
                    user = User(
                        id=uuid4(),
                        tenant_id=tenant.id,
                        email=email,
                        full_name=full_name,
                        hashed_password=hash_password(password),
                        is_active=True,
                        created_at=tenant.created_at,
                    )
                    session.add(user)
                    await session.flush()
                    session.add(UserRole(id=uuid4(), tenant_id=tenant.id, user_id=user.id, role_id=roles[role_code].id))

            branch_name, branch_code = spec["branch"]
            existing_branch = await session.scalar(
                select(Branch).where(Branch.tenant_id == tenant.id, Branch.code == branch_code)
            )
            if existing_branch is None:
                existing_branch = Branch(
                    id=uuid4(),
                    tenant_id=tenant.id,
                    name=branch_name,
                    code=branch_code,
                    is_active=True,
                    created_at=tenant.created_at,
                )
                session.add(existing_branch)
                await session.flush()

            dept_ids: dict[str, UUID] = {}
            for dept_name, dept_code in spec["departments"]:
                existing_dept = await get_department_by_code(session, tenant.id, existing_branch.id, dept_code)
                if existing_dept is None:
                    created_dept = await create_department(
                        session,
                        tenant.id,
                        DepartmentCreate(branch_id=existing_branch.id, name=dept_name, code=dept_code),
                    )
                    dept_ids[dept_code] = created_dept.id
                else:
                    dept_ids[dept_code] = existing_dept.id

            # Create default policy for this tenant if it doesn't exist
            default_policy = await session.scalar(
                select(PolicyMaster).where(PolicyMaster.tenant_id == tenant.id, PolicyMaster.code == "DEFAULT")
            )
            if default_policy is None:
                default_policy = PolicyMaster(
                    id=uuid4(),
                    tenant_id=tenant.id,
                    code="DEFAULT",
                    name="Default Attendance Policy",
                    description="Default policy for attendance calculations",
                    half_day_work_duration_minutes=240,
                    full_day_work_duration_minutes=480,
                    is_active=True,
                    created_at=datetime.now(UTC),
                    updated_at=datetime.now(UTC),
                )
                session.add(default_policy)
                await session.flush()

            for emp_code, emp_name, dept_code, linked_email in spec["employees"]:
                existing_emp = await session.scalar(
                    select(Employee).where(
                        Employee.tenant_id == tenant.id,
                        Employee.employee_code == emp_code,
                    )
                )
                if existing_emp is None:
                    linked_user_id = None
                    if linked_email:
                        linked_user = await session.scalar(
                            select(User).where(User.tenant_id == tenant.id, User.email == linked_email)
                        )
                        if linked_user is not None:
                            linked_user_id = linked_user.id
                    now = datetime.now(UTC)
                    session.add(
                        Employee(
                            id=uuid4(),
                            tenant_id=tenant.id,
                            user_id=linked_user_id,
                            branch_id=existing_branch.id,
                            department_id=dept_ids.get(dept_code),
                            policy_id=default_policy.id,
                            employee_code=emp_code,
                            full_name=emp_name,
                            date_of_joining=date(2025, 1, 15),
                            employment_type="FULL_TIME",
                            is_active=True,
                            created_at=now,
                            updated_at=now,
                        )
                    )
                    await session.flush()

        await session.commit()


if __name__ == "__main__":
    asyncio.run(seed())
