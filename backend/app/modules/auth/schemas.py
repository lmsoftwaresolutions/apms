from uuid import UUID

from pydantic import BaseModel, Field


class TokenOut(BaseModel):
    access_token: str
    token_type: str = "bearer"
    must_change_password: bool = False


class LoginIn(BaseModel):
    email: str = Field(min_length=3, max_length=255)
    password: str = Field(min_length=8, max_length=200)


class EmployeeLoginIn(BaseModel):
    subdomain: str = Field(min_length=1, max_length=100)
    employee_code: str = Field(min_length=1, max_length=50)
    password: str = Field(min_length=4, max_length=200)


class ChangePasswordIn(BaseModel):
    current_password: str = Field(min_length=4, max_length=200)
    new_password: str = Field(min_length=8, max_length=200)


class SetupPasswordIn(BaseModel):
    token: str = Field(min_length=20, max_length=200)
    new_password: str = Field(min_length=8, max_length=200)


class TenantOut(BaseModel):
    id: UUID
    display_name: str
    logo_url: str | None
    android_face_terminal_enabled: bool = False


class TenantUpdate(BaseModel):
    display_name: str | None = Field(default=None, min_length=1, max_length=200)
    logo_url: str | None = Field(default=None, max_length=500)
    android_face_terminal_enabled: bool | None = None


class MeOut(BaseModel):
    id: UUID
    email: str
    full_name: str
    tenant: TenantOut
    permissions: list[str]
    roles: list[str] = Field(default_factory=list)
    employee_id: UUID | None = None
    employee_code: str | None = None
    must_change_password: bool = False
