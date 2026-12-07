from uuid import UUID

from pydantic import BaseModel, Field, field_validator

from app.schemas.common import DeletedOut

__all__ = ["DepartmentOut", "DepartmentCreate", "DepartmentUpdate", "DeletedOut"]


def _normalize_weekly_off_days(value: list[int] | None) -> list[int] | None:
    if value is None:
        return None
    for day in value:
        if day < 0 or day > 6:
            raise ValueError("weekly_off_days values must be between 0 (Monday) and 6 (Sunday).")
    return sorted(set(value))


class DepartmentOut(BaseModel):
    id: UUID
    branch_id: UUID
    name: str
    code: str
    parent_dept_id: UUID | None = None
    weekly_off_days: list[int] | None = None
    weekly_off_paid: bool | None = None
    is_active: bool


class DepartmentCreate(BaseModel):
    branch_id: UUID
    name: str = Field(min_length=1, max_length=200)
    code: str = Field(min_length=2, max_length=20, pattern=r"^[A-Z0-9_-]+$")
    parent_dept_id: UUID | None = None
    weekly_off_days: list[int] | None = None
    weekly_off_paid: bool | None = None

    @field_validator("weekly_off_days")
    @classmethod
    def check_weekly_off_days(cls, value: list[int] | None) -> list[int] | None:
        return _normalize_weekly_off_days(value)


class DepartmentUpdate(BaseModel):
    branch_id: UUID | None = None
    name: str | None = Field(default=None, min_length=1, max_length=200)
    code: str | None = Field(default=None, min_length=2, max_length=20, pattern=r"^[A-Z0-9_-]+$")
    parent_dept_id: UUID | None = None
    weekly_off_days: list[int] | None = None
    weekly_off_paid: bool | None = None
    is_active: bool | None = None

    @field_validator("weekly_off_days")
    @classmethod
    def check_weekly_off_days(cls, value: list[int] | None) -> list[int] | None:
        return _normalize_weekly_off_days(value)

