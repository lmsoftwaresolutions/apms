"""Muster export leaves the HTTP request before the file is built. No database."""

from datetime import UTC, datetime
from types import SimpleNamespace
from uuid import uuid4

import pytest
from sqlalchemy.dialects import postgresql

from app.core.errors import ProblemError
from app.modules.muster.export.queue import (
    PENDING_KEY,
    _reuse_or_requeue,
    build_muster_export,
    muster_inputs_changed_since,
    muster_request_key,
    should_rebuild_export,
)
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


async def test_dispatch_reports_a_broker_outage(monkeypatch):
    marked: list[str] = []

    def refuse(_job_id: str) -> bool:
        return False

    async def mark(job_id: str) -> None:
        marked.append(job_id)

    monkeypatch.setattr("app.workers.muster_export_jobs.enqueue_muster_export", refuse)
    monkeypatch.setattr("app.workers.muster_export_jobs.mark_export_queue_failed", mark)
    with pytest.raises(ProblemError) as caught:
        await dispatch_muster_export("job-1")
    assert caught.value.status == 503
    assert marked == ["job-1"]


def test_a_queued_export_is_not_rebuilt_while_it_is_in_flight():
    assert should_rebuild_export("queued", False, refresh=True, inputs_changed=True) is False


def test_a_ready_export_rebuilds_when_refresh_is_set_or_inputs_changed():
    assert should_rebuild_export("ready", True, refresh=False, inputs_changed=False) is False
    assert should_rebuild_export("ready", True, refresh=True, inputs_changed=False) is True
    assert should_rebuild_export("ready", True, refresh=False, inputs_changed=True) is True
    assert should_rebuild_export("failed", False, refresh=False, inputs_changed=False) is True


async def test_queued_export_is_not_enqueued_again():
    job = SimpleNamespace(status="queued", content=b"partial", error_detail=None, updated_at=None)

    class _Session:
        info: dict[str, object] = {}

    session = _Session()
    result = await _reuse_or_requeue(session, job, refresh=True)  # type: ignore[arg-type]
    assert result is job
    assert job.status == "queued"
    assert job.content == b"partial"
    assert PENDING_KEY not in session.info


async def test_refresh_clears_a_ready_export_and_queues_one_build():
    job_id = uuid4()
    job = SimpleNamespace(id=job_id, status="ready", content=b"old", error_detail=None, updated_at=None)

    class _Session:
        info: dict[str, object] = {}

    session = _Session()
    await _reuse_or_requeue(session, job, refresh=True)  # type: ignore[arg-type]
    assert job.status == "queued"
    assert job.content is None
    assert session.info[PENDING_KEY] == str(job_id)


async def test_muster_freshness_reads_holiday_updates():
    job = SimpleNamespace(
        tenant_id=uuid4(),
        calendar_year=2026,
        calendar_month=11,
        updated_at=datetime.now(UTC),
        department_id=None,
        branch_id=uuid4(),
    )

    class _Session:
        def __init__(self) -> None:
            self.statements: list[object] = []

        async def scalar(self, stmt: object) -> None:
            self.statements.append(stmt)
            return None

    session = _Session()
    assert await muster_inputs_changed_since(session, job) is False  # type: ignore[arg-type]
    compiled = " ".join(str(stmt.compile(dialect=postgresql.dialect())) for stmt in session.statements)  # type: ignore[attr-defined]
    assert "holidays.updated_at" in compiled
    assert "holidays.deleted_at" not in compiled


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
