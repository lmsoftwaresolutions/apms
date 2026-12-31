"""Platform portal API endpoints for LM Software's internal team only."""

from __future__ import annotations

from typing import Annotated
from urllib.parse import urlsplit
from uuid import UUID

from fastapi import APIRouter, Depends, Header, Query, Request, Response, status

from app.api.deps import SessionDep
from app.core.config import settings
from app.core.errors import ProblemError
from app.modules.platform import service
from app.modules.platform.schemas import (
    PlatformBranchOut,
    PlatformDeviceCreateIn,
    PlatformDeviceOut,
    PlatformDeviceUpdateIn,
    PlatformEventPageOut,
    PlatformLoginIn,
    PlatformLoginOut,
    PlatformMeOut,
    PlatformResendInviteOut,
    PlatformSuspendIn,
    PlatformTenantCreateIn,
    PlatformTenantCreateOut,
    PlatformTenantDetailOut,
    PlatformTenantPageOut,
    PlatformTenantUpdateIn,
    PlatformVerifyIn,
    TenantFilter,
)

COOKIE = "apms_platform"
COOKIE_PATH = "/api/v1/platform"


async def _only_from_portal(x_portal: Annotated[str | None, Header(alias="X-Portal")] = None) -> None:
    if x_portal != "1":
        raise ProblemError(403, "Forbidden", "Open this in the platform portal.")


router = APIRouter(prefix="/platform", tags=["platform"], dependencies=[Depends(_only_from_portal)])


async def _token_hash(request: Request) -> str:
    token = request.cookies.get(COOKIE)
    if not token:
        raise ProblemError(401, "Sign-in required", "Please sign in.")
    return service.hash_token(token)


def _web_url(request: Request) -> str:
    if settings.env != "development":
        return settings.app_base_url.rstrip("/")
    origin = urlsplit(request.headers.get("origin") or "")
    if origin.scheme in ("http", "https") and origin.netloc:
        candidate = f"{origin.scheme}://{origin.netloc}"
        allowed = {url.rstrip("/") for url in settings.cors_origin_list}
        if candidate in allowed:
            return candidate
    return settings.app_base_url.rstrip("/")


TokenHashDep = Annotated[str, Depends(_token_hash)]


@router.post("/login", response_model=PlatformLoginOut, summary="Verify password and email OTP code")
async def login(payload: PlatformLoginIn, session: SessionDep) -> PlatformLoginOut:
    return await service.login(session, payload.email, payload.password)


@router.post("/login/verify", status_code=status.HTTP_204_NO_CONTENT, summary="Finish platform sign-in")
async def verify_login(payload: PlatformVerifyIn, response: Response, session: SessionDep) -> None:
    token = await service.verify_login(session, payload.ticket, payload.code)
    response.set_cookie(
        COOKIE,
        token,
        max_age=service.SESSION_HOURS * 3600,
        path=COOKIE_PATH,
        httponly=True,
        samesite="strict",
        secure=settings.env != "development",
    )


@router.post("/logout", status_code=status.HTTP_204_NO_CONTENT, summary="Sign out of platform portal")
async def logout(response: Response, token_hash: TokenHashDep, session: SessionDep) -> None:
    await service.logout(session, token_hash)
    response.delete_cookie(COOKIE, path=COOKIE_PATH)


@router.get("/me", response_model=PlatformMeOut, summary="Current platform admin")
async def me(token_hash: TokenHashDep, session: SessionDep) -> PlatformMeOut:
    return await service.me(session, token_hash)


@router.get("/tenants", response_model=PlatformTenantPageOut, summary="List tenants")
async def list_tenants(
    token_hash: TokenHashDep,
    session: SessionDep,
    search: Annotated[str | None, Query(max_length=100)] = None,
    tenant_status: Annotated[TenantFilter | None, Query(alias="status")] = None,
    limit: Annotated[int, Query(ge=1, le=100)] = 50,
    offset: Annotated[int, Query(ge=0)] = 0,
) -> PlatformTenantPageOut:
    return await service.list_tenants(
        session, token_hash, search=search, status=tenant_status, limit=limit, offset=offset
    )


@router.post(
    "/tenants",
    response_model=PlatformTenantCreateOut,
    status_code=status.HTTP_201_CREATED,
    summary="Create a tenant and email owner password setup link",
)
async def create_tenant(
    payload: PlatformTenantCreateIn,
    request: Request,
    token_hash: TokenHashDep,
    session: SessionDep,
) -> PlatformTenantCreateOut:
    return await service.create_tenant(session, token_hash, payload, web_url=_web_url(request))


@router.get("/tenants/{tenant_id}", response_model=PlatformTenantDetailOut, summary="Tenant detail")
async def get_tenant(
    tenant_id: UUID, token_hash: TokenHashDep, session: SessionDep
) -> PlatformTenantDetailOut:
    return await service.get_tenant_detail(session, token_hash, tenant_id)


@router.patch("/tenants/{tenant_id}", status_code=status.HTTP_204_NO_CONTENT, summary="Update tenant metadata/flags")
async def update_tenant(
    tenant_id: UUID,
    payload: PlatformTenantUpdateIn,
    token_hash: TokenHashDep,
    session: SessionDep,
) -> None:
    await service.update_tenant(session, token_hash, tenant_id, payload)


@router.post("/tenants/{tenant_id}/suspend", status_code=status.HTTP_204_NO_CONTENT, summary="Suspend tenant")
async def suspend_tenant(
    tenant_id: UUID,
    payload: PlatformSuspendIn,
    token_hash: TokenHashDep,
    session: SessionDep,
) -> None:
    await service.set_suspended(session, token_hash, tenant_id, suspend=True, reason=payload.reason)


@router.post("/tenants/{tenant_id}/resume", status_code=status.HTTP_204_NO_CONTENT, summary="Resume tenant")
async def resume_tenant(
    tenant_id: UUID, token_hash: TokenHashDep, session: SessionDep
) -> None:
    await service.set_suspended(session, token_hash, tenant_id, suspend=False, reason=None)


@router.post(
    "/tenants/{tenant_id}/resend-invite",
    response_model=PlatformResendInviteOut,
    summary="Issue a new password setup link for the tenant owner",
)
async def resend_invite(
    tenant_id: UUID,
    request: Request,
    token_hash: TokenHashDep,
    session: SessionDep,
) -> PlatformResendInviteOut:
    return await service.resend_owner_invite(
        session, token_hash, tenant_id, web_url=_web_url(request)
    )


@router.get(
    "/tenants/{tenant_id}/branches",
    response_model=list[PlatformBranchOut],
    summary="Minimal branch list for device assignment",
)
async def list_branches(
    tenant_id: UUID, token_hash: TokenHashDep, session: SessionDep
) -> list[PlatformBranchOut]:
    return await service.list_branches(session, token_hash, tenant_id)


@router.get(
    "/tenants/{tenant_id}/devices",
    response_model=list[PlatformDeviceOut],
    summary="List tenant devices (no secrets returned)",
)
async def list_devices(
    tenant_id: UUID, token_hash: TokenHashDep, session: SessionDep
) -> list[PlatformDeviceOut]:
    return await service.list_devices(session, token_hash, tenant_id)


@router.post(
    "/tenants/{tenant_id}/devices",
    response_model=PlatformDeviceOut,
    status_code=status.HTTP_201_CREATED,
    summary="Register a device (e.g. eTimeOffice) for a tenant",
)
async def create_device(
    tenant_id: UUID,
    payload: PlatformDeviceCreateIn,
    token_hash: TokenHashDep,
    session: SessionDep,
) -> PlatformDeviceOut:
    return await service.create_device(session, token_hash, tenant_id, payload)


@router.patch(
    "/tenants/{tenant_id}/devices/{device_id}",
    response_model=PlatformDeviceOut,
    summary="Update a tenant device or rotate credentials",
)
async def update_device(
    tenant_id: UUID,
    device_id: UUID,
    payload: PlatformDeviceUpdateIn,
    token_hash: TokenHashDep,
    session: SessionDep,
) -> PlatformDeviceOut:
    return await service.update_device(session, token_hash, tenant_id, device_id, payload)


@router.delete(
    "/tenants/{tenant_id}/devices/{device_id}",
    status_code=status.HTTP_204_NO_CONTENT,
    summary="Delete a tenant device",
)
async def delete_device(
    tenant_id: UUID,
    device_id: UUID,
    token_hash: TokenHashDep,
    session: SessionDep,
) -> None:
    await service.delete_device(session, token_hash, tenant_id, device_id)


@router.get("/history", response_model=PlatformEventPageOut, summary="Platform audit history")
async def get_history(
    token_hash: TokenHashDep,
    session: SessionDep,
    limit: int = Query(50, ge=1, le=100),
    offset: int = Query(0, ge=0),
) -> PlatformEventPageOut:
    return await service.get_history(session, token_hash, limit=limit, offset=offset)
