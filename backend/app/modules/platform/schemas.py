"""Request and response schemas for the LM Software platform admin portal."""

from __future__ import annotations

from datetime import datetime
from typing import Annotated, Literal
from uuid import UUID

from pydantic import BaseModel, Field, StringConstraints

TenantFilter = Literal["ACTIVE", "SUSPENDED", "INACTIVE"]
DeviceProvider = Literal["ETIME_OFFICE", "EDGE", "ANDROID_FACE_TERMINAL", "BIOMETRIC"]
NonEmptyName = Annotated[str, StringConstraints(strip_whitespace=True, min_length=2, max_length=200)]


class PlatformLoginIn(BaseModel):
    email: str = Field(min_length=3, max_length=255)
    password: str = Field(min_length=1, max_length=200)


class PlatformLoginOut(BaseModel):
    ticket: str
    dev_code: str | None = None


class PlatformVerifyIn(BaseModel):
    ticket: str = Field(min_length=20, max_length=120)
    code: str = Field(pattern=r"^\d{6}$")


class PlatformMeOut(BaseModel):
    id: UUID
    email: str
    full_name: str


class PlatformTenantOut(BaseModel):
    id: UUID
    name: str
    subdomain: str
    display_name: str
    logo_url: str | None = None
    is_active: bool
    is_suspended: bool
    suspended_reason: str | None = None
    suspended_at: datetime | None = None
    android_face_terminal_enabled: bool = False
    created_at: datetime
    owner_name: str | None = None
    owner_email: str | None = None


class PlatformTenantPageOut(BaseModel):
    items: list[PlatformTenantOut]
    total: int


class TenantSetupOut(BaseModel):
    branches: int
    departments: int
    designations: int
    users: int
    employees: int
    devices: int
    shift_templates: int
    policies: int


class PlatformEventOut(BaseModel):
    id: int
    at: datetime
    admin_name: str
    action: str
    tenant_id: UUID | None = None
    tenant_name: str | None = None
    note: str | None = None


class PlatformEventPageOut(BaseModel):
    items: list[PlatformEventOut]
    total: int


class PlatformBranchOut(BaseModel):
    id: UUID
    name: str
    code: str


class PlatformDeviceOut(BaseModel):
    id: UUID
    tenant_id: UUID
    branch_id: UUID | None = None
    branch_name: str | None = None
    device_identifier: str
    display_name: str
    provider: str
    config_json: dict[str, object]
    has_credentials: bool
    is_active: bool
    last_sync_at: datetime | None = None
    last_sync_status: str | None = None
    last_seen_at: datetime | None = None
    created_at: datetime
    updated_at: datetime


class PlatformDeviceCreateIn(BaseModel):
    branch_id: UUID | None = None
    device_identifier: str = Field(min_length=1, max_length=120)
    display_name: NonEmptyName
    provider: DeviceProvider
    config_json: dict[str, object] = Field(default_factory=dict)
    credentials: dict[str, str] | None = None


class PlatformDeviceUpdateIn(BaseModel):
    branch_id: UUID | None = None
    display_name: str | None = Field(default=None, min_length=2, max_length=200)
    config_json: dict[str, object] | None = None
    credentials: dict[str, str] | None = None
    clear_credentials: bool = False
    is_active: bool | None = None


class PlatformTenantDetailOut(BaseModel):
    tenant: PlatformTenantOut
    setup: TenantSetupOut
    branches: list[PlatformBranchOut]
    devices: list[PlatformDeviceOut]
    history: list[PlatformEventOut]


class PlatformTenantCreateIn(BaseModel):
    name: NonEmptyName
    subdomain: str = Field(min_length=2, max_length=63, pattern=r"^[a-z0-9][a-z0-9-]*[a-z0-9]$|^[a-z0-9]{2}$")
    display_name: NonEmptyName | None = None
    owner_name: NonEmptyName
    owner_email: str = Field(min_length=5, max_length=255)
    branch_name: str = Field(default="Main Office", min_length=2, max_length=120)
    branch_code: str = Field(default="MAIN", min_length=2, max_length=20)
    android_face_terminal_enabled: bool = False


class PlatformTenantCreateOut(BaseModel):
    id: UUID
    subdomain: str
    invite_sent: bool
    setup_url: str | None = None


class PlatformResendInviteOut(BaseModel):
    invite_sent: bool
    setup_url: str | None = None


class PlatformTenantUpdateIn(BaseModel):
    display_name: str | None = Field(default=None, min_length=1, max_length=200)
    logo_url: str | None = Field(default=None, max_length=500)
    android_face_terminal_enabled: bool | None = None
    note: str | None = Field(default=None, max_length=300)


class PlatformSuspendIn(BaseModel):
    reason: Annotated[str, StringConstraints(strip_whitespace=True, min_length=3, max_length=300)]

