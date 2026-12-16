"""An edge ATTLOG line posted to the real ingest API shows up as a punch and a terminal."""

from datetime import UTC, datetime

import httpx
import pytest
from httpx import ASGITransport

from app.main import app

LOGIN_EMAIL = "admin@northmill.example"
LOGIN_PASSWORD = "ChangeMe-Admin-1"


@pytest.mark.asyncio
async def test_edge_attlog_reaches_ingest_and_the_fleet() -> None:
    stamp = datetime.now(UTC).strftime("%Y-%m-%d %H:%M:%S")
    line = f"EMP001\t{stamp}\t0"
    transport = ASGITransport(app=app)
    async with httpx.AsyncClient(transport=transport, base_url="http://test") as client:
        login = await client.post(
            "/api/v1/auth/login",
            json={"email": LOGIN_EMAIL, "password": LOGIN_PASSWORD},
        )
        assert login.status_code == 200, login.text
        headers = {"Authorization": f"Bearer {login.json()['access_token']}"}

        posted = await client.post(
            "/api/v1/punches/ingest",
            headers=headers,
            json={
                "source": "ZKTECO",
                "device_identifier": "gate-1",
                "raw_payload": line,
            },
        )
        assert posted.status_code == 201, posted.text
        body = posted.json()
        assert body["total_received"] == 1

        fleet = await client.get("/api/v1/devices/fleet", headers=headers)
        assert fleet.status_code == 200, fleet.text
        row = next(item for item in fleet.json() if item["device_identifier"] == "gate-1")
        assert row["status"] == "ONLINE"
        assert row["last_punch_at"] is not None

        board = await client.get("/api/v1/attendance/live-board", headers=headers)
        assert board.status_code == 200, board.text
        counts = board.json()
        assert "absent_3_day_count" in counts
        assert "missing_count" in counts
