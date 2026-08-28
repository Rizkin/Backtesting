"""UI-04 supervisor: launch, observe, cancel; no orphan pid."""

from __future__ import annotations

import time
from pathlib import Path

from levbt.config import Settings
from levbt.ui.jobs import JobsStore, JobStatus
from levbt.ui.supervisor import Supervisor


def _settings(tmp_path: Path) -> Settings:
    return Settings(
        _env_file=None,
        jobs_dir=tmp_path,
        job_cancel_grace_s=1.0,
        max_concurrent_jobs=1,
        data_dir=tmp_path / "data",
        results_db=tmp_path / "r.duckdb",
        reports_dir=tmp_path / "reports",
        strategies_dir=tmp_path / "strategies",
    )


def test_launch_observe_cancel(tmp_path: Path) -> None:
    settings = _settings(tmp_path)
    store = JobsStore(tmp_path / "jobs.db")
    supervisor = Supervisor(store, settings)
    job = store.insert(
        verb="debug-sleep",
        args={},
        argv=["debug-sleep", "--seconds", "20"],
        progress_path=tmp_path / "p.jsonl",
        log_path=tmp_path / "p.log",
    )
    proc = supervisor.launch(job)
    deadline = time.monotonic() + 5
    while time.monotonic() < deadline:
        row = store.get(job.job_id)
        assert row is not None
        if row.status == JobStatus.RUNNING.value:
            break
        time.sleep(0.05)
    assert store.get(job.job_id) is not None
    assert supervisor.cancel(job.job_id)
    deadline = time.monotonic() + 15
    while proc.poll() is None and time.monotonic() < deadline:
        time.sleep(0.05)
    still_running = proc.poll() is None
    if still_running:
        proc.kill()
        proc.wait(timeout=5)
    assert not still_running, "cancel left the child process running"
    final = store.get(job.job_id)
    assert final is not None
    assert final.status == JobStatus.CANCELLED.value
    store.close()


def test_dead_running_row_is_orphaned_not_done(tmp_path: Path) -> None:
    settings = _settings(tmp_path)
    store = JobsStore(tmp_path / "jobs.db")
    job = store.insert(
        verb="debug-sleep",
        args={},
        argv=["debug-sleep", "--seconds", "1"],
        progress_path=tmp_path / "p.jsonl",
        log_path=tmp_path / "p.log",
    )
    store.mark_running(job.job_id, pid=888_888_888)
    Supervisor(store, settings)
    store.reconcile_orphans()
    row = store.get(job.job_id)
    assert row is not None
    assert row.status != JobStatus.DONE.value
    assert row.status == JobStatus.FAILED.value
    store.close()
