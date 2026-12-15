import io

import httpx
import pytest
from httpx import ASGITransport

from app.main import app

LOGIN_EMAIL = "admin@northmill.example"
LOGIN_PASSWORD = "ChangeMe-Admin-1"


async def _admin_headers(client: httpx.AsyncClient) -> dict[str, str]:
    resp = await client.post(
        "/api/v1/auth/login",
        json={"email": LOGIN_EMAIL, "password": LOGIN_PASSWORD},
    )
    assert resp.status_code == 200, f"admin login failed: {resp.text}"
    token = resp.json()["access_token"]
    return {"Authorization": f"Bearer {token}"}


async def _tenant_ids(client: httpx.AsyncClient, headers: dict[str, str]) -> dict[str, str]:
    """Resolve branch id and the EMP001/EMP002 employee ids from the directory."""
    emp_resp = await client.get("/api/v1/employees", headers=headers)
    assert emp_resp.status_code == 200, emp_resp.text
    employees = emp_resp.json()
    branch_resp = await client.get("/api/v1/branches", headers=headers)
    assert branch_resp.status_code == 200
    branch_id = branch_resp.json()[0]["id"]

    ids: dict[str, str] = {"branch_id": branch_id}
    for emp in employees:
        if emp["employee_code"] == "EMP001":
            ids["emp001_id"] = emp["id"]
        elif emp["employee_code"] == "EMP002":
            ids["emp002_id"] = emp["id"]
    return ids


def _csv_text(rows: list[list[str]]) -> str:
    buffer = io.StringIO()
    for row in rows:
        buffer.write(",".join(row))
        buffer.write("\n")
    return buffer.getvalue()


@pytest.mark.asyncio
async def test_download_employee_template() -> None:
    transport = ASGITransport(app=app)
    async with httpx.AsyncClient(transport=transport, base_url="http://test") as client:
        headers = await _admin_headers(client)
        resp = await client.get("/api/v1/employees/bulk-template", headers=headers)
        assert resp.status_code == 200, resp.text
        assert "spreadsheetml.sheet" in resp.headers.get("content-type", "")
        disposition = resp.headers.get("content-disposition", "")
        assert "employee_bulk_upload_template.xlsx" in disposition

        content = resp.content
        assert content[:2] == b"PK"  # xlsx is a zip

        # Parse the workbook to verify headers and example row
        from openpyxl import load_workbook

        workbook = load_workbook(io.BytesIO(content), data_only=True)
        sheet = workbook.active
        all_rows = list(sheet.iter_rows(values_only=True))
        assert len(all_rows) >= 2
        header_row = [str(h).strip() for h in all_rows[0]]
        expected_headers = [
            "employee_code",
            "full_name",
            "branch_name",
            "date_of_joining",
            "department_name",
            "designation_name",
            "policy_code",
            "employment_type",
            "date_of_birth",
            "probation_end_date",
            "confirmation_date",
            "pan",
            "aadhaar",
            "bank_account",
            "bank_ifsc",
            "epf_uan",
            "esic_number",
            "biometric_consent",
            "is_active",
            "create_login",
            "email",
            "password",
        ]
        assert header_row == expected_headers
        example_row = all_rows[1]
        assert example_row[0] == "EMP1001"
        assert example_row[2] == "Main Gate"  # branch_name
        login_index = header_row.index("create_login")
        password_index = header_row.index("password")
        assert str(example_row[login_index]).strip().upper() == "FALSE"
        assert example_row[password_index] in (None, "")


@pytest.mark.asyncio
async def test_bulk_upload_dry_run_csv_preview() -> None:
    transport = ASGITransport(app=app)
    async with httpx.AsyncClient(transport=transport, base_url="http://test") as client:
        headers = await _admin_headers(client)
        ids = await _tenant_ids(client, headers)
        ids["branch_id"]

        rows = [
            ["employee_code", "full_name", "branch_name", "date_of_joining", "create_login", "email", "password"],
            ["EMP-DRY1", "Dry Run Worker", "Main Gate", "2026-01-01", "TRUE", "dryrun.one@example.com", ""],
        ]
        csv_text = _csv_text(rows)

        boundary = "----WebKitFormBoundarybulk"
        parts = [
            f"--{boundary}",
            'Content-Disposition: form-data; name="file"; filename="dryrun.csv"',
            "Content-Type: text/csv",
            "",
            csv_text,
            f"--{boundary}--",
            "",
        ]
        body = "\r\n".join(parts)
        resp = await client.post(
            "/api/v1/employees/bulk-upload?dry_run=true&mode=atomic",
            headers={**headers, "Content-Type": f"multipart/form-data; boundary={boundary}"},
            content=body,
        )
        assert resp.status_code == 200, resp.text
        data = resp.json()
        assert data["dry_run"] is True
        assert data["mode"] == "atomic"
        assert data["total_rows"] == 1
        assert data["created_count"] == 0
        assert data["valid_count"] == 1
        assert data["error_count"] == 0
        assert data["created_credentials"] == []
        assert len(data["preview_rows"]) == 1
        assert data["preview_rows"][0]["row"] == 2
        assert data["preview_rows"][0]["employee_code"] == "EMP-DRY1"
        assert data["preview_rows"][0]["full_name"] == "Dry Run Worker"
        assert data["preview_rows"][0]["status"] == "VALID"
        assert data["preview_rows"][0]["errors"] == []
        # No employee should have been persisted
        list_resp = await client.get("/api/v1/employees", headers=headers)
        codes = [e["employee_code"] for e in list_resp.json()]
        assert "EMP-DRY1" not in codes


@pytest.mark.asyncio
async def test_bulk_upload_atomic_create_csv() -> None:
    transport = ASGITransport(app=app)
    async with httpx.AsyncClient(transport=transport, base_url="http://test") as client:
        headers = await _admin_headers(client)
        ids = await _tenant_ids(client, headers)
        ids["branch_id"]

        import uuid as _uuid
        code = f"EMP-AT{_uuid.uuid4().hex[:6].upper()}"
        rows = [
            ["employee_code", "full_name", "branch_name", "date_of_joining"],
            [code, "Atomic Worker", "Main Gate", "2026-01-01"],
        ]
        csv_text = _csv_text(rows)

        boundary = "----WebKitFormBoundarybulk"
        parts = [
            f"--{boundary}",
            'Content-Disposition: form-data; name="file"; filename="atomic.csv"',
            "Content-Type: text/csv",
            "",
            csv_text,
            f"--{boundary}--",
            "",
        ]
        body = "\r\n".join(parts)
        resp = await client.post(
            "/api/v1/employees/bulk-upload?dry_run=false&mode=atomic",
            headers={**headers, "Content-Type": f"multipart/form-data; boundary={boundary}"},
            content=body,
        )
        assert resp.status_code == 200, resp.text
        data = resp.json()
        assert data["dry_run"] is False
        assert data["mode"] == "atomic"
        assert data["total_rows"] == 1
        assert data["created_count"] == 1
        assert data["error_count"] == 0
        assert data["errors"] == []
        assert data["created_credentials"] == []  # no login requested

        list_resp = await client.get("/api/v1/employees", headers=headers)
        assert any(e["employee_code"] == code for e in list_resp.json())


@pytest.mark.asyncio
async def test_bulk_upload_atomic_all_or_nothing() -> None:
    transport = ASGITransport(app=app)
    async with httpx.AsyncClient(transport=transport, base_url="http://test") as client:
        headers = await _admin_headers(client)
        await _tenant_ids(client, headers)

        import uuid as _uuid
        good_code = f"EMP-AN{_uuid.uuid4().hex[:6].upper()}"
        # EMP001 already exists -> triggers a duplicate error, invalidating the whole atomic batch
        rows = [
            ["employee_code", "full_name", "branch_name", "date_of_joining"],
            [good_code, "Good Worker", "Main Gate", "2026-01-01"],
            ["EMP001", "Duplicate Worker", "Main Gate", "2026-01-01"],
        ]
        csv_text = _csv_text(rows)

        boundary = "----WebKitFormBoundarybulk"
        parts = [
            f"--{boundary}",
            'Content-Disposition: form-data; name="file"; filename="atomic.csv"',
            "Content-Type: text/csv",
            "",
            csv_text,
            f"--{boundary}--",
            "",
        ]
        body = "\r\n".join(parts)
        resp = await client.post(
            "/api/v1/employees/bulk-upload?dry_run=false&mode=atomic",
            headers={**headers, "Content-Type": f"multipart/form-data; boundary={boundary}"},
            content=body,
        )
        assert resp.status_code == 200, resp.text
        data = resp.json()
        assert data["dry_run"] is False
        assert data["mode"] == "atomic"
        assert data["total_rows"] == 2
        assert data["created_count"] == 0  # atomic: one bad row rolls back everything
        assert data["error_count"] >= 1
        assert any("already exists" in err["message"] for err in data["errors"])

        list_resp = await client.get("/api/v1/employees", headers=headers)
        assert not any(e["employee_code"] == good_code for e in list_resp.json())


@pytest.mark.asyncio
async def test_bulk_upload_partial_mode() -> None:
    transport = ASGITransport(app=app)
    async with httpx.AsyncClient(transport=transport, base_url="http://test") as client:
        headers = await _admin_headers(client)
        await _tenant_ids(client, headers)

        import uuid as _uuid
        good_code = f"EMP-PT{_uuid.uuid4().hex[:6].upper()}"
        rows = [
            ["employee_code", "full_name", "branch_name", "date_of_joining"],
            [good_code, "Partial Good Worker", "Main Gate", "2026-01-01"],
            ["EMP001", "Duplicate Worker", "Main Gate", "2026-01-01"],
        ]
        csv_text = _csv_text(rows)

        boundary = "----WebKitFormBoundarybulk"
        parts = [
            f"--{boundary}",
            'Content-Disposition: form-data; name="file"; filename="partial.csv"',
            "Content-Type: text/csv",
            "",
            csv_text,
            f"--{boundary}--",
            "",
        ]
        body = "\r\n".join(parts)
        resp = await client.post(
            "/api/v1/employees/bulk-upload?dry_run=false&mode=partial",
            headers={**headers, "Content-Type": f"multipart/form-data; boundary={boundary}"},
            content=body,
        )
        assert resp.status_code == 200, resp.text
        data = resp.json()
        assert data["mode"] == "partial"
        assert data["total_rows"] == 2
        assert data["created_count"] == 1  # only the valid row
        assert data["error_count"] >= 1

        list_resp = await client.get("/api/v1/employees", headers=headers)
        assert any(e["employee_code"] == good_code for e in list_resp.json())


@pytest.mark.asyncio
async def test_bulk_upload_create_login_provisions_portal() -> None:
    transport = ASGITransport(app=app)
    async with httpx.AsyncClient(transport=transport, base_url="http://test") as client:
        headers = await _admin_headers(client)
        ids = await _tenant_ids(client, headers)
        ids["branch_id"]

        import uuid as _uuid
        code = f"EMP-LG{_uuid.uuid4().hex[:6].upper()}"
        email = f"{code.lower()}@northmill.example"
        rows = [
            ["employee_code", "full_name", "branch_name", "date_of_joining", "create_login", "email", "password"],
            [code, "Login Worker", "Main Gate", "2026-01-01", "TRUE", email, ""],
        ]
        csv_text = _csv_text(rows)

        boundary = "----WebKitFormBoundarybulk"
        parts = [
            f"--{boundary}",
            'Content-Disposition: form-data; name="file"; filename="login.csv"',
            "Content-Type: text/csv",
            "",
            csv_text,
            f"--{boundary}--",
            "",
        ]
        body = "\r\n".join(parts)
        resp = await client.post(
            "/api/v1/employees/bulk-upload?dry_run=false&mode=atomic",
            headers={**headers, "Content-Type": f"multipart/form-data; boundary={boundary}"},
            content=body,
        )
        assert resp.status_code == 200, resp.text
        data = resp.json()
        assert data["created_count"] == 1
        assert data["error_count"] == 0
        assert len(data["created_credentials"]) == 1
        cred = data["created_credentials"][0]
        assert cred["employee_code"] == code
        assert cred["email"] == email
        assert cred["must_change_password"] is True
        assert cred["password"]  # temp password generated

        # Verify the employee now has a linked login
        list_resp = await client.get("/api/v1/employees", headers=headers)
        created = next(e for e in list_resp.json() if e["employee_code"] == code)
        assert created["user_id"] is not None


@pytest.mark.asyncio
async def test_bulk_upload_duplicate_employee_code_in_file() -> None:
    transport = ASGITransport(app=app)
    async with httpx.AsyncClient(transport=transport, base_url="http://test") as client:
        headers = await _admin_headers(client)

        rows = [
            ["employee_code", "full_name", "branch_name", "date_of_joining"],
            ["EMP-DUP1", "First", "Main Gate", "2026-01-01"],
            ["EMP-DUP1", "Second", "Main Gate", "2026-01-01"],
        ]
        csv_text = _csv_text(rows)

        boundary = "----WebKitFormBoundarybulk"
        parts = [
            f"--{boundary}",
            'Content-Disposition: form-data; name="file"; filename="dup.csv"',
            "Content-Type: text/csv",
            "",
            csv_text,
            f"--{boundary}--",
            "",
        ]
        body = "\r\n".join(parts)
        resp = await client.post(
            "/api/v1/employees/bulk-upload?dry_run=true",
            headers={**headers, "Content-Type": f"multipart/form-data; boundary={boundary}"},
            content=body,
        )
        assert resp.status_code == 200, resp.text
        data = resp.json()
        assert data["error_count"] >= 1
        assert any("Duplicate employee code" in err["message"] for err in data["errors"])


@pytest.mark.asyncio
async def test_bulk_upload_duplicate_email_in_file() -> None:
    transport = ASGITransport(app=app)
    async with httpx.AsyncClient(transport=transport, base_url="http://test") as client:
        headers = await _admin_headers(client)
        await _tenant_ids(client, headers)

        shared_email = "shared.duplicate@example.com"
        rows = [
            ["employee_code", "full_name", "branch_name", "date_of_joining", "create_login", "email"],
            ["EMP-EM1", "Email One", "Main Gate", "2026-01-01", "TRUE", shared_email],
            ["EMP-EM2", "Email Two", "Main Gate", "2026-01-01", "TRUE", shared_email],
        ]
        csv_text = _csv_text(rows)

        boundary = "----WebKitFormBoundarybulk"
        parts = [
            f"--{boundary}",
            'Content-Disposition: form-data; name="file"; filename="dupemail.csv"',
            "Content-Type: text/csv",
            "",
            csv_text,
            f"--{boundary}--",
            "",
        ]
        body = "\r\n".join(parts)
        resp = await client.post(
            "/api/v1/employees/bulk-upload?dry_run=true",
            headers={**headers, "Content-Type": f"multipart/form-data; boundary={boundary}"},
            content=body,
        )
        assert resp.status_code == 200, resp.text
        data = resp.json()
        assert data["error_count"] >= 1
        assert any("Duplicate email" in err["message"] for err in data["errors"])


@pytest.mark.asyncio
async def test_bulk_upload_unknown_branch_auto_created() -> None:
    """An unknown branch name is auto-created (dry_run=false) and the employee is created."""
    transport = ASGITransport(app=app)
    async with httpx.AsyncClient(transport=transport, base_url="http://test") as client:
        headers = await _admin_headers(client)
        await _tenant_ids(client, headers)

        import uuid as _uuid

        code = f"EMP-NB{_uuid.uuid4().hex[:6].upper()}"
        branch_name = f"Brand New Branch {_uuid.uuid4().hex[:4]}"
        resp = await _bulk_upload(
            client,
            headers,
            [
                ["employee_code", "full_name", "branch_name", "date_of_joining"],
                [code, "New Branch Worker", branch_name, "2026-01-01"],
            ],
            dry_run=False,
            mode="partial",
        )
        assert resp.status_code == 200, resp.text
        data = resp.json()
        assert data["dry_run"] is False
        assert data["error_count"] == 0, data["errors"]
        assert data["created_count"] == 1

        list_resp = await client.get("/api/v1/employees", headers=headers)
        assert any(e["employee_code"] == code for e in list_resp.json())
        created = next(e for e in list_resp.json() if e["employee_code"] == code)
        # The auto-created branch should now be addressable by name.
        assert created["branch_id"] is not None


@pytest.mark.asyncio
async def test_bulk_upload_max_rows_rejected() -> None:
    transport = ASGITransport(app=app)
    async with httpx.AsyncClient(transport=transport, base_url="http://test") as client:
        headers = await _admin_headers(client)

        # Build 1001 data rows
        rows = [["employee_code", "full_name", "branch_name", "date_of_joining"]]
        for i in range(1001):
            rows.append([f"EMP-MR{i:04d}", f"Worker {i}", "Main Gate", "2026-01-01"])
        csv_text = _csv_text(rows)

        boundary = "----WebKitFormBoundarybulk"
        parts = [
            f"--{boundary}",
            'Content-Disposition: form-data; name="file"; filename="maxrows.csv"',
            "Content-Type: text/csv",
            "",
            csv_text,
            f"--{boundary}--",
            "",
        ]
        body = "\r\n".join(parts)
        resp = await client.post(
            "/api/v1/employees/bulk-upload?dry_run=true",
            headers={**headers, "Content-Type": f"multipart/form-data; boundary={boundary}"},
            content=body,
        )
        assert resp.status_code == 400, resp.text


def _multipart_csv(csv_text: str, filename: str = "upload.csv") -> tuple[dict[str, str], bytes]:
    boundary = "----WebKitFormBoundarybulk"
    parts = [
        f"--{boundary}",
        f'Content-Disposition: form-data; name="file"; filename="{filename}"',
        "Content-Type: text/csv",
        "",
        csv_text,
        f"--{boundary}--",
        "",
    ]
    body = "\r\n".join(parts)
    content_type = f"multipart/form-data; boundary={boundary}"
    return {"Content-Type": content_type}, body.encode("utf-8")


async def _bulk_upload(
    client: httpx.AsyncClient,
    headers: dict[str, str],
    rows: list[list[str]],
    dry_run: bool = True,
    mode: str = "atomic",
    filename: str = "upload.csv",
) -> httpx.Response:
    buffer = io.StringIO()
    for row in rows:
        buffer.write(",".join(row))
        buffer.write("\n")
    extra_headers, body = _multipart_csv(buffer.getvalue(), filename)
    return await client.post(
        f"/api/v1/employees/bulk-upload?dry_run={'true' if dry_run else 'false'}&mode={mode}",
        headers={**headers, **extra_headers},
        content=body,
    )


@pytest.mark.asyncio
async def test_bulk_upload_dry_run_missing_org_is_not_an_error() -> None:
    """Missing branch/department/designation must not fail a row in dry-run."""
    transport = ASGITransport(app=app)
    async with httpx.AsyncClient(transport=transport, base_url="http://test") as client:
        headers = await _admin_headers(client)
        await _tenant_ids(client, headers)

        import uuid as _uuid

        code = f"EMP-NO{_uuid.uuid4().hex[:6].upper()}"
        resp = await _bulk_upload(
            client,
            headers,
            [
                ["employee_code", "full_name", "branch_name", "date_of_joining", "department_name", "designation_name"],
                [code, "No Org Worker", "Nonexistent Branch", "2026-01-01", "Nonexistent Dept", "Nonexistent Desig"],
            ],
            dry_run=True,
        )
        assert resp.status_code == 200, resp.text
        data = resp.json()
        assert data["dry_run"] is True
        assert data["error_count"] == 0, data["errors"]
        assert data["created_count"] == 0
        assert data["valid_count"] == 1
        assert len(data["preview_rows"]) == 1
        assert data["preview_rows"][0]["status"] == "VALID"

        list_resp = await client.get("/api/v1/employees", headers=headers)
        codes = [e["employee_code"] for e in list_resp.json()]
        assert code not in codes


@pytest.mark.asyncio
async def test_bulk_upload_auto_create_orgs_and_reuse() -> None:
    """Missing branch/department/designation are auto-created and reused across rows in one file."""
    transport = ASGITransport(app=app)
    async with httpx.AsyncClient(transport=transport, base_url="http://test") as client:
        headers = await _admin_headers(client)
        await _tenant_ids(client, headers)

        import uuid as _uuid

        code1 = f"EMP-AC1{_uuid.uuid4().hex[:6].upper()}"
        code2 = f"EMP-AC2{_uuid.uuid4().hex[:6].upper()}"
        branch_name = f"New Branch {_uuid.uuid4().hex[:4]}"
        dept_name = f"New Dept {_uuid.uuid4().hex[:4]}"
        desig_name = f"New Desig {_uuid.uuid4().hex[:4]}"
        resp = await _bulk_upload(
            client,
            headers,
            [
                [
                    "employee_code",
                    "full_name",
                    "branch_name",
                    "date_of_joining",
                    "department_name",
                    "designation_name",
                    "create_login",
                    "email",
                    "password",
                ],
                [code1, "Org Worker One", branch_name, "2026-01-01", dept_name, desig_name, "TRUE", f"{code1.lower()}@example.com", ""],
                [code2, "Org Worker Two", branch_name, "2026-01-01", dept_name, desig_name, "FALSE", "", ""],
            ],
            dry_run=False,
            mode="partial",
        )
        assert resp.status_code == 200, resp.text
        data = resp.json()
        assert data["dry_run"] is False
        assert data["error_count"] == 0, data["errors"]
        assert data["created_count"] == 2, data["errors"]
        assert len(data["created_credentials"]) == 1

        # Both employees exist and share the same auto-created branch/department.
        list_resp = await client.get("/api/v1/employees", headers=headers)
        employees = list_resp.json()
        emp1 = next(e for e in employees if e["employee_code"] == code1)
        emp2 = next(e for e in employees if e["employee_code"] == code2)
        assert emp1["branch_id"] == emp2["branch_id"]
        assert emp1["department_id"] == emp2["department_id"]
        assert emp1["department_id"] is not None
        assert emp1["user_id"] is not None  # login created for row 1
        assert emp2["user_id"] is None  # no login requested for row 2


@pytest.mark.asyncio
async def test_bulk_upload_org_dependency_validation() -> None:
    """department_name requires branch_name; designation_name requires department_name."""
    transport = ASGITransport(app=app)
    async with httpx.AsyncClient(transport=transport, base_url="http://test") as client:
        headers = await _admin_headers(client)
        await _tenant_ids(client, headers)

        import uuid as _uuid

        code = f"EMP-DEP{_uuid.uuid4().hex[:6].upper()}"
        # department_name without branch_name -> error (date_of_joining valid)
        resp = await _bulk_upload(
            client,
            headers,
            [
                ["employee_code", "full_name", "branch_name", "date_of_joining", "department_name"],
                [code, "Dep Worker", "", "2026-01-01", "Some Dept"],
            ],
            dry_run=True,
        )
        assert resp.status_code == 200, resp.text
        data = resp.json()
        assert data["error_count"] >= 1, data["errors"]
        assert any("department_name requires" in err["message"] for err in data["errors"])

        # designation_name without department_name -> error
        code2 = f"EMP-DES{_uuid.uuid4().hex[:6].upper()}"
        resp = await _bulk_upload(
            client,
            headers,
            [
                ["employee_code", "full_name", "branch_name", "date_of_joining", "department_name", "designation_name"],
                [code2, "Desig Worker", "Main Gate", "2026-01-01", "", "Some Desig"],
            ],
            dry_run=True,
        )
        assert resp.status_code == 200, resp.text
        data = resp.json()
        assert data["error_count"] >= 1, data["errors"]
        assert any("designation_name requires" in err["message"] for err in data["errors"])

