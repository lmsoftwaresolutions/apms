from uuid import uuid4

import httpx
import pytest
from httpx import ASGITransport

from app.main import app


@pytest.mark.asyncio
async def test_employee_portal_provisioning_dual_login_and_ess_scoping() -> None:
    transport = ASGITransport(app=app)
    async with httpx.AsyncClient(transport=transport, base_url="http://test") as client:
        # 1. Admin signs in
        admin_login = await client.post(
            "/api/v1/auth/login",
            json={"email": "admin@northmill.example", "password": "ChangeMe-Admin-1"},
        )
        assert admin_login.status_code == 200, admin_login.text
        admin_headers = {"Authorization": f"Bearer {admin_login.json()['access_token']}"}

        # 2. Pick a branch and create a new employee
        branches_resp = await client.get("/api/v1/branches", headers=admin_headers)
        assert branches_resp.status_code == 200
        branch_id = branches_resp.json()[0]["id"]

        emp_code = f"EMP-{uuid4().hex[:6].upper()}"
        worker_email = f"{emp_code.lower()}@northmill.example"
        create_resp = await client.post(
            "/api/v1/employees",
            headers={**admin_headers, "Idempotency-Key": str(uuid4())},
            json={
                "employee_code": emp_code,
                "full_name": "Portal Test Worker",
                "branch_id": branch_id,
                "date_of_joining": "2026-01-10",
                "biometric_consent": True,
            },
        )
        assert create_resp.status_code == 201, create_resp.text
        emp_id = create_resp.json()["id"]

        # 3. Provision portal login for employee
        temp_password = "TempPass-123"
        provision_resp = await client.post(
            f"/api/v1/employees/{emp_id}/portal-access",
            headers=admin_headers,
            json={
                "action": "CREATE",
                "email": worker_email,
                "password": temp_password,
                "must_change_password": True,
            },
        )
        assert provision_resp.status_code == 200, provision_resp.text
        provision_data = provision_resp.json()
        assert provision_data["has_login"] is True
        assert provision_data["email"] == worker_email
        assert "EMPLOYEE" in provision_data["roles"]
        assert provision_data["must_change_password"] is True

        # 4. Employee logs in via Company Code + Employee Code
        emp_login = await client.post(
            "/api/v1/auth/login/employee",
            json={
                "subdomain": "northmill",
                "employee_code": emp_code.lower(),
                "password": temp_password,
            },
        )
        assert emp_login.status_code == 200, emp_login.text
        assert emp_login.json()["must_change_password"] is True
        emp_headers = {"Authorization": f"Bearer {emp_login.json()['access_token']}"}

        # 5. Cross-tenant employee-code login fails closed
        wrong_tenant = await client.post(
            "/api/v1/auth/login/employee",
            json={
                "subdomain": "southmill",
                "employee_code": emp_code,
                "password": temp_password,
            },
        )
        assert wrong_tenant.status_code == 401

        # 6. /auth/me returns enriched employee_id, employee_code, roles, must_change_password
        me_resp = await client.get("/api/v1/auth/me", headers=emp_headers)
        assert me_resp.status_code == 200, me_resp.text
        me_data = me_resp.json()
        assert me_data["employee_id"] == emp_id
        assert me_data["employee_code"] == emp_code
        assert "EMPLOYEE" in me_data["roles"]
        assert me_data["must_change_password"] is True

        # 7. Employee changes password
        new_password = "WorkerStrong-456"
        pw_resp = await client.post(
            "/api/v1/auth/change-password",
            headers=emp_headers,
            json={"current_password": temp_password, "new_password": new_password},
        )
        assert pw_resp.status_code == 204, pw_resp.text

        # Re-login with email + new password
        relogin = await client.post(
            "/api/v1/auth/login",
            json={"email": worker_email, "password": new_password},
        )
        assert relogin.status_code == 200
        assert relogin.json()["must_change_password"] is False
        emp_headers = {"Authorization": f"Bearer {relogin.json()['access_token']}"}

        # 8. Employee accesses ESS endpoints (today, profile, holidays) and is blocked from admin endpoints
        today_resp = await client.get("/api/v1/ess/today", headers=emp_headers)
        assert today_resp.status_code == 200, today_resp.text
        assert today_resp.json()["employee_id"] == emp_id
        assert today_resp.json()["employee_code"] == emp_code

        profile_resp = await client.get("/api/v1/ess/profile", headers=emp_headers)
        assert profile_resp.status_code == 200, profile_resp.text
        assert profile_resp.json()["employee"]["id"] == emp_id
        assert len(profile_resp.json()["consent_events"]) >= 1

        holidays_resp = await client.get(
            "/api/v1/ess/holidays?start_date=2026-01-01&end_date=2026-12-31",
            headers=emp_headers,
        )
        assert holidays_resp.status_code == 200

        # Employee cannot access admin employee list or IAM roles
        assert (await client.get("/api/v1/employees", headers=emp_headers)).status_code == 403
        assert (await client.get("/api/v1/roles", headers=emp_headers)).status_code == 403

        # 9. Admin disables login -> employee cannot log in
        disable_resp = await client.post(
            f"/api/v1/employees/{emp_id}/portal-access",
            headers=admin_headers,
            json={"action": "DISABLE"},
        )
        assert disable_resp.status_code == 200
        assert disable_resp.json()["is_active"] is False

        disabled_login = await client.post(
            "/api/v1/auth/login/employee",
            json={"subdomain": "northmill", "employee_code": emp_code, "password": new_password},
        )
        assert disabled_login.status_code == 401

