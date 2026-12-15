from datetime import datetime
from uuid import UUID

from sqlalchemy import ForeignKey, UniqueConstraint
from sqlalchemy.orm import Mapped, mapped_column

from app.models.base import Base


class Plan(Base):
    __tablename__ = "plans"

    code: Mapped[str] = mapped_column(primary_key=True)
    name: Mapped[str]


class PlanFeature(Base):
    __tablename__ = "plan_features"

    plan_code: Mapped[str] = mapped_column(ForeignKey("plans.code"), primary_key=True)
    feature_key: Mapped[str] = mapped_column(primary_key=True)


class TenantFeatureOverride(Base):
    __tablename__ = "tenant_feature_overrides"
    __table_args__ = (UniqueConstraint("tenant_id", "feature_key", name="uq_tenant_feature_override"),)

    id: Mapped[UUID] = mapped_column(primary_key=True)
    tenant_id: Mapped[UUID] = mapped_column(ForeignKey("tenants.id"))
    feature_key: Mapped[str]
    enabled: Mapped[bool]
    reason: Mapped[str]
    expires_at: Mapped[datetime | None]
