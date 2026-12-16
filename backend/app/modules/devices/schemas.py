from datetime import datetime

from pydantic import BaseModel, Field


class DeviceHeartbeatIn(BaseModel):
    device_identifier: str = Field(min_length=1, max_length=100)
    source: str = Field(default="EDGE", min_length=1, max_length=50)
    device_time: datetime | None = None


class DeviceFleetRow(BaseModel):
    device_identifier: str
    source: str
    last_seen_at: datetime
    last_punch_at: datetime | None = None
    clock_drift: bool
    drift_seconds: int | None = None
    status: str
