"""Business logic for the LM Software platform admin portal."""

from __future__ import annotations

import hashlib
import hmac
import json
import logging
import secrets
from collections.abc import AsyncIterator
from contextlib import asynccontextmanager
from datetime import UTC, datetime, timedelta
from urllib.parse import quote
from uuid import UUID, uuid4

from redis.asyncio import Redis
from sqlalchemy import select, update
from sqlalchemy.exc import DBAPIError, IntegrityError
from sqlalchemy.ext.asyncio import AsyncSession

from app.adapters.email import EmailService
from app.core.config import settings
from app.core.crypto import encrypt_pii
from app.core.database import MigrateSession
from app.core.errors import ProblemError
from app.core.security import hash_password, verify_password
from app.models.branch import Branch
from app.models.iam import (
    PasswordSetupToken,
    Permission,
    Role,
    RolePermission,
    Tenant,
    User,
    UserRole,
)
from app.models.policy import PolicyMaster
from app.modules.platform import repository as repo
from app.modules.platform.schemas import (
    PlatformBranchOut,
    PlatformDeviceCreateIn,
    PlatformDeviceOut,
    PlatformDeviceUpdateIn,
    PlatformEventOut,
    PlatformEventPageOut,
    PlatformLoginOut,
    PlatformMeOut,
    PlatformResendInviteOut,
    PlatformTenantCreateIn,
    PlatformTenantCreateOut,
    PlatformTenantDetailOut,
    PlatformTenantOut,
    PlatformTenantPageOut,
    PlatformTenantUpdateIn,
    TenantSetupOut,
)

logger = logging.getLogger(__name__)

SESSION_HOURS = 8
OTP_MINUTES = 10
SETUP_TOKEN_HOURS = 72
_TICKET_PREFIX = "apms_platform_login:"
_TICKET_TRIES_PREFIX = "apms_platform_otp_tries:"
_LOGIN_TRIES_PREFIX = "apms_platform_login_tries:"
_MAX_LOGIN_TRIES = 10
_MAX_OTP_TRIES = 5
_LOGIN_WINDOW_SECONDS = 900
_DUMMY_HASH = hash_password("no-such-platform-admin")

_ROLE_NAMES = {
    "TENANT_ADMIN": "Tenant admin",
    "SUPERVISOR": "Shift supervisor",
    "EMPLOYEE": "Employee",
}
_SUPERVISOR_PERMS = (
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
    "policy.override.read",
    "overtime_record:create",
    "overtime_record:read",
    "overtime_record:update",
    "overtime.record.create",
    "overtime.record.read",
    "overtime.record.update",
)
_EMPLOYEE_PERMS = (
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
)

_DB_ERRORS: dict[str, tuple[int, str, str]] = {
    "PLATFORM_SIGNED_OUT": (401, "Sign-in required", "Please sign in again."),
    "PLATFORM_NO_TENANT": (404, "Tenant not found", "This tenant was not found."),
    "PLATFORM_NO_BRANCH": (404, "Branch not found", "The selected branch was not found for this tenant."),
    "PLATFORM_NO_DEVICE": (404, "Device not found", "This device was not found for this tenant."),
    "PLATFORM_NO_CHANGE": (409, "No change", "Someone already changed this status. Refresh the page."),
}


def hash_token(token: str) -> str:
    return hashlib.sha256(token.encode("utf-8")).hexdigest()


def _encrypt_credentials(tenant_id: UUID, credentials: dict[str, str] | None) -> str | None:
    if not credentials:
        return None
    cleaned = {k.strip(): v for k, v in credentials.items() if k.strip() and v != ""}
    if not cleaned:
        return None
    payload = json.dumps(cleaned)
    return encrypt_pii(payload, context=f"tenant_device:{tenant_id}")


async def _take_attempt(redis: Redis, key: str, *, limit: int, window_seconds: int) -> bool:
    count = int(await redis.incr(key))
    if count == 1:
        await redis.expire(key, window_seconds)
    return count <= limit


@asynccontextmanager
async def _db_errors() -> AsyncIterator[None]:
    try:
        yield
    except DBAPIError as exc:
        msg = str(exc.orig) if exc.orig is not None else str(exc)
        for key, (status, title, detail) in _DB_ERRORS.items():
            if key in msg:
                raise ProblemError(status, title, detail) from exc
        if isinstance(exc, IntegrityError):
            raise ProblemError(409, "Duplicate entry", "A record with this identifier already exists.") from exc
        raise


def _redis_client() -> Redis:
    return Redis.from_url(settings.redis_url, decode_responses=True)


async def login(session: AsyncSession, email: str, password: str) -> PlatformLoginOut:
    clean_email = email.strip().lower()
    redis = _redis_client()
    try:
        tries_key = f"{_LOGIN_TRIES_PREFIX}{clean_email}"
        if not await _take_attempt(
            redis, tries_key, limit=_MAX_LOGIN_TRIES, window_seconds=_LOGIN_WINDOW_SECONDS
        ):
            raise ProblemError(429, "Too many attempts", "Too many sign-in tries. Wait 15 minutes.")

        admin = await repo.find_admin(session, clean_email)
        pw_hash = str(admin["password_hash"]) if admin is not None else _DUMMY_HASH
        if admin is None or not verify_password(password, pw_hash):
            logger.warning("platform_login_failed email=%s", clean_email)
            raise ProblemError(401, "Sign-in failed", "Invalid email or password.")

        show_code = settings.env == "development" and not settings.smtp_host
        code = f"{secrets.randbelow(1_000_000):06d}"
        ticket = secrets.token_urlsafe(32)
        await redis.set(
            f"{_TICKET_PREFIX}{hash_token(ticket)}",
            json.dumps({"admin_id": str(admin["id"]), "email": str(admin["email"]), "code": code}),
            ex=OTP_MINUTES * 60,
        )

        if not show_code:
            sent = await EmailService.send_platform_login_code(str(admin["email"]), code)
            if not sent:
                raise ProblemError(503, "Email unavailable", "Could not send sign-in code. Try again.")
        return PlatformLoginOut(ticket=ticket, dev_code=code if show_code else None)
    finally:
        await redis.aclose()


async def verify_login(session: AsyncSession, ticket: str, code: str) -> str:
    redis = _redis_client()
    try:
        ticket_hash = hash_token(ticket)
        ticket_key = f"{_TICKET_PREFIX}{ticket_hash}"
        tries_key = f"{_TICKET_TRIES_PREFIX}{ticket_hash}"

        raw = await redis.get(ticket_key)
        if not raw:
            raise ProblemError(401, "Code expired", "Your sign-in code expired. Start over.")

        if not await _take_attempt(redis, tries_key, limit=_MAX_OTP_TRIES, window_seconds=OTP_MINUTES * 60):
            await redis.delete(ticket_key)
            raise ProblemError(429, "Too many attempts", "Too many wrong codes. Start sign-in again.")

        data = json.loads(raw)
        if not hmac.compare_digest(str(data["code"]), code.strip()):
            raise ProblemError(401, "Wrong code", "The 6-digit code is incorrect.")

        await redis.delete(ticket_key, tries_key, f"{_LOGIN_TRIES_PREFIX}{data['email']}")
        token = secrets.token_urlsafe(32)
        expires = datetime.now(UTC) + timedelta(hours=SESSION_HOURS)
        await repo.create_session(session, UUID(str(data["admin_id"])), hash_token(token), expires)
        return token
    finally:
        await redis.aclose()


async def logout(session: AsyncSession, token_hash: str) -> None:
    await repo.delete_session(session, token_hash)


async def me(session: AsyncSession, token_hash: str) -> PlatformMeOut:
    async with _db_errors():
        row = await repo.me(session, token_hash)
    return PlatformMeOut.model_validate(dict(row))


async def list_tenants(
    session: AsyncSession,
    token_hash: str,
    *,
    search: str | None,
    status: str | None,
    limit: int,
    offset: int,
) -> PlatformTenantPageOut:
    async with _db_errors():
        rows = await repo.list_tenants(
            session, token_hash, search=search, status=status, limit=limit, offset=offset
        )
    total = int(rows[0]["total"]) if rows else 0
    return PlatformTenantPageOut(
        items=[PlatformTenantOut.model_validate(dict(r)) for r in rows],
        total=total,
    )


async def get_tenant_detail(
    session: AsyncSession, token_hash: str, tenant_id: UUID
) -> PlatformTenantDetailOut:
    async with _db_errors():
        rows = await repo.list_tenants(session, token_hash, tenant_id=tenant_id)
        if not rows:
            raise ProblemError(404, "Tenant not found", "This tenant was not found.")
        setup = await repo.tenant_setup(session, token_hash, tenant_id)
        branches = await repo.list_branches(session, token_hash, tenant_id)
        devices = await repo.list_devices(session, token_hash, tenant_id)
        history = await repo.history(session, token_hash, tenant_id=tenant_id, limit=25, offset=0)
    return PlatformTenantDetailOut(
        tenant=PlatformTenantOut.model_validate(dict(rows[0])),
        setup=TenantSetupOut.model_validate(dict(setup)),
        branches=[PlatformBranchOut.model_validate(dict(b)) for b in branches],
        devices=[PlatformDeviceOut.model_validate(dict(d)) for d in devices],
        history=[PlatformEventOut.model_validate(dict(e)) for e in history],
    )


async def create_tenant(
    session: AsyncSession,
    token_hash: str,
    payload: PlatformTenantCreateIn,
    *,
    web_url: str,
) -> PlatformTenantCreateOut:
    async with _db_errors():
        await repo.me(session, token_hash)

    clean_subdomain = payload.subdomain.strip().lower()
    clean_email = payload.owner_email.strip().lower()
    clean_display = (payload.display_name or payload.name).strip()
    now = datetime.now(UTC)
    tenant_id = uuid4()
    raw_setup_token = secrets.token_urlsafe(32)
    setup_token_hash = hash_token(raw_setup_token)

    try:
        async with MigrateSession() as msession:
            existing_sub = await msession.scalar(
                select(Tenant.id).where(Tenant.subdomain == clean_subdomain)
            )
            if existing_sub is not None:
                raise ProblemError(409, "Subdomain taken", f"Subdomain '{clean_subdomain}' is already in use.")

            existing_user = await msession.scalar(
                select(User.id).where(User.email == clean_email)
            )
            if existing_user is not None:
                raise ProblemError(409, "Email in use", f"Email '{clean_email}' is already registered.")

            tenant = Tenant(
                id=tenant_id,
                name=payload.name.strip(),
                subdomain=clean_subdomain,
                display_name=clean_display,
                logo_url=None,
                is_active=True,
                is_suspended=False,
                suspended_reason=None,
                suspended_at=None,
                android_face_terminal_enabled=payload.android_face_terminal_enabled,
                created_at=now,
            )
            msession.add(tenant)
            await msession.flush()

            catalog = list((await msession.scalars(select(Permission))).all())
            by_code = {p.code: p for p in catalog}
            bundles = {
                "TENANT_ADMIN": list(by_code.keys()),
                "SUPERVISOR": [c for c in _SUPERVISOR_PERMS if c in by_code],
                "EMPLOYEE": [c for c in _EMPLOYEE_PERMS if c in by_code],
            }

            admin_role_id: UUID | None = None
            for code, rname in _ROLE_NAMES.items():
                role = Role(
                    id=uuid4(),
                    tenant_id=tenant_id,
                    code=code,
                    name=rname,
                    is_system=True,
                    created_at=now,
                )
                msession.add(role)
                await msession.flush()
                if code == "TENANT_ADMIN":
                    admin_role_id = role.id
                for perm_code in bundles[code]:
                    msession.add(
                        RolePermission(
                            id=uuid4(),
                            tenant_id=tenant_id,
                            role_id=role.id,
                            permission_id=by_code[perm_code].id,
                        )
                    )

            owner = User(
                id=uuid4(),
                tenant_id=tenant_id,
                email=clean_email,
                full_name=payload.owner_name.strip(),
                hashed_password=hash_password(secrets.token_urlsafe(32)),
                is_active=True,
                must_change_password=True,
                token_version=0,
                created_at=now,
            )
            msession.add(owner)
            await msession.flush()

            assert admin_role_id is not None
            msession.add(
                UserRole(
                    id=uuid4(),
                    tenant_id=tenant_id,
                    user_id=owner.id,
                    role_id=admin_role_id,
                )
            )
            msession.add(
                Branch(
                    id=uuid4(),
                    tenant_id=tenant_id,
                    name=payload.branch_name.strip(),
                    code=payload.branch_code.strip().upper(),
                    is_active=True,
                    created_at=now,
                )
            )
            msession.add(
                PolicyMaster(
                    id=uuid4(),
                    tenant_id=tenant_id,
                    code="DEFAULT",
                    name="Default Attendance Policy",
                    description="Default policy for attendance calculations",
                    is_active=True,
                    created_at=now,
                    updated_at=now,
                )
            )
            msession.add(
                PasswordSetupToken(
                    id=uuid4(),
                    user_id=owner.id,
                    tenant_id=tenant_id,
                    token_hash=setup_token_hash,
                    expires_at=now + timedelta(hours=SETUP_TOKEN_HOURS),
                    used_at=None,
                    created_at=now,
                )
            )
            await msession.commit()
    except IntegrityError as exc:
        raise ProblemError(409, "Conflict", "Tenant subdomain or owner email already exists.") from exc

    async with _db_errors():
        await repo.record_added(session, token_hash, tenant_id)

    base = (web_url or settings.app_base_url).rstrip("/")
    setup_url = f"{base}/setup-password?token={quote(raw_setup_token)}"
    invite_sent = await EmailService.send_owner_invite(
        to_email=clean_email,
        owner_name=payload.owner_name.strip(),
        tenant_name=payload.name.strip(),
        setup_url=setup_url,
    )
    logger.info("platform_tenant_created tenant_id=%s invite_sent=%s", tenant_id, invite_sent)
    dev_setup_url = setup_url if (not invite_sent and settings.env == "development") else None
    return PlatformTenantCreateOut(
        id=tenant_id,
        subdomain=clean_subdomain,
        invite_sent=invite_sent,
        setup_url=dev_setup_url,
    )


async def resend_owner_invite(
    session: AsyncSession,
    token_hash: str,
    tenant_id: UUID,
    *,
    web_url: str,
) -> PlatformResendInviteOut:
    async with _db_errors():
        rows = await repo.list_tenants(session, token_hash, tenant_id=tenant_id)
    if not rows:
        raise ProblemError(404, "Tenant not found", "This tenant was not found.")
    tenant_row = rows[0]
    owner_email = tenant_row.get("owner_email")
    owner_name = tenant_row.get("owner_name") or "Owner"
    tenant_name = str(tenant_row["name"])
    if not owner_email:
        raise ProblemError(404, "Owner not found", "No tenant admin account found for this tenant.")

    now = datetime.now(UTC)
    raw_setup_token = secrets.token_urlsafe(32)
    setup_token_hash = hash_token(raw_setup_token)

    async with MigrateSession() as msession:
        owner = await msession.scalar(
            select(User).where(User.tenant_id == tenant_id, User.email == str(owner_email))
        )
        if owner is None:
            raise ProblemError(404, "Owner not found", "Owner user record was not found.")
        await msession.execute(
            update(PasswordSetupToken)
            .where(
                PasswordSetupToken.user_id == owner.id,
                PasswordSetupToken.used_at.is_(None),
            )
            .values(used_at=now)
        )
        msession.add(
            PasswordSetupToken(
                id=uuid4(),
                user_id=owner.id,
                tenant_id=tenant_id,
                token_hash=setup_token_hash,
                expires_at=now + timedelta(hours=SETUP_TOKEN_HOURS),
                used_at=None,
                created_at=now,
            )
        )
        await msession.commit()

    base = (web_url or settings.app_base_url).rstrip("/")
    setup_url = f"{base}/setup-password?token={quote(raw_setup_token)}"
    invite_sent = await EmailService.send_owner_invite(
        to_email=str(owner_email),
        owner_name=str(owner_name),
        tenant_name=tenant_name,
        setup_url=setup_url,
    )
    async with _db_errors():
        note = f"Emailed to {owner_email}" if invite_sent else f"Link generated for {owner_email}"
        await repo.record_invite_sent(session, token_hash, tenant_id, note)
    dev_setup_url = setup_url if (not invite_sent and settings.env == "development") else None
    return PlatformResendInviteOut(invite_sent=invite_sent, setup_url=dev_setup_url)


async def update_tenant(
    session: AsyncSession,
    token_hash: str,
    tenant_id: UUID,
    payload: PlatformTenantUpdateIn,
) -> None:
    async with _db_errors():
        await repo.update_tenant(
            session,
            token_hash,
            tenant_id,
            display_name=payload.display_name,
            logo_url=payload.logo_url,
            android_face_terminal_enabled=payload.android_face_terminal_enabled,
            note=payload.note,
        )


async def set_suspended(
    session: AsyncSession,
    token_hash: str,
    tenant_id: UUID,
    *,
    suspend: bool,
    reason: str | None,
) -> None:
    async with _db_errors():
        await repo.set_suspended(session, token_hash, tenant_id, suspend=suspend, reason=reason)


async def list_branches(
    session: AsyncSession, token_hash: str, tenant_id: UUID
) -> list[PlatformBranchOut]:
    async with _db_errors():
        rows = await repo.list_branches(session, token_hash, tenant_id)
    return [PlatformBranchOut.model_validate(dict(r)) for r in rows]


async def list_devices(
    session: AsyncSession, token_hash: str, tenant_id: UUID
) -> list[PlatformDeviceOut]:
    async with _db_errors():
        rows = await repo.list_devices(session, token_hash, tenant_id)
    return [PlatformDeviceOut.model_validate(dict(r)) for r in rows]


async def create_device(
    session: AsyncSession,
    token_hash: str,
    tenant_id: UUID,
    payload: PlatformDeviceCreateIn,
) -> PlatformDeviceOut:
    encrypted = _encrypt_credentials(tenant_id, payload.credentials)
    async with _db_errors():
        device_id = await repo.create_device(
            session,
            token_hash,
            tenant_id,
            branch_id=payload.branch_id,
            device_identifier=payload.device_identifier,
            display_name=payload.display_name,
            provider=payload.provider,
            config_json=dict(payload.config_json),
            credentials_encrypted=encrypted,
        )
        rows = await repo.list_devices(session, token_hash, tenant_id)
    for row in rows:
        if UUID(str(row["id"])) == device_id:
            return PlatformDeviceOut.model_validate(dict(row))
    raise ProblemError(500, "Device error", "Created device could not be reloaded.")


async def update_device(
    session: AsyncSession,
    token_hash: str,
    tenant_id: UUID,
    device_id: UUID,
    payload: PlatformDeviceUpdateIn,
) -> PlatformDeviceOut:
    replace_credentials = payload.clear_credentials or payload.credentials is not None
    encrypted = None if payload.clear_credentials else _encrypt_credentials(tenant_id, payload.credentials)
    async with _db_errors():
        await repo.update_device(
            session,
            token_hash,
            tenant_id,
            device_id,
            branch_id=payload.branch_id,
            display_name=payload.display_name,
            config_json=dict(payload.config_json) if payload.config_json is not None else None,
            credentials_encrypted=encrypted,
            replace_credentials=replace_credentials,
            is_active=payload.is_active,
        )
        rows = await repo.list_devices(session, token_hash, tenant_id)
    for row in rows:
        if UUID(str(row["id"])) == device_id:
            return PlatformDeviceOut.model_validate(dict(row))
    raise ProblemError(404, "Device not found", "This device was not found.")


async def delete_device(
    session: AsyncSession, token_hash: str, tenant_id: UUID, device_id: UUID
) -> None:
    async with _db_errors():
        await repo.delete_device(session, token_hash, tenant_id, device_id)


async def get_history(
    session: AsyncSession, token_hash: str, *, limit: int, offset: int
) -> PlatformEventPageOut:
    async with _db_errors():
        rows = await repo.history(session, token_hash, limit=limit, offset=offset)
    total = int(rows[0]["total"]) if rows else 0
    return PlatformEventPageOut(
        items=[PlatformEventOut.model_validate(dict(r)) for r in rows],
        total=total,
    )
