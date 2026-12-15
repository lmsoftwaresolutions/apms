"""Muster export leaves the HTTP request before the file is built. No database."""

from types import SimpleNamespace
from uuid import uuid4

from app.modules.muster.export.queue import build_muster_export, muster_request_key
from app.modules.muster.router import export_muster_endpoint
from app.workers.muster_export_jobs import dispatch_muster_export, enqueue_muster_export


def test_muster_request_key_includes_the_filters():
    department_id = uuid4()
    branch_id = uuid4()
    key = muster_request_key(2026, 11, "csv", "standard", department_id, branch_id)
    assert key == f"muster:2026:11:csv:standard:{branch_id}:{department_id}"
    assert muster_request_key(2026, 11, "csv", "standard", None, None) == "muster:2026:11:csv:standard::"


async def test_ready_export_is_not_rebuilt():
    job = SimpleNamespace(status="ready", content=b"already-built")

    class _Session:
        async def get(self, _model, _job_id, **_kwargs):
            return job

        def begin_nested(self):
            raise AssertionError("a ready export was built again")

    assert await build_muster_export(_Session(), uuid4()) == "ready"  # type: ignore[arg-type]


def test_enqueue_muster_export_swallows_a_broker_outage(monkeypatch):
    def send_task(_name: str, args: list[object] | None = None, **_kwargs: object) -> None:
        del args
        raise ConnectionError("redis down")

    monkeypatch.setattr("app.workers.celery_app.celery_app.send_task", send_task)
    assert enqueue_muster_export(str(uuid4())) is False


async def test_dispatch_builds_the_file_when_the_broker_refuses(monkeypatch):
    seen: list[str] = []

    def refuse(_job_id: str) -> bool:
        return False

    async def build(job_id: str) -> str:
        seen.append(job_id)
        return "ready"

    monkeypatch.setattr("app.workers.muster_export_jobs.enqueue_muster_export", refuse)
    monkeypatch.setattr("app.workers.muster_export_jobs.run_muster_export", build)
    assert await dispatch_muster_export("job-1") == "ready"
    assert seen == ["job-1"]


async def test_export_endpoint_returns_the_queued_job(monkeypatch):
    job_id = uuid4()

    async def fake_queue(*_args, **_kwargs):
        return SimpleNamespace(
            id=job_id,
            status="queued",
            filename="muster_roll_2026_11_standard.xlsx",
            error_detail=None,
        )

    monkeypatch.setattr("app.modules.muster.router.queue_muster_export", fake_queue)
    result = await export_muster_endpoint(
        session=object(),  # type: ignore[arg-type]
        current=SimpleNamespace(tenant_id=uuid4()),  # type: ignore[arg-type]
        year=2026,
        month=11,
        format="xlsx",
        department_id=None,
        branch_id=None,
        template="standard",
    )
    assert result.job_id == job_id
    assert result.status == "queued"
    assert result.filename == "muster_roll_2026_11_standard.xlsx"
