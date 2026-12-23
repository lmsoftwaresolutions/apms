from datetime import date, datetime
from typing import Any
from uuid import UUID

from pydantic import BaseModel, field_validator, model_validator


class AttendanceSessionRead(BaseModel):
    check_in: str | None = None
    check_out: str | None = None


class DailyAttendanceRead(BaseModel):
    id: UUID
    tenant_id: UUID
    employee_id: UUID
    calendar_date: date
    dated_shift_instance_id: UUID | None = None
    shift_template_id: UUID | None = None
    shift_code: str | None = None
    shift_name: str | None = None
    status: str
    worked_duration_minutes: int
    scheduled_duration_minutes: int
    worked_ratio: float
    late_minutes: int
    early_departure_minutes: int
    overtime_minutes: int
    is_single_punch: bool
    anomaly_code: str | None = None
    created_at: datetime
    updated_at: datetime
    sessions: list[AttendanceSessionRead] = []


class AttendanceTraceRead(BaseModel):
    id: UUID
    tenant_id: UUID
    attendance_record_id: UUID
    employee_id: UUID
    calendar_date: date
    trace_payload: dict[str, Any]
    evaluated_at: datetime


class RecalculateAttendanceRequest(BaseModel):
    employee_id: UUID
    calendar_date: date


class RecalculateRangeRequest(BaseModel):
    start_date: date
    end_date: date
    employee_ids: list[UUID] | None = None
    branch_ids: list[UUID] | None = None
    department_ids: list[UUID] | None = None
    designation_ids: list[UUID] | None = None

    @field_validator("employee_ids")
    @classmethod
    def _employee_ids_non_empty(cls, v: list[UUID] | None) -> list[UUID] | None:
        if v is not None and len(v) == 0:
            raise ValueError("employee_ids must be non-empty when provided")
        return v

    @field_validator("branch_ids")
    @classmethod
    def _branch_ids_non_empty(cls, v: list[UUID] | None) -> list[UUID] | None:
        if v is not None and len(v) == 0:
            raise ValueError("branch_ids must be non-empty when provided")
        return v

    @field_validator("department_ids")
    @classmethod
    def _department_ids_non_empty(cls, v: list[UUID] | None) -> list[UUID] | None:
        if v is not None and len(v) == 0:
            raise ValueError("department_ids must be non-empty when provided")
        return v

    @field_validator("designation_ids")
    @classmethod
    def _designation_ids_non_empty(cls, v: list[UUID] | None) -> list[UUID] | None:
        if v is not None and len(v) == 0:
            raise ValueError("designation_ids must be non-empty when provided")
        return v

    @model_validator(mode="after")
    def _validate_date_range(self) -> "RecalculateRangeRequest":
        if self.end_date < self.start_date:
            raise ValueError("end_date must be on or after start_date")
        if (self.end_date - self.start_date).days > 62:
            raise ValueError("date range must not exceed 62 days")
        return self


class RecalculateRangeResponse(BaseModel):
    start_date: date
    end_date: date
    employees_processed: int
    days_recalculated: int
    failed: int
    skipped: int = 0


class RecalculateRangeAccepted(BaseModel):
    job_id: str
    status: str
    start_date: date
    end_date: date


class RecalculateRangeJobStatusRead(BaseModel):
    job_id: str
    status: str
    evaluated: int | None = None
    errors: int | None = None
    error: str | None = None


class LiveBoardCard(BaseModel):
    employee_id: UUID
    employee_code: str
    full_name: str
    branch_name: str
    department_name: str
    bucket: str
    detail: str


class LiveBoardRead(BaseModel):
    as_of: datetime
    in_count: int
    late_count: int
    missing_count: int
    absent_3_day_count: int
    cards: list[LiveBoardCard]


class UnassignedPunchRead(BaseModel):
    punch_id: UUID
    employee_id: UUID
    employee_code: str
    full_name: str
    branch_name: str
    department_name: str
    calendar_date: date
    punch_time: datetime
    source: str
    punch_direction: str | None = None
    reason: str
    reason_detail: str


class PaginatedAnomaliesRead(BaseModel):
    items: list[DailyAttendanceRead]
    total: int
    all_count: int
    needs_review_count: int
    single_punch_count: int
    late_penalty_count: int
    page: int
    page_size: int


class PaginatedUnassignedPunchesRead(BaseModel):
    items: list[UnassignedPunchRead]
    total: int
    all_count: int
    no_shift_count: int
    outside_window_count: int
    rest_or_holiday_count: int
    page: int
    page_size: int


class EmployeeSummaryItemRead(BaseModel):
    employee_id: UUID
    employee_code: str
    full_name: str
    is_active: bool
    branch_id: UUID
    department_name: str | None = None
    designation_name: str | None = None
    days: int
    present: int
    half_day: int
    absent: int
    anomalies: int
    worked_minutes: int
    overtime_minutes: int


class PaginatedEmployeeSummaryRead(BaseModel):
    items: list[EmployeeSummaryItemRead]
    total: int
    page: int
    page_size: int
    last_calculated_at: datetime | None = None


class DailyRollupCountsRead(BaseModel):
    present: int
    half_day: int
    absent: int
    anomaly: int
    total: int


class PaginatedDailyAttendanceRead(BaseModel):
    items: list[DailyAttendanceRead]
    total: int
    counts: DailyRollupCountsRead
    page: int
    page_size: int
    last_calculated_at: datetime | None = None
