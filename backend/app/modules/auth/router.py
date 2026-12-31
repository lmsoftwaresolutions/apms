from typing import Annotated

from fastapi import APIRouter, Depends

from app.api.deps import CurrentUser, SessionDep, get_current_user, require_permission
from app.modules.auth import service as auth_service
from app.modules.auth.schemas import (
    ChangePasswordIn,
    EmployeeLoginIn,
    LoginIn,
    MeOut,
    SetupPasswordIn,
    TenantOut,
    TenantUpdate,
    TokenOut,
)

router = APIRouter(prefix="/auth", tags=["auth"])


@router.post("/login", response_model=TokenOut, summary="Sign in with email and password")
async def login(payload: LoginIn, session: SessionDep) -> TokenOut:
    return await auth_service.authenticate_user(session, payload)


@router.post("/login/employee", response_model=TokenOut, summary="Sign in with company code and employee code")
async def login_employee(payload: EmployeeLoginIn, session: SessionDep) -> TokenOut:
    return await auth_service.authenticate_employee(session, payload)


@router.post("/change-password", status_code=204, summary="Change current user password")
async def change_password(
    payload: ChangePasswordIn,
    session: SessionDep,
    current: Annotated[CurrentUser, Depends(get_current_user)],
) -> None:
    await auth_service.change_password(session, current.tenant_id, current.user.id, payload)


@router.post("/setup-password", status_code=204, summary="Set password from one-time invite link")
async def setup_password(payload: SetupPasswordIn) -> None:
    await auth_service.setup_password(payload)


@router.get("/me", response_model=MeOut, summary="Current user, tenant, and permissions")
async def me(current: Annotated[CurrentUser, Depends(get_current_user)], session: SessionDep) -> MeOut:
    return await auth_service.get_current_user_profile(
        session,
        current.tenant_id,
        current.user.id,
        current.user.email,
        current.user.full_name,
    )


@router.patch("/tenant", response_model=TenantOut, summary="Update tenant display name or logo")
async def update_tenant(
    payload: TenantUpdate,
    session: SessionDep,
    current: Annotated[CurrentUser, Depends(require_permission("org.tenant.update"))],
) -> TenantOut:
    return await auth_service.update_tenant_profile(session, current.tenant_id, payload)
