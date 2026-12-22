from datetime import date
from decimal import Decimal
from typing import Annotated
from uuid import UUID

from fastapi import APIRouter, Depends, Query
from pydantic import BaseModel, Field

from app.api.deps import CurrentUser, SessionDep, require_permission
from app.core.errors import ProblemError
from app.modules.employees import repository as emp_repo
from app.modules.leave.ledger import sandwiched_dates
from app.modules.leave.repository import get_holiday, list_holidays, list_leave_types, list_requests
from app.modules.leave.service import (
    create_holiday,
    create_leave_request,
    create_leave_type,
    credit_leave,
    delete_holiday,
    delete_leave_type,
    employee_balances,
    review_leave_request,
    update_holiday,
    update_leave_type,
)

router = APIRouter(prefix="/leave", tags=["leave"])


class LeaveTypeCreate(BaseModel):
    code: str = Field(min_length=2, max_length=30)
    name: str = Field(min_length=2, max_length=120)
    allow_negative_balance: bool = False
    sandwich_enabled: bool = False
    is_paid: bool = True


class LeaveTypeUpdate(BaseModel):
    code: str | None = Field(default=None, min_length=2, max_length=30)
    name: str | None = Field(default=None, min_length=2, max_length=120)
    allow_negative_balance: bool | None = None
    sandwich_enabled: bool | None = None
    is_paid: bool | None = None


class HolidayCreate(BaseModel):
    branch_id: UUID
    calendar_date: date
    name: str = Field(min_length=2, max_length=160)
    is_paid: bool = True


class HolidayUpdate(BaseModel):
    branch_id: UUID | None = None
    calendar_date: date | None = None
    name: str | None = Field(default=None, min_length=2, max_length=160)
    is_paid: bool | None = None


class LeaveRequestCreate(BaseModel):
    employee_id: UUID | None = None
    leave_type_id: UUID
    start_date: date
    end_date: date
    portion: str = "FULL"
    reason: str = Field(min_length=3, max_length=1000)


class LeaveReview(BaseModel):
    approve: bool
    comment: str | None = None


class LeaveCredit(BaseModel):
    employee_id: UUID
    leave_type_id: UUID
    days: Decimal = Field(gt=0, max_digits=6, decimal_places=1)
    calendar_date: date
    entry_type: str = "ACCRUAL"


class BulkLeaveCredit(BaseModel):
    employee_ids: list[UUID] = Field(min_length=1, max_length=500)
    leave_type_id: UUID
    days: Decimal = Field(gt=0, max_digits=6, decimal_places=1)
    calendar_date: date
    entry_type: str = "CREDIT"


class SandwichDay(BaseModel):
    calendar_date: date
    kind: str
    status: str = "PRESENT"


@router.post("/types", status_code=201)
async def add_type(
    payload: LeaveTypeCreate,
    session: SessionDep,
    current: Annotated[CurrentUser, Depends(require_permission("leave.type.manage"))],
) -> dict[str, str]:
    row = await create_leave_type(
        session,
        current.tenant_id,
        payload.code,
        payload.name,
        payload.allow_negative_balance,
        payload.sandwich_enabled,
        payload.is_paid,
    )
    return {"id": str(row.id), "code": row.code}


@router.get("/types")
async def types(
    session: SessionDep,
    current: Annotated[CurrentUser, Depends(require_permission("leave.request.read", "leave.type.manage"))],
) -> list[dict[str, object]]:
    rows = await list_leave_types(session, current.tenant_id)
    return [
        {
            "id": str(row.id),
            "code": row.code,
            "name": row.name,
            "allow_negative_balance": row.allow_negative_balance,
            "sandwich_enabled": row.sandwich_enabled,
            "is_paid": row.is_paid,
        }
        for row in rows
    ]


@router.patch("/types/{leave_type_id}")
async def edit_type(
    leave_type_id: UUID,
    payload: LeaveTypeUpdate,
    session: SessionDep,
    current: Annotated[CurrentUser, Depends(require_permission("leave.type.manage"))],
) -> dict[str, object]:
    row = await update_leave_type(
        session,
        current.tenant_id,
        leave_type_id,
        code=payload.code,
        name=payload.name,
        allow_negative_balance=payload.allow_negative_balance,
        sandwich_enabled=payload.sandwich_enabled,
        is_paid=payload.is_paid,
    )
    return {
        "id": str(row.id),
        "code": row.code,
        "name": row.name,
        "allow_negative_balance": row.allow_negative_balance,
        "sandwich_enabled": row.sandwich_enabled,
        "is_paid": row.is_paid,
    }


@router.delete("/types/{leave_type_id}", status_code=204)
async def remove_type(
    leave_type_id: UUID,
    session: SessionDep,
    current: Annotated[CurrentUser, Depends(require_permission("leave.type.manage"))],
) -> None:
    await delete_leave_type(session, current.tenant_id, leave_type_id)


@router.post("/holidays", status_code=201)
async def add_holiday(
    payload: HolidayCreate,
    session: SessionDep,
    current: Annotated[CurrentUser, Depends(require_permission("leave.holiday.manage"))],
) -> dict[str, str]:
    row = await create_holiday(
        session, current.tenant_id, payload.branch_id, payload.calendar_date, payload.name, payload.is_paid
    )
    return {"id": str(row.id), "name": row.name}


@router.get("/holidays")
async def holidays(
    session: SessionDep,
    current: Annotated[CurrentUser, Depends(require_permission("leave.request.read", "leave.holiday.manage"))],
    branch_id: Annotated[UUID, Query()],
    start_date: Annotated[date, Query()],
    end_date: Annotated[date, Query()],
) -> list[dict[str, object]]:
    rows = await list_holidays(session, current.tenant_id, branch_id, start_date, end_date)
    return [
        {
            "id": str(row.id),
            "branch_id": str(row.branch_id),
            "calendar_date": row.calendar_date.isoformat(),
            "name": row.name,
            "is_paid": row.is_paid,
        }
        for row in rows
    ]


@router.get("/holidays/{holiday_id}")
async def holiday_detail(
    holiday_id: UUID,
    session: SessionDep,
    current: Annotated[CurrentUser, Depends(require_permission("leave.request.read", "leave.holiday.manage"))],
) -> dict[str, object]:
    row = await get_holiday(session, current.tenant_id, holiday_id)
    if row is None:
        raise ProblemError(404, "Holiday not found", "The holiday is not in this tenant.")
    return {
        "id": str(row.id),
        "branch_id": str(row.branch_id),
        "calendar_date": row.calendar_date.isoformat(),
        "name": row.name,
        "is_paid": row.is_paid,
    }


@router.patch("/holidays/{holiday_id}")
async def edit_holiday(
    holiday_id: UUID,
    payload: HolidayUpdate,
    session: SessionDep,
    current: Annotated[CurrentUser, Depends(require_permission("leave.holiday.manage"))],
) -> dict[str, object]:
    row = await update_holiday(
        session,
        current.tenant_id,
        holiday_id,
        branch_id=payload.branch_id,
        calendar_date=payload.calendar_date,
        name=payload.name,
        is_paid=payload.is_paid,
    )
    return {
        "id": str(row.id),
        "branch_id": str(row.branch_id),
        "calendar_date": row.calendar_date.isoformat(),
        "name": row.name,
        "is_paid": row.is_paid,
    }


@router.delete("/holidays/{holiday_id}", status_code=204)
async def remove_holiday(
    holiday_id: UUID,
    session: SessionDep,
    current: Annotated[CurrentUser, Depends(require_permission("leave.holiday.manage"))],
) -> None:
    await delete_holiday(session, current.tenant_id, holiday_id)


@router.post("/requests", status_code=201)
async def add_request(
    payload: LeaveRequestCreate,
    session: SessionDep,
    current: Annotated[CurrentUser, Depends(require_permission("leave.request.create"))],
) -> dict[str, str]:
    employee_id = payload.employee_id
    if "leave.request.review" not in current.permissions:
        own = await emp_repo.get_employee_by_user_id(session, current.tenant_id, current.user.id)
        if own is None:
            raise ProblemError(404, "Employee profile missing", "This sign-in is not linked to an employee.")
        employee_id = own.id
    elif employee_id is None:
        raise ProblemError(422, "Employee required", "A reviewer must name the employee.")
    row = await create_leave_request(
        session,
        current.tenant_id,
        employee_id,
        payload.leave_type_id,
        payload.start_date,
        payload.end_date,
        payload.portion,
        payload.reason,
    )
    return {"id": str(row.id), "status": row.status, "days": str(row.days)}


@router.get("/requests")
async def requests(
    session: SessionDep,
    current: Annotated[CurrentUser, Depends(require_permission("leave.request.read"))],
) -> list[dict[str, str]]:
    employee_id = None
    if "leave.request.review" not in current.permissions:
        own = await emp_repo.get_employee_by_user_id(session, current.tenant_id, current.user.id)
        if own is None:
            return []
        employee_id = own.id
    rows = await list_requests(session, current.tenant_id, employee_id)
    labels = await emp_repo.list_employee_labels(session, current.tenant_id, [row.employee_id for row in rows])
    return [
        {
            "id": str(row.id),
            "employee_id": str(row.employee_id),
            "employee_code": labels.get(row.employee_id, ("", ""))[0],
            "employee_name": labels.get(row.employee_id, ("", ""))[1],
            "start_date": row.start_date.isoformat(),
            "end_date": row.end_date.isoformat(),
            "portion": row.portion,
            "days": str(row.days),
            "status": row.status,
            "reason": row.reason,
            "leave_type_id": str(row.leave_type_id),
            "approver_comment": row.approver_comment or "",
        }
        for row in rows
    ]


@router.post("/requests/{request_id}/review")
async def review(
    request_id: UUID,
    payload: LeaveReview,
    session: SessionDep,
    current: Annotated[CurrentUser, Depends(require_permission("leave.request.review"))],
) -> dict[str, object]:
    row = await review_leave_request(
        session,
        current.tenant_id,
        request_id,
        current.user.id,
        payload.approve,
        payload.comment,
    )
    skipped: list[str] = []
    if payload.approve:
        from datetime import timedelta

        from app.modules.attendance.service import calculate_and_save_daily_attendance
        from app.modules.roster.repository import get_dated_shift_instance_by_employee_and_date

        day = row.start_date
        while day <= row.end_date:
            instance = await get_dated_shift_instance_by_employee_and_date(
                session, current.tenant_id, row.employee_id, day, published_only=True
            )
            if instance is None:
                skipped.append(day.isoformat())
            else:
                await calculate_and_save_daily_attendance(
                    session=session,
                    tenant_id=current.tenant_id,
                    employee_id=row.employee_id,
                    calendar_date=day,
                )
            day += timedelta(days=1)
    return {"id": str(row.id), "status": row.status, "skipped_dates": skipped}


@router.post("/credits", status_code=201)
async def credit(
    payload: LeaveCredit,
    session: SessionDep,
    current: Annotated[CurrentUser, Depends(require_permission("leave.ledger.credit"))],
) -> dict[str, str]:
    row = await credit_leave(
        session,
        current.tenant_id,
        payload.employee_id,
        payload.leave_type_id,
        payload.days,
        payload.calendar_date,
        payload.entry_type,
    )
    return {"id": str(row.id), "entry_type": row.entry_type, "days": str(row.days)}


@router.post("/credits/bulk", status_code=201)
async def bulk_credit(
    payload: BulkLeaveCredit,
    session: SessionDep,
    current: Annotated[CurrentUser, Depends(require_permission("leave.ledger.credit"))],
) -> dict[str, object]:
    unique_ids = list(dict.fromkeys(payload.employee_ids))
    created_ids: list[str] = []
    for emp_id in unique_ids:
        row = await credit_leave(
            session,
            current.tenant_id,
            emp_id,
            payload.leave_type_id,
            payload.days,
            payload.calendar_date,
            payload.entry_type,
        )
        created_ids.append(str(row.id))
    return {"credited_count": len(created_ids), "days": str(payload.days), "entry_type": payload.entry_type}


@router.get("/balances")
async def balances(
    session: SessionDep,
    current: Annotated[CurrentUser, Depends(require_permission("leave.request.read"))],
    employee_id: Annotated[UUID | None, Query()] = None,
) -> list[dict[str, str]]:
    target = employee_id
    if "leave.request.review" not in current.permissions:
        own = await emp_repo.get_employee_by_user_id(session, current.tenant_id, current.user.id)
        if own is None:
            return []
        target = own.id
    elif target is None:
        raise ProblemError(422, "Employee required", "A reviewer must name the employee.")
    return await employee_balances(session, current.tenant_id, target)


@router.post("/sandwich")
async def sandwich(
    payload: list[SandwichDay],
    current: Annotated[CurrentUser, Depends(require_permission("leave.request.review"))],
) -> dict[str, list[str]]:
    del current
    dates = sandwiched_dates([(item.calendar_date, item.kind, item.status) for item in payload])
    return {"dates": [item.isoformat() for item in dates]}
