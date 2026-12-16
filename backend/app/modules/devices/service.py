"""Terminal presence. A heartbeat or an accepted punch both count as seen."""

from datetime import UTC, datetime, timedelta
from uuid import UUID, uuid4

from sqlalchemy import select
from sqlalchemy.dialects.postgresql import insert
from sqlalchemy.ext.asyncio import AsyncSession

from app.models.device import DeviceHeartbeat

ONLINE_FOR = timedelta(minutes=15)
DRIFT_LIMIT_SECONDS = 300


def fleet_status(last_seen_at: datetime, now: datetime) -> str:
    seen = last_seen_at if last_seen_at.tzinfo is not None else last_seen_at.replace(tzinfo=UTC)
    moment = now if now.tzinfo is not None else now.replace(tzinfo=UTC)
    return "ONLINE" if moment - seen <= ONLINE_FOR else "OFFLINE"


def drift_seconds_between(device_time: datetime | None, server_time: datetime) -> int | None:
    if device_time is None:
        return None
    left = device_time if device_time.tzinfo is not None else device_time.replace(tzinfo=UTC)
    right = server_time if server_time.tzinfo is not None else server_time.replace(tzinfo=UTC)
    return int(abs((left - right).total_seconds()))


async def note_device(
    session: AsyncSession,
    tenant_id: UUID,
    device_identifier: str | None,
    source: str,
    seen_at: datetime,
    *,
    punch_at: datetime | None = None,
    drift_seconds: int | None = None,
) -> None:
    identity = (device_identifier or "").strip()
    if not identity:
        return
    drifting = drift_seconds is not None and drift_seconds > DRIFT_LIMIT_SECONDS
    values = {
        "id": uuid4(),
        "tenant_id": tenant_id,
        "device_identifier": identity[:100],
        "source": (source or "UNKNOWN")[:50],
        "last_seen_at": seen_at,
        "last_punch_at": punch_at,
        "clock_drift": drifting,
        "drift_seconds": drift_seconds if drifting else None,
        "updated_at": seen_at,
    }
    update = {
        "source": values["source"],
        "last_seen_at": seen_at,
        "clock_drift": drifting,
        "drift_seconds": values["drift_seconds"],
        "updated_at": seen_at,
    }
    if punch_at is not None:
        update["last_punch_at"] = punch_at
    statement = insert(DeviceHeartbeat).values(**values)
    await session.execute(
        statement.on_conflict_do_update(
            constraint="uq_device_heartbeat_identity",
            set_=update,
        )
    )


async def list_fleet(session: AsyncSession, tenant_id: UUID, now: datetime | None = None) -> list[dict[str, object]]:
    moment = now or datetime.now(UTC)
    rows = list(
        await session.scalars(
            select(DeviceHeartbeat)
            .where(DeviceHeartbeat.tenant_id == tenant_id)
            .order_by(DeviceHeartbeat.device_identifier)
        )
    )
    return [
        {
            "device_identifier": row.device_identifier,
            "source": row.source,
            "last_seen_at": row.last_seen_at,
            "last_punch_at": row.last_punch_at,
            "clock_drift": row.clock_drift,
            "drift_seconds": row.drift_seconds,
            "status": fleet_status(row.last_seen_at, moment),
        }
        for row in rows
    ]
