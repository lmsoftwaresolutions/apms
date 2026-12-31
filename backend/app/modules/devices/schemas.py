from datetime import datetime

from pydantic import BaseModel, Field


class DeviceHeartbeatIn(BaseModel):
    device_identifier: str = Field(min_length=1, max_length=100)
    source: str = Field(default="EDGE", min_length=1, max_length=50)
    device_time: datetime | None = None


class DeviceFleetRow(BaseModel):
    device_identifier: str
    display_name: str | None = None
    source: str
    last_seen_at: datetime | None = None
    last_punch_at: datetime | None = None
    clock_drift: bool = False
    drift_seconds: int | None = None
    status: str
    last_sync_at: datetime | None = None
    last_sync_status: str | None = None
    can_sync: bool = False


class DeviceSyncOut(BaseModel):
    device_identifier: str
    status: str
    accepted: int = 0
    duplicates: int = 0
    unmapped: int = 0
