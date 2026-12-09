"""The cutoff schedule stays a thin call into the existing tenant runner."""

from app.workers.celery_app import CUTOFF_EVERY_SECONDS, celery_app, run_scheduled_cutoff


def test_cutoff_is_scheduled_every_fifteen_minutes() -> None:
    entry = celery_app.conf.beat_schedule["attendance-cutoff"]
    assert entry["task"] == "attendance.run_cutoff"
    assert float(entry["schedule"]) == CUTOFF_EVERY_SECONDS == 900.0
    assert "attendance.run_cutoff" in celery_app.tasks


def test_scheduled_cutoff_calls_the_tenant_runner(monkeypatch) -> None:
    calls: list[object] = []

    async def fake_run(now=None):
        calls.append(now)
        return {"tenants": 1, "evaluated": 0, "failed": 0}

    async def fake_close() -> None:
        return None

    monkeypatch.setattr("app.workers.attendance_cutoff.run_cutoff_all_tenants", fake_run)
    monkeypatch.setattr("app.workers.celery_app.close_worker_engines", fake_close)

    first = run_scheduled_cutoff()
    second = run_scheduled_cutoff()

    assert first == second == {"tenants": 1, "evaluated": 0, "failed": 0}
    assert calls == [None, None]
