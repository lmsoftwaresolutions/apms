"""Bulk-upload parsing and org-permission checks that do not need a database."""

import io
from datetime import date, datetime
from types import SimpleNamespace
from uuid import uuid4

from openpyxl import Workbook

from app.modules.employees.service import _OrgPlan, _parse_date, parse_upload_file


def test_parse_date_accepts_excel_datetime_text() -> None:
    assert _parse_date("2026-01-01 00:00:00") == date(2026, 1, 1)
    assert _parse_date(datetime(2026, 1, 1, 0, 0)) == date(2026, 1, 1)
    assert _parse_date("2026-01-01T00:00:00") == date(2026, 1, 1)
    assert _parse_date("not-a-date") is None


def test_parse_upload_file_keeps_excel_date_cells() -> None:
    workbook = Workbook()
    sheet = workbook.active
    assert sheet is not None
    sheet.append(["employee_code", "date_of_joining", "date_of_birth", "probation_end_date"])
    sheet.append(["EMP1", datetime(2026, 1, 1), datetime(1990, 5, 15), datetime(2026, 7, 1)])
    buffer = io.BytesIO()
    workbook.save(buffer)

    rows = parse_upload_file(buffer.getvalue(), "people.xlsx")

    assert rows == [
        {
            "employee_code": "EMP1",
            "date_of_joining": "2026-01-01",
            "date_of_birth": "1990-05-15",
            "probation_end_date": "2026-07-01",
        }
    ]


def test_missing_org_requires_the_matching_create_permission() -> None:
    plan = _OrgPlan([], [], [], set())

    errors = plan.errors("New Site", "Spinning", "Operator")

    assert any("org.branch.create" in item for item in errors)
    assert not any("org.department.create" in item for item in errors)


def test_existing_org_needs_no_create_permission() -> None:
    branch_id = uuid4()
    department_id = uuid4()
    branches = [SimpleNamespace(id=branch_id, name="Main Gate", is_active=True)]
    departments = [SimpleNamespace(id=department_id, branch_id=branch_id, name="Spinning", is_active=True)]
    designations = [SimpleNamespace(department_id=department_id, name="Operator", is_active=True)]
    plan = _OrgPlan(branches, departments, designations, set())

    assert plan.errors("Main Gate", "Spinning", "Operator") == []


def test_create_permissions_allow_a_new_org_and_reuse_it() -> None:
    plan = _OrgPlan(
        [],
        [],
        [],
        {"org.branch.create", "org.department.create", "org.designation.create"},
    )

    assert plan.errors("New Site", "Spinning", "Operator") == []
    assert plan.errors("New Site", "Spinning", "Operator") == []
