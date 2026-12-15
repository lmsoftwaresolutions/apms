from uuid import UUID

from sqlalchemy.ext.asyncio import AsyncSession

from app.core.errors import ProblemError
from app.core.security import create_access_token, hash_password, verify_password
from app.models.iam import Tenant
from app.modules.auth import repository as auth_repo
from app.modules.auth.schemas import (
    ChangePasswordIn,
    EmployeeLoginIn,
    LoginIn,
    MeOut,
    TenantOut,
    TenantUpdate,
    TokenOut,
)
from app.modules.employees import repository as emp_repo
from app.modules.iam import repository as iam_repo
from app.modules.tenancy.features import sign_in_allowed


async def _issue_token_for_lookup(
    session: AsyncSession,
    lookup: auth_repo.LoginLookup | None,
    password: str,
    error_detail: str,
) -> TokenOut:
    if lookup is None:
        raise ProblemError(401, "Sign-in failed", error_detail)

    user = await iam_repo.get_user_by_id(session, lookup.user_id)
    tenant = await iam_repo.get_tenant(session, lookup.tenant_id)
    if user is None or tenant is None or not tenant.is_active or not user.is_active:
        raise ProblemError(401, "Sign-in failed", error_detail)
    if not sign_in_allowed(tenant.status):
        raise ProblemError(401, "Sign-in failed", "This workspace is not open for sign-in.")
    if not verify_password(password, lookup.hashed_password):
        raise ProblemError(401, "Sign-in failed", error_detail)

    token = create_access_token(user.id, user.tenant_id)
    return TokenOut(access_token=token, must_change_password=bool(user.must_change_password))


async def authenticate_user(session: AsyncSession, payload: LoginIn) -> TokenOut:
    lookup = await auth_repo.lookup_login(session, payload.email)
    return await _issue_token_for_lookup(
        session,
        lookup,
        payload.password,
        "Email or password is wrong, or the account is inactive.",
    )


async def authenticate_employee(session: AsyncSession, payload: EmployeeLoginIn) -> TokenOut:
    lookup = await auth_repo.lookup_employee_login(session, payload.subdomain, payload.employee_code)
    return await _issue_token_for_lookup(
        session,
        lookup,
        payload.password,
        "Company code, employee code, or password is wrong, or the account is inactive.",
    )


async def change_password(
    session: AsyncSession,
    tenant_id: UUID,
    user_id: UUID,
    payload: ChangePasswordIn,
) -> None:
    user = await iam_repo.get_user_by_id(session, user_id)
    if user is None or user.tenant_id != tenant_id or not user.is_active:
        raise ProblemError(404, "User not found", "Current user account does not exist or is inactive.")
    if not verify_password(payload.current_password, user.hashed_password):
        raise ProblemError(401, "Invalid current password", "The current password you entered is incorrect.")
    if payload.current_password == payload.new_password:
        raise ProblemError(422, "Invalid new password", "New password must be different from your current password.")
    user.hashed_password = hash_password(payload.new_password)
    user.must_change_password = False
    await session.flush()


async def get_current_user_profile(
    session: AsyncSession,
    tenant_id: UUID,
    user_id: UUID,
    email: str,
    full_name: str,
) -> MeOut:
    tenant = await iam_repo.get_tenant(session, tenant_id)
    if tenant is None:
        raise ProblemError(404, "Tenant not found", "Current tenant does not exist.")

    permissions = sorted(await iam_repo.get_user_permissions(session, tenant_id, user_id))
    roles = await iam_repo.get_role_codes_for_user(session, tenant_id, user_id)
    emp = await emp_repo.get_employee_by_user_id(session, tenant_id, user_id)
    user = await iam_repo.get_user_by_id(session, user_id)
    return MeOut(
        id=user_id,
        email=email,
        full_name=full_name,
        tenant=_tenant_out(tenant),
        permissions=permissions,
        roles=roles,
        employee_id=emp.id if emp is not None else None,
        employee_code=emp.employee_code if emp is not None else None,
        must_change_password=bool(user.must_change_password) if user is not None else False,
    )


async def update_tenant_profile(session: AsyncSession, tenant_id: UUID, payload: TenantUpdate) -> TenantOut:
    tenant = await iam_repo.get_tenant(session, tenant_id)
    if tenant is None:
        raise ProblemError(404, "Tenant not found", "No tenant exists with this id.")

    clean_name: str | None = None
    if payload.display_name is not None:
        clean_name = payload.display_name.strip()
        if not clean_name:
            raise ProblemError(422, "Invalid display name", "Display name cannot be blank.")

    update_logo = "logo_url" in payload.model_fields_set
    clean_logo: str | None = None
    if update_logo and payload.logo_url is not None:
        stripped_logo = payload.logo_url.strip()
        if stripped_logo:
            if not stripped_logo.startswith(("https://", "http://", "/")):
                raise ProblemError(
                    422,
                    "Invalid logo URL",
                    "Logo URL must start with https://, http://, or /.",
                )
            clean_logo = stripped_logo

    updated = await iam_repo.update_tenant(
        session,
        tenant,
        clean_name,
        clean_logo,
        update_logo=update_logo,
        android_face_terminal_enabled=payload.android_face_terminal_enabled,
    )
    return _tenant_out(updated)


def _tenant_out(tenant: Tenant) -> TenantOut:
    return TenantOut(
        id=tenant.id,
        display_name=tenant.display_name,
        logo_url=tenant.logo_url,
        android_face_terminal_enabled=bool(tenant.android_face_terminal_enabled),
        edition=tenant.edition,
        plan_code=tenant.plan_code,
        status=tenant.status,
    )
