"""Pull punches from eTimeOffice DownloadPunchData API using Basic Auth."""

from __future__ import annotations

import asyncio
import base64
import json
import logging
from datetime import UTC, datetime, timedelta
from typing import Any
from urllib.error import HTTPError, URLError
from urllib.parse import urlencode
from urllib.request import Request, urlopen
from uuid import UUID
from zoneinfo import ZoneInfo

from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.crypto import decrypt_pii
from app.core.database import MigrateSession, set_tenant
from app.core.errors import ProblemError
from app.models.device import TenantDevice
from app.modules.devices.schemas import DeviceSyncOut
from app.modules.devices.service import note_device
from app.modules.punches.service import process_and_ingest_punches

logger = logging.getLogger(__name__)

DEFAULT_ETIME_ENDPOINT = "https://api.etimeoffice.com/api/DownloadPunchData"
IST = ZoneInfo("Asia/Kolkata")
OVERLAP_WINDOW = timedelta(minutes=10)
DEFAULT_LOOKBACK = timedelta(hours=24)


def _decode_credentials(device: TenantDevice) -> dict[str, str]:
    if not device.credentials_encrypted:
        return {}
    raw = decrypt_pii(device.credentials_encrypted, context=f"tenant_device:{device.tenant_id}")
    if not raw:
        return {}
    try:
        parsed = json.loads(raw)
        if isinstance(parsed, dict):
            return {str(k): str(v) for k, v in parsed.items()}
    except ValueError:
        return {}
    return {}


def build_etime_auth_header(config: dict[str, object], credentials: dict[str, str]) -> str:
    """Build HTTP Basic Auth header for eTimeOffice DownloadPunchData.

    Supports either:
    - `api_key` containing `corporate_id:username:password:true` (encoded as Basic)
    - `corporate_id` + `username` in config and `password` (or `api_key`) in credentials
    - raw pre-encoded base64 `api_key` when neither `:` nor corp/username is provided
    """
    api_key = (credentials.get("api_key") or "").strip()
    password = (credentials.get("password") or "").strip()
    corporate_id = str(config.get("corporate_id") or "").strip()
    username = str(config.get("username") or "").strip()

    if api_key:
        if ":" in api_key:
            token = base64.b64encode(api_key.encode("utf-8")).decode("ascii")
            return f"Basic {token}"
        if corporate_id and username:
            raw = f"{corporate_id}:{username}:{api_key}:true"
            token = base64.b64encode(raw.encode("utf-8")).decode("ascii")
            return f"Basic {token}"
        # Assume caller already supplied the base64 Basic token
        return api_key if api_key.lower().startswith("basic ") else f"Basic {api_key}"

    if corporate_id and username and password:
        raw = f"{corporate_id}:{username}:{password}:true"
        token = base64.b64encode(raw.encode("utf-8")).decode("ascii")
        return f"Basic {token}"

    raise ValueError("Missing eTimeOffice credentials (set API key, or corporate ID + username + password).")


def _format_etime_date(dt: datetime) -> str:
    ist = dt.astimezone(IST)
    return ist.strftime("%d/%m/%Y_%H:%M")


def _fetch_sync(url: str, auth_header: str) -> dict[str, Any]:
    req = Request(
        url,
        headers={
            "Authorization": auth_header,
            "Accept": "application/json",
            "User-Agent": "APMS/1.0",
        },
        method="GET",
    )
    with urlopen(req, timeout=30) as resp:
        raw = resp.read().decode("utf-8", errors="replace")
    parsed = json.loads(raw)
    if not isinstance(parsed, dict):
        raise ValueError("Unexpected response format from eTimeOffice API.")
    return parsed


async def fetch_etime_punches(
    endpoint_url: str,
    auth_header: str,
    from_dt: datetime,
    to_dt: datetime,
) -> dict[str, Any]:
    params = urlencode(
        {
            "Empcode": "ALL",
            "FromDate": _format_etime_date(from_dt),
            "ToDate": _format_etime_date(to_dt),
        }
    )
    sep = "&" if "?" in endpoint_url else "?"
    full_url = f"{endpoint_url}{sep}{params}"
    return await asyncio.to_thread(_fetch_sync, full_url, auth_header)


async def sync_etime_device(session: AsyncSession, device: TenantDevice) -> DeviceSyncOut:
    now = datetime.now(UTC)
    if device.provider.upper() != "ETIME_OFFICE":
        raise ProblemError(400, "Unsupported device", "Only eTimeOffice devices support API pull sync.")

    config = dict(device.config_json or {})
    credentials = _decode_credentials(device)
    endpoint_url = str(config.get("endpoint_url") or "").strip() or DEFAULT_ETIME_ENDPOINT
    from_dt = (device.last_sync_at - OVERLAP_WINDOW) if device.last_sync_at else (now - DEFAULT_LOOKBACK)

    try:
        auth_header = build_etime_auth_header(config, credentials)
        payload = await fetch_etime_punches(endpoint_url, auth_header, from_dt, now)
        if payload.get("Error") is True:
            msg = str(payload.get("Msg") or "eTimeOffice returned an error.")
            raise ValueError(msg)
    except (HTTPError, URLError, TimeoutError, ValueError, json.JSONDecodeError) as exc:
        err_msg = f"ERROR: {exc}"[:300]
        device.last_sync_at = now
        device.last_sync_status = err_msg
        device.updated_at = now
        await session.flush()
        logger.warning("etime_sync_failed tenant=%s device=%s err=%s", device.tenant_id, device.device_identifier, exc)
        return DeviceSyncOut(device_identifier=device.device_identifier, status=err_msg)

    result = await process_and_ingest_punches(
        session,
        device.tenant_id,
        "ETIMEOFFICE",
        payload,
        device_identifier=device.device_identifier,
    )
    await note_device(session, device.tenant_id, device.device_identifier, "ETIME_OFFICE", now)

    accepted = int(result.active_punches)
    duplicates = int(result.duplicates_ignored)
    unmapped = len(result.unmatched_employees)
    status_text = f"OK: {accepted} new, {duplicates} dup, {unmapped} unmapped"
    device.last_sync_at = now
    device.last_sync_status = status_text
    device.updated_at = now
    await session.flush()
    return DeviceSyncOut(
        device_identifier=device.device_identifier,
        status=status_text,
        accepted=accepted,
        duplicates=duplicates,
        unmapped=unmapped,
    )


async def sync_tenant_device_by_identifier(
    session: AsyncSession, tenant_id: UUID, device_identifier: str
) -> DeviceSyncOut:
    device = await session.scalar(
        select(TenantDevice).where(
            TenantDevice.tenant_id == tenant_id,
            TenantDevice.device_identifier == device_identifier,
            TenantDevice.is_active.is_(True),
        )
    )
    if device is None:
        raise ProblemError(404, "Device not found", f"No active device '{device_identifier}' found.")
    return await sync_etime_device(session, device)


async def sync_all_etime_devices() -> dict[str, int]:
    summary = {"devices": 0, "ok": 0, "errors": 0}
    async with MigrateSession() as session:
        devices = list(
            await session.scalars(
                select(TenantDevice).where(
                    TenantDevice.provider == "ETIME_OFFICE",
                    TenantDevice.is_active.is_(True),
                )
            )
        )
        for device in devices:
            summary["devices"] += 1
            try:
                await set_tenant(session, device.tenant_id)
                out = await sync_etime_device(session, device)
                await session.commit()
                if out.status.startswith("OK:"):
                    summary["ok"] += 1
                else:
                    summary["errors"] += 1
            except Exception:
                await session.rollback()
                summary["errors"] += 1
                logger.exception(
                    "etime_sync_unhandled tenant=%s device=%s",
                    device.tenant_id,
                    device.device_identifier,
                )
    return summary
