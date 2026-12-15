from datetime import datetime
from uuid import UUID

from sqlalchemy import ForeignKey, UniqueConstraint
from sqlalchemy.orm import Mapped, mapped_column

from app.models.base import Base


class DeviceHeartbeat(Base):
    """Last time a terminal was seen, and whether its clock was more than five minutes off."""

    __tablename__ = "device_heartbeats"
    __table_args__ = (
        UniqueConstraint("tenant_id", "device_identifier", name="uq_device_heartbeat_identity"),
    )

    id: Mapped[UUID] = mapped_column(primary_key=True)
    tenant_id: Mapped[UUID] = mapped_column(ForeignKey("tenants.id"))
    device_identifier: Mapped[str]
    source: Mapped[str] = mapped_column(default="UNKNOWN")
    last_seen_at: Mapped[datetime]
    last_punch_at: Mapped[datetime | None] = mapped_column(default=None)
    clock_drift: Mapped[bool] = mapped_column(default=False)
    drift_seconds: Mapped[int | None] = mapped_column(default=None)
    updated_at: Mapped[datetime]
