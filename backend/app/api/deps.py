from collections.abc import AsyncIterator
from collections.abc import Awaitable, Callable
from typing import Annotated
from uuid import UUID

from fastapi import Depends, Header
from fastapi.security import HTTPAuthorizationCredentials, HTTPBearer
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.database import SessionLocal, set_tenant
from app.core.errors import ProblemError
from app.core.security import decode_access_token_with_version
from app.models.iam import User
from app.modules.iam import repository as iam_repo

bearer = HTTPBearer(auto_error=False)


class CurrentUser:
    def __init__(self, user: User, permissions: set[str]) -> None:
        self.user = user
        self.permissions = permissions
        self.tenant_id = user.tenant_id


async def get_session() -> AsyncIterator[AsyncSession]:
    async with SessionLocal() as session:
        try:
            yield session
            await session.commit()
        except Exception:
            await session.rollback()
            raise
        else:
            from app.modules.attendance.recalc_queue import take_pending_recalc

            pending = take_pending_recalc(session)
            if pending:
                from app.workers.attendance_jobs import enqueue_recalc_days

                enqueue_recalc_days(pending)
            from app.modules.muster.export.queue import take_muster_export

            export_job_id = take_muster_export(session)
            if export_job_id is not None:
                from app.workers.muster_export_jobs import dispatch_muster_export

                await dispatch_muster_export(export_job_id)


async def get_current_user(
    credentials: Annotated[HTTPAuthorizationCredentials | None, Depends(bearer)],
    session: Annotated[AsyncSession, Depends(get_session)],
) -> CurrentUser:
    if credentials is None:
        raise ProblemError(401, "Sign-in required", "Send a bearer token.")
    try:
        user_id, tenant_id, token_version = decode_access_token_with_version(credentials.credentials)
    except ValueError as exc:
        raise ProblemError(401, "Sign-in required", "The bearer token is invalid or expired.") from exc
    await set_tenant(session, tenant_id)
    user = await iam_repo.get_user_by_id(session, user_id)
    if user is None or not user.is_active or user.tenant_id != tenant_id:
        raise ProblemError(401, "Sign-in required", "The account is inactive or no longer exists.")
    if int(user.token_version) != token_version:
        raise ProblemError(401, "Sign-in required", "Your session has ended. Please sign in again.")
    tenant = await iam_repo.get_tenant(session, tenant_id)
    if tenant is None or not tenant.is_active or tenant.is_suspended:
        raise ProblemError(
            403,
            "Account suspended",
            "This account is suspended. Please contact support.",
        )
    permissions = set(await iam_repo.get_user_permissions(session, tenant_id, user_id))
    return CurrentUser(user, permissions)


def require_permission(*codes: str) -> Callable[[CurrentUser], Awaitable[CurrentUser]]:
    async def checker(current: Annotated[CurrentUser, Depends(get_current_user)]) -> CurrentUser:
        if not any(code in current.permissions for code in codes):
            missing = codes[0] if len(codes) == 1 else " / ".join(codes)
            raise ProblemError(403, "Forbidden", f"Missing permission {missing}.")
        return current

    return checker


SessionDep = Annotated[AsyncSession, Depends(get_session)]
CurrentDep = Annotated[CurrentUser, Depends(get_current_user)]


def tenant_of(current: CurrentUser) -> UUID:
    return current.tenant_id


def idempotency_header(idempotency_key: Annotated[str | None, Header(alias="Idempotency-Key")] = None) -> str | None:
    return idempotency_key


IdempotencyDep = Annotated[str | None, Depends(idempotency_header)]

