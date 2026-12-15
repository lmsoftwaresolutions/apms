from datetime import datetime
from uuid import UUID

from sqlalchemy import ForeignKey, LargeBinary, UniqueConstraint
from sqlalchemy.orm import Mapped, mapped_column

from app.models.base import Base


class MusterExportJob(Base):
    __tablename__ = "muster_export_jobs"
    __table_args__ = (
        UniqueConstraint("tenant_id", "request_key", name="uq_muster_export_request"),
    )

    id: Mapped[UUID] = mapped_column(primary_key=True)
    tenant_id: Mapped[UUID] = mapped_column(ForeignKey("tenants.id"))
    request_key: Mapped[str]
    calendar_year: Mapped[int]
    calendar_month: Mapped[int]
    export_format: Mapped[str]
    template: Mapped[str]
    department_id: Mapped[UUID | None]
    branch_id: Mapped[UUID | None]
    status: Mapped[str]
    filename: Mapped[str]
    media_type: Mapped[str]
    content: Mapped[bytes | None] = mapped_column(LargeBinary)
    error_detail: Mapped[str | None]
    created_at: Mapped[datetime]
    updated_at: Mapped[datetime]
