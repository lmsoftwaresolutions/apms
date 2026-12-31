from datetime import UTC, datetime
from typing import Annotated

from fastapi import APIRouter, Depends

from app.api.deps import CurrentUser, SessionDep, require_permission
from app.modules.devices.etime_sync import sync_tenant_device_by_identifier
from app.modules.devices.schemas import DeviceFleetRow, DeviceHeartbeatIn, DeviceSyncOut
from app.modules.devices.service import drift_seconds_between, list_fleet, note_device

router = APIRouter(prefix="/devices", tags=["devices"])


@router.get("/fleet", response_model=list[DeviceFleetRow], summary="Terminals last seen by this tenant")
async def fleet(
    session: SessionDep,
    current: Annotated[CurrentUser, Depends(require_permission("capture.punch.read"))],
) -> list[DeviceFleetRow]:
    rows = await list_fleet(session, current.tenant_id)
    return [DeviceFleetRow.model_validate(row) for row in rows]


@router.post(
    "/{device_identifier}/sync",
    response_model=DeviceSyncOut,
    summary="Pull punches from eTimeOffice immediately",
)
async def sync_device(
    device_identifier: str,
    session: SessionDep,
    current: Annotated[CurrentUser, Depends(require_permission("capture.punch.read"))],
) -> DeviceSyncOut:
    return await sync_tenant_device_by_identifier(session, current.tenant_id, device_identifier)


@router.post("/heartbeat", status_code=204, summary="Record that a terminal is reachable")
async def heartbeat(
    payload: DeviceHeartbeatIn,
    session: SessionDep,
    current: Annotated[CurrentUser, Depends(require_permission("capture.punch.ingest"))],
) -> None:
    seen_at = datetime.now(UTC)
    await note_device(
        session,
        current.tenant_id,
        payload.device_identifier,
        payload.source,
        seen_at,
        drift_seconds=drift_seconds_between(payload.device_time, seen_at),
    )
