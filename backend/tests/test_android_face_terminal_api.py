"""Face terminal gate against the seeded tenant (Q28, BR-BIO-02, CAP-06)."""

from datetime import UTC, datetime
import json
from uuid import uuid4

import httpx
import pytest
from httpx import ASGITransport
from sqlalchemy import select

from app.core.database import MigrateSession
from app.core.security import create_access_token, hash_password
from app.main import app
from app.models.branch import Branch
from app.models.employee import Employee
from app.models.iam import Role, Tenant, User, UserRole
from app.models.punch import PunchEvent, RawEnvelope


async def _rows(employee_id):
    async with MigrateSession() as session:
        punches = (
            await session.scalars(select(PunchEvent).where(PunchEvent.employee_id == employee_id))
        ).all()
        return [
            {"source": row.source, "status": row.status, "location_meta": dict(row.location_meta or {})}
            for row in punches
        ]


@pytest.mark.asyncio
async def test_face_terminal_switch_writes_one_punch_and_keeps_the_template_off_the_server():
    async with MigrateSession() as session:
        tenant = await session.scalar(select(Tenant).where(Tenant.subdomain == "northmill"))
        assert tenant is not None
        tenant_id = tenant.id
        tenant.android_face_terminal_enabled = False

        branch_id = uuid4()
        session.add(
            Branch(
                id=branch_id,
                tenant_id=tenant_id,
                name="Face terminal site",
                code=f"FACE_{uuid4().hex[:4].upper()}",
                registration_number="MH-FACE-001",
                geofence_latitude=18.5204,
                geofence_longitude=73.8567,
                geofence_radius_m=200,
                is_active=True,
                created_at=datetime.now(UTC),
            )
        )
        user_id = uuid4()
        session.add(
            User(
                id=user_id,
                tenant_id=tenant_id,
                email=f"face_{uuid4().hex[:6]}@northmill.example",
                full_name="Face Terminal Tester",
                hashed_password=hash_password("Password-123"),
                is_active=True,
                created_at=datetime.now(UTC),
            )
        )
        await session.flush()
        emp_id = uuid4()
        emp_code = f"FACE_{uuid4().hex[:4].upper()}"
        now = datetime.now(UTC)
        session.add(
            Employee(
                id=emp_id,
                tenant_id=tenant_id,
                user_id=user_id,
                employee_code=emp_code,
                full_name="Face Terminal Tester",
                date_of_joining=now.date(),
                branch_id=branch_id,
                is_active=True,
                created_at=now,
                updated_at=now,
            )
        )
        admin_role = await session.scalar(
            select(Role).where(Role.tenant_id == tenant_id, Role.code == "TENANT_ADMIN")
        )
        assert admin_role is not None
        session.add(UserRole(id=uuid4(), tenant_id=tenant_id, user_id=user_id, role_id=admin_role.id))
        await session.commit()

    headers = {"Authorization": f"Bearer {create_access_token(user_id, tenant_id)}"}
    inside = {"punch_direction": "IN", "latitude": 18.52055, "longitude": 73.85682, "accuracy_m": 8}
    transport = ASGITransport(app=app)
    try:
        async with httpx.AsyncClient(transport=transport, base_url="http://test") as client:
            refused = await client.post(
                "/api/v1/ess/face-punch",
                json={**inside, "match_outcome": "MATCHED"},
                headers=headers,
            )
            assert refused.status_code == 403, refused.text
            assert refused.json()["title"] == "Face terminal is off"
            assert await _rows(emp_id) == []

            enabled = await client.patch(
                "/api/v1/auth/tenant",
                json={"android_face_terminal_enabled": True},
                headers=headers,
            )
            assert enabled.status_code == 200, enabled.text
            assert enabled.json()["android_face_terminal_enabled"] is True

            leaked = await client.post(
                "/api/v1/ess/face-punch",
                json={**inside, "match_outcome": "MATCHED", "face_template": "secret-template"},
                headers=headers,
            )
            assert leaked.status_code == 422, leaked.text
            assert await _rows(emp_id) == []

            unmatched = await client.post(
                "/api/v1/ess/face-punch",
                json={**inside, "match_outcome": "UNMATCHED"},
                headers=headers,
            )
            assert unmatched.status_code == 422, unmatched.text
            assert unmatched.json()["title"] == "Face was not recognized"
            assert await _rows(emp_id) == []

            matched = await client.post(
                "/api/v1/ess/face-punch",
                json={**inside, "match_outcome": "MATCHED"},
                headers=headers,
            )
            assert matched.status_code == 200, matched.text
            body = matched.json()
            assert body["match_outcome"] == "MATCHED"
            assert body["ingest"]["active_punches"] == 1
            assert body["ingest"]["source"] == "ANDROID_FACE_GEO"

            bypass = await client.post(
                "/api/v1/punches/ingest",
                json={"source": "ANDROID_FACE_GEO", "raw_payload": {"face_template": "secret", "match_outcome": "MATCHED"}},
                headers=headers,
            )
            assert bypass.status_code == 422, bypass.text

            rows = await _rows(emp_id)
            assert len(rows) == 1
            assert rows[0]["source"] == "ANDROID_FACE_GEO"
            assert rows[0]["status"] == "ACTIVE"
            assert rows[0]["location_meta"]["match_outcome"] == "MATCHED"
            assert "face_template" not in rows[0]["location_meta"]

            async with MigrateSession() as session:
                envelopes = (
                    await session.scalars(
                        select(RawEnvelope).where(
                            RawEnvelope.tenant_id == tenant_id,
                            RawEnvelope.source == "ANDROID_FACE_GEO",
                        )
                    )
                ).all()
                stored_payloads = [
                    row.raw_payload
                    for row in envelopes
                    if (row.raw_payload or {}).get("employee_code") == emp_code
                ]
            assert len(stored_payloads) == 1
            stored = json.dumps(stored_payloads[0]).lower()
            assert "template" not in stored
            assert "image" not in stored

            disabled = await client.patch(
                "/api/v1/auth/tenant",
                json={"android_face_terminal_enabled": False},
                headers=headers,
            )
            assert disabled.status_code == 200, disabled.text
            again = await client.post(
                "/api/v1/ess/face-punch",
                json={**inside, "match_outcome": "MATCHED"},
                headers=headers,
            )
            assert again.status_code == 403, again.text
            assert len(await _rows(emp_id)) == 1

            geo = await client.post(
                "/api/v1/ess/mobile-punch",
                json=inside,
                headers=headers,
            )
            assert geo.status_code == 200, geo.text
            assert geo.json()["ingest"]["source"] == "MOBILE_GEO"
    finally:
        async with MigrateSession() as session:
            tenant = await session.get(Tenant, tenant_id)
            if tenant is not None:
                tenant.android_face_terminal_enabled = False
                await session.commit()
