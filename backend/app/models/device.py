from datetime import datetime
from uuid import UUID

from sqlalchemy import ForeignKey, Text, UniqueConstraint
from sqlalchemy.dialects.postgresql import JSONB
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


class TenantDevice(Base):
    """Registered device or cloud integration (e.g. eTimeOffice) provisioned for a tenant."""

    __tablename__ = "tenant_devices"
    __table_args__ = (
        UniqueConstraint("tenant_id", "device_identifier", name="uq_tenant_device_identifier"),
    )

    id: Mapped[UUID] = mapped_column(primary_key=True)
    tenant_id: Mapped[UUID] = mapped_column(ForeignKey("tenants.id", ondelete="CASCADE"))
    branch_id: Mapped[UUID | None] = mapped_column(ForeignKey("branches.id", ondelete="SET NULL"), default=None)
    device_identifier: Mapped[str]
    display_name: Mapped[str]
    provider: Mapped[str]
    config_json: Mapped[dict[str, object]] = mapped_column(JSONB, default=dict)
    credentials_encrypted: Mapped[str | None] = mapped_column(Text, default=None)
    is_active: Mapped[bool] = mapped_column(default=True, server_default="true")
    last_sync_at: Mapped[datetime | None] = mapped_column(default=None)
    last_sync_status: Mapped[str | None] = mapped_column(default=None)
    created_at: Mapped[datetime]
    updated_at: Mapped[datetime]
