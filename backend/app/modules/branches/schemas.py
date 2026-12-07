from uuid import UUID

from pydantic import BaseModel, Field, field_validator

from app.schemas.common import DeletedOut

__all__ = ["BranchOut", "BranchCreate", "BranchUpdate", "DeletedOut"]


def _normalize_weekly_off_days(value: list[int] | None) -> list[int] | None:
    if value is None:
        return None
    for day in value:
        if day < 0 or day > 6:
            raise ValueError("weekly_off_days values must be between 0 (Monday) and 6 (Sunday).")
    return sorted(set(value))


class BranchOut(BaseModel):
    id: UUID
    name: str
    code: str
    registration_number: str | None
    geofence_latitude: float | None = None
    geofence_longitude: float | None = None
    geofence_radius_m: int | None = None
    geofence_department_ids: list[UUID] | None = None
    geofence_employee_ids: list[UUID] | None = None
    allowed_bssids: list[str] | None = None
    weekly_off_days: list[int] = Field(default_factory=list)
    weekly_off_paid: bool = True
    is_active: bool


class BranchCreate(BaseModel):
    name: str = Field(min_length=1, max_length=200)
    code: str = Field(min_length=2, max_length=20, pattern=r"^[A-Z0-9_-]+$")
    registration_number: str | None = Field(default=None, min_length=1, max_length=80)
    geofence_latitude: float | None = Field(default=None, ge=-90.0, le=90.0)
    geofence_longitude: float | None = Field(default=None, ge=-180.0, le=180.0)
    geofence_radius_m: int | None = Field(default=None, ge=10, le=50000)
    geofence_department_ids: list[UUID] | None = None
    geofence_employee_ids: list[UUID] | None = None
    allowed_bssids: list[str] | None = None
    weekly_off_days: list[int] = Field(default_factory=list)
    weekly_off_paid: bool = True

    @field_validator("weekly_off_days")
    @classmethod
    def check_weekly_off_days(cls, value: list[int]) -> list[int]:
        return _normalize_weekly_off_days(value) or []


class BranchUpdate(BaseModel):
    name: str | None = Field(default=None, min_length=1, max_length=200)
    code: str | None = Field(default=None, min_length=2, max_length=20, pattern=r"^[A-Z0-9_-]+$")
    registration_number: str | None = Field(default=None, min_length=1, max_length=80)
    geofence_latitude: float | None = Field(default=None, ge=-90.0, le=90.0)
    geofence_longitude: float | None = Field(default=None, ge=-180.0, le=180.0)
    geofence_radius_m: int | None = Field(default=None, ge=10, le=50000)
    geofence_department_ids: list[UUID] | None = None
    geofence_employee_ids: list[UUID] | None = None
    allowed_bssids: list[str] | None = None
    weekly_off_days: list[int] | None = None
    weekly_off_paid: bool | None = None
    is_active: bool | None = None

    @field_validator("weekly_off_days")
    @classmethod
    def check_weekly_off_days(cls, value: list[int] | None) -> list[int] | None:
        return _normalize_weekly_off_days(value)
