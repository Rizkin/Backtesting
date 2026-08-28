"""UI-03 jobs store: concurrent writers and orphan reconciliation."""

from __future__ import annotations

import os
import threading
from pathlib import Path

from levbt.ui.jobs import JobsStore, JobStatus


def _writer(db: str, verb: str) -> None:
    store = JobsStore(Path(db))
    store.insert(
        verb=verb,
        args={},
        argv=[verb],
        progress_path=Path(db).parent / f"{verb}.jsonl",
        log_path=Path(db).parent / f"{verb}.log",
    )
    store.close()


def test_two_writers_concurrent(tmp_path: Path) -> None:
    db = tmp_path / "jobs.db"
    JobsStore(db).close()
    t1 = threading.Thread(target=_writer, args=(str(db), "a"))
    t2 = threading.Thread(target=_writer, args=(str(db), "b"))
    t1.start()
    t2.start()
    t1.join(timeout=10)
    t2.join(timeout=10)
    assert not t1.is_alive()
    assert not t2.is_alive()
    store = JobsStore(db)
    rows = store.list_jobs()
    store.close()
    assert len(rows) == 2


def test_orphan_reconciliation(tmp_path: Path) -> None:
    store = JobsStore(tmp_path / "jobs.db")
    row = store.insert(
        verb="backtest",
        args={},
        argv=["backtest"],
        progress_path=tmp_path / "p.jsonl",
        log_path=tmp_path / "p.log",
    )
    store.mark_running(row.job_id, pid=999_999_999)
    orphaned = store.reconcile_orphans()
    assert row.job_id in orphaned
    updated = store.get(row.job_id)
    assert updated is not None
    assert updated.status == JobStatus.FAILED.value
    events = store.events(row.job_id)
    assert any(e["msg"] == "orphaned" for e in events)
    store.close()


def test_live_pid_not_orphaned(tmp_path: Path) -> None:
    store = JobsStore(tmp_path / "jobs.db")
    row = store.insert(
        verb="backtest",
        args={},
        argv=["backtest"],
        progress_path=tmp_path / "p.jsonl",
        log_path=tmp_path / "p.log",
    )
    store.mark_running(row.job_id, pid=os.getpid())
    orphaned = store.reconcile_orphans()
    assert orphaned == []
    updated = store.get(row.job_id)
    assert updated is not None
    assert updated.status == JobStatus.RUNNING.value
    store.close()
