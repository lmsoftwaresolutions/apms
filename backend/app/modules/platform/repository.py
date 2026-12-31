"""Database wrapper calling SECURITY DEFINER platform_* PostgreSQL functions."""

from __future__ import annotations

import json
from datetime import datetime
from typing import Any
from uuid import UUID

from sqlalchemy import text
from sqlalchemy.engine import RowMapping
from sqlalchemy.ext.asyncio import AsyncSession


async def find_admin(session: AsyncSession, email: str) -> RowMapping | None:
    result = await session.execute(
        text("SELECT id, email, full_name, password_hash, is_active FROM platform_find_admin(:email)"),
        {"email": email},
    )
    return result.mappings().first()


async def create_session(
    session: AsyncSession, admin_id: UUID, token_hash: str, expires_at: datetime
) -> None:
    await session.execute(
        text("SELECT platform_create_session(:admin_id, :token_hash, :expires_at)"),
        {"admin_id": admin_id, "token_hash": token_hash, "expires_at": expires_at},
    )


async def delete_session(session: AsyncSession, token_hash: str) -> None:
    await session.execute(
        text("SELECT platform_delete_session(:token_hash)"),
        {"token_hash": token_hash},
    )


async def me(session: AsyncSession, token_hash: str) -> RowMapping:
    result = await session.execute(
        text("SELECT id, email, full_name FROM platform_me(:token_hash)"),
        {"token_hash": token_hash},
    )
    return result.mappings().one()


async def list_tenants(
    session: AsyncSession,
    token_hash: str,
    *,
    search: str | None = None,
    status: str | None = None,
    tenant_id: UUID | None = None,
    limit: int = 50,
    offset: int = 0,
) -> list[RowMapping]:
    result = await session.execute(
        text(
            "SELECT * FROM platform_list_tenants("
            ":token_hash, :search, :status, :tenant_id, :limit, :offset)"
        ),
        {
            "token_hash": token_hash,
            "search": search,
            "status": status,
            "tenant_id": tenant_id,
            "limit": limit,
            "offset": offset,
        },
    )
    return list(result.mappings().all())


async def tenant_setup(session: AsyncSession, token_hash: str, tenant_id: UUID) -> RowMapping:
    result = await session.execute(
        text("SELECT * FROM platform_tenant_setup(:token_hash, :tenant_id)"),
        {"token_hash": token_hash, "tenant_id": tenant_id},
    )
    return result.mappings().one()


async def update_tenant(
    session: AsyncSession,
    token_hash: str,
    tenant_id: UUID,
    *,
    display_name: str | None,
    logo_url: str | None,
    android_face_terminal_enabled: bool | None,
    note: str | None,
) -> None:
    await session.execute(
        text(
            "SELECT platform_update_tenant("
            ":token_hash, :tenant_id, :display_name, :logo_url, "
            ":android_face_terminal_enabled, :note)"
        ),
        {
            "token_hash": token_hash,
            "tenant_id": tenant_id,
            "display_name": display_name,
            "logo_url": logo_url,
            "android_face_terminal_enabled": android_face_terminal_enabled,
            "note": note,
        },
    )


async def set_suspended(
    session: AsyncSession,
    token_hash: str,
    tenant_id: UUID,
    *,
    suspend: bool,
    reason: str | None,
) -> list[UUID]:
    result = await session.execute(
        text("SELECT user_id FROM platform_set_suspended(:token_hash, :tenant_id, :suspend, :reason)"),
        {
            "token_hash": token_hash,
            "tenant_id": tenant_id,
            "suspend": suspend,
            "reason": reason,
        },
    )
    return [row[0] for row in result.all()]


async def record_added(session: AsyncSession, token_hash: str, tenant_id: UUID) -> None:
    await session.execute(
        text("SELECT platform_record_added(:token_hash, :tenant_id)"),
        {"token_hash": token_hash, "tenant_id": tenant_id},
    )


async def record_invite_sent(
    session: AsyncSession, token_hash: str, tenant_id: UUID, note: str | None = None
) -> None:
    await session.execute(
        text("SELECT platform_record_invite_sent(:token_hash, :tenant_id, :note)"),
        {"token_hash": token_hash, "tenant_id": tenant_id, "note": note},
    )


async def list_branches(
    session: AsyncSession, token_hash: str, tenant_id: UUID
) -> list[RowMapping]:
    result = await session.execute(
        text("SELECT id, name, code FROM platform_list_branches(:token_hash, :tenant_id)"),
        {"token_hash": token_hash, "tenant_id": tenant_id},
    )
    return list(result.mappings().all())


async def list_devices(
    session: AsyncSession, token_hash: str, tenant_id: UUID
) -> list[RowMapping]:
    result = await session.execute(
        text("SELECT * FROM platform_list_devices(:token_hash, :tenant_id)"),
        {"token_hash": token_hash, "tenant_id": tenant_id},
    )
    return list(result.mappings().all())


async def create_device(
    session: AsyncSession,
    token_hash: str,
    tenant_id: UUID,
    *,
    branch_id: UUID | None,
    device_identifier: str,
    display_name: str,
    provider: str,
    config_json: dict[str, Any],
    credentials_encrypted: str | None,
) -> UUID:
    result = await session.execute(
        text(
            "SELECT platform_create_device("
            ":token_hash, :tenant_id, :branch_id, :device_identifier, :display_name, "
            ":provider, CAST(:config_json AS jsonb), :credentials_encrypted)"
        ),
        {
            "token_hash": token_hash,
            "tenant_id": tenant_id,
            "branch_id": branch_id,
            "device_identifier": device_identifier,
            "display_name": display_name,
            "provider": provider,
            "config_json": json.dumps(config_json),
            "credentials_encrypted": credentials_encrypted,
        },
    )
    return UUID(str(result.scalar_one()))


async def update_device(
    session: AsyncSession,
    token_hash: str,
    tenant_id: UUID,
    device_id: UUID,
    *,
    branch_id: UUID | None,
    display_name: str | None,
    config_json: dict[str, Any] | None,
    credentials_encrypted: str | None,
    replace_credentials: bool,
    is_active: bool | None,
) -> None:
    await session.execute(
        text(
            "SELECT platform_update_device("
            ":token_hash, :tenant_id, :device_id, :branch_id, :display_name, "
            "CAST(:config_json AS jsonb), :credentials_encrypted, "
            ":replace_credentials, :is_active)"
        ),
        {
            "token_hash": token_hash,
            "tenant_id": tenant_id,
            "device_id": device_id,
            "branch_id": branch_id,
            "display_name": display_name,
            "config_json": json.dumps(config_json) if config_json is not None else None,
            "credentials_encrypted": credentials_encrypted,
            "replace_credentials": replace_credentials,
            "is_active": is_active,
        },
    )


async def delete_device(
    session: AsyncSession, token_hash: str, tenant_id: UUID, device_id: UUID
) -> None:
    await session.execute(
        text("SELECT platform_delete_device(:token_hash, :tenant_id, :device_id)"),
        {"token_hash": token_hash, "tenant_id": tenant_id, "device_id": device_id},
    )


async def history(
    session: AsyncSession,
    token_hash: str,
    *,
    tenant_id: UUID | None = None,
    limit: int = 50,
    offset: int = 0,
) -> list[RowMapping]:
    result = await session.execute(
        text("SELECT * FROM platform_history(:token_hash, :tenant_id, :limit, :offset)"),
        {
            "token_hash": token_hash,
            "tenant_id": tenant_id,
            "limit": limit,
            "offset": offset,
        },
    )
    return list(result.mappings().all())

