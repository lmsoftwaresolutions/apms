from datetime import datetime
from typing import Annotated, Any
from uuid import UUID

from fastapi import APIRouter, Depends, Query, Request, Response, status

from app.api.deps import CurrentUser, SessionDep, require_permission
from app.models.punch import DeviceUserMap
from app.core.errors import ProblemError
from app.modules.punches.repository import list_punch_events
from app.modules.punches.schemas import (
    DeviceUserMapCreate,
    DeviceUserMapRead,
    PunchEventRead,
    PunchIngestRequest,
    PunchIngestResult,
)
from app.modules.punches.service import (
    create_device_user,
    delete_device_user,
    list_device_users,
    process_and_ingest_punches,
)

router = APIRouter(prefix="/punches", tags=["punches"])


@router.post(
    "/ingest",
    response_model=PunchIngestResult,
    status_code=status.HTTP_201_CREATED,
    summary="Ingest raw punch payload from device or import",
)
async def ingest_punches_endpoint(
    body: PunchIngestRequest,
    session: SessionDep,
    response: Response,
    current: Annotated[CurrentUser, Depends(require_permission("capture.punch.ingest"))],
) -> PunchIngestResult:
    if body.source.strip().upper() in {"MOBILE_GEO", "ESS_MOBILE"}:
        raise ProblemError(
            422,
            "Use the mobile punch endpoint",
            "Mobile geofence punches must be submitted through the employee punch endpoint.",
        )
    if body.source.strip().upper() == "ANDROID_FACE_GEO":
        raise ProblemError(
            422,
            "Use the face punch endpoint",
            "Face punches must be submitted through the employee face punch endpoint.",
        )
    result = await process_and_ingest_punches(
        session=session,
        tenant_id=current.tenant_id,
        source=body.source,
        raw_payload=body.raw_payload,
        device_identifier=body.device_identifier,
    )
    if result.is_duplicate:
        response.status_code = status.HTTP_200_OK
    return result


@router.post(
    "/etime",
    response_model=PunchIngestResult,
    status_code=status.HTTP_201_CREATED,
    summary="Convenience endpoint for eTime / eSSL JSON push",
)
async def ingest_etime_endpoint(
    body: dict[str, Any],
    session: SessionDep,
    response: Response,
    current: Annotated[CurrentUser, Depends(require_permission("capture.punch.ingest"))],
) -> PunchIngestResult:
    result = await process_and_ingest_punches(
        session=session,
        tenant_id=current.tenant_id,
        source="ETIMEOFFICE",
        raw_payload=body,
        device_identifier="etime_web_api",
    )
    if result.is_duplicate:
        response.status_code = status.HTTP_200_OK
    return result


@router.post("/iclock/cdata", summary="ZKTeco ADMS attendance push (CAP-01)")
@router.get("/iclock/cdata", summary="ZKTeco ADMS handshake")
async def iclock_cdata(
    request: Request,
    session: SessionDep,
    _: Annotated[CurrentUser, Depends(require_permission("capture.punch.ingest"))],
    sn: Annotated[str, Query(alias="SN", max_length=100)] = "",
    table: Annotated[str, Query(max_length=40)] = "",
) -> Response:
    """Accept the terminal's ATTLOG body and answer OK so the device advances its stamp."""
    if request.method == "GET" or table.strip().upper() not in {"", "ATTLOG"}:
        return Response(content="OK", media_type="text/plain")
    if table.strip().upper() != "ATTLOG":
        return Response(content="OK", media_type="text/plain")
    raw = (await request.body()).decode("utf-8", errors="replace")
    if raw.strip():
        await process_and_ingest_punches(
            session=session,
            tenant_id=_.tenant_id,
            source="ZKTECO",
            raw_payload=raw,
            device_identifier=sn.strip() or None,
        )
    return Response(content="OK", media_type="text/plain")


def _map_out(row: DeviceUserMap) -> DeviceUserMapRead:
    device = row.device_identifier.strip()
    return DeviceUserMapRead(
        id=row.id,
        employee_id=row.employee_id,
        vendor_user_id=row.vendor_user_id,
        device_identifier=device or None,
    )


@router.get(
    "/device-users",
    response_model=list[DeviceUserMapRead],
    summary="List device PIN to employee maps",
)
async def list_device_users_endpoint(
    session: SessionDep,
    current: Annotated[CurrentUser, Depends(require_permission("capture.punch.read"))],
) -> list[DeviceUserMapRead]:
    rows = await list_device_users(session, current.tenant_id)
    return [_map_out(row) for row in rows]


@router.post(
    "/device-users",
    response_model=DeviceUserMapRead,
    status_code=status.HTTP_201_CREATED,
    summary="Map a terminal user id to an employee",
)
async def create_device_user_endpoint(
    body: DeviceUserMapCreate,
    session: SessionDep,
    current: Annotated[CurrentUser, Depends(require_permission("capture.punch.ingest"))],
) -> DeviceUserMapRead:
    row = await create_device_user(
        session,
        current.tenant_id,
        body.employee_id,
        body.vendor_user_id,
        body.device_identifier,
    )
    return _map_out(row)


@router.delete(
    "/device-users/{map_id}",
    status_code=status.HTTP_204_NO_CONTENT,
    summary="Remove a device PIN map",
)
async def delete_device_user_endpoint(
    map_id: UUID,
    session: SessionDep,
    current: Annotated[CurrentUser, Depends(require_permission("capture.punch.ingest"))],
) -> Response:
    await delete_device_user(session, current.tenant_id, map_id)
    return Response(status_code=status.HTTP_204_NO_CONTENT)


@router.get(
    "",
    response_model=list[PunchEventRead],
    summary="List punch events for tenant (ENH-01)",
)
async def list_punches_endpoint(
    session: SessionDep,
    current: Annotated[CurrentUser, Depends(require_permission("capture.punch.read"))],
    employee_id: Annotated[UUID | None, Query()] = None,
    start_time: Annotated[datetime | None, Query()] = None,
    end_time: Annotated[datetime | None, Query()] = None,
    status_filter: Annotated[str | None, Query(alias="status")] = None,
    limit: Annotated[int, Query(ge=1, le=500)] = 100,
    offset: Annotated[int, Query(ge=0)] = 0,
) -> list[PunchEventRead]:
    events = await list_punch_events(
        session=session,
        tenant_id=current.tenant_id,
        employee_id=employee_id,
        start_time=start_time,
        end_time=end_time,
        status=status_filter,
        limit=limit,
        offset=offset,
    )
    return [
        PunchEventRead(
            id=e.id,
            tenant_id=e.tenant_id,
            raw_envelope_id=e.raw_envelope_id,
            employee_id=e.employee_id,
            punch_time=e.punch_time,
            punch_direction=e.punch_direction,
            source=e.source,
            status=e.status,
            location_meta=e.location_meta,
            created_at=e.created_at,
        )
        for e in events
    ]
