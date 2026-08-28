"""SQLite job telemetry. Ephemeral — deleting this DB loses no backtest results."""

from __future__ import annotations

import json
import os
import sqlite3
import time
import uuid
from dataclasses import dataclass
from enum import StrEnum
from pathlib import Path
from typing import Any


class JobStatus(StrEnum):
    QUEUED = "QUEUED"
    RUNNING = "RUNNING"
    DONE = "DONE"
    FAILED = "FAILED"
    CANCELLED = "CANCELLED"


def _now() -> float:
    return time.time()


def connect(db_path: Path) -> sqlite3.Connection:
    db_path.parent.mkdir(parents=True, exist_ok=True)
    con = sqlite3.connect(str(db_path), timeout=30.0, check_same_thread=False)
    con.row_factory = sqlite3.Row
    con.execute("PRAGMA journal_mode=WAL")
    con.execute("PRAGMA busy_timeout=5000")
    con.execute("PRAGMA synchronous=NORMAL")
    return con


def migrate(con: sqlite3.Connection) -> None:
    con.executescript(
        """
        CREATE TABLE IF NOT EXISTS jobs (
            job_id TEXT PRIMARY KEY,
            verb TEXT NOT NULL,
            args_json TEXT NOT NULL,
            argv_json TEXT NOT NULL,
            status TEXT NOT NULL,
            pid INTEGER,
            created REAL NOT NULL,
            started REAL,
            finished REAL,
            exit_code INTEGER,
            run_id TEXT,
            progress_path TEXT,
            log_path TEXT,
            last_step INTEGER,
            last_total INTEGER,
            last_msg TEXT,
            eta_s REAL
        );
        CREATE TABLE IF NOT EXISTS job_events (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            job_id TEXT NOT NULL,
            ts REAL NOT NULL,
            level TEXT NOT NULL,
            msg TEXT NOT NULL
        );
        CREATE INDEX IF NOT EXISTS job_events_job_id ON job_events(job_id);
        """
    )
    con.commit()


@dataclass(frozen=True, slots=True)
class JobRow:
    job_id: str
    verb: str
    args_json: str
    argv_json: str
    status: str
    pid: int | None
    created: float
    started: float | None
    finished: float | None
    exit_code: int | None
    run_id: str | None
    progress_path: str | None
    log_path: str | None
    last_step: int | None
    last_total: int | None
    last_msg: str | None
    eta_s: float | None

    @classmethod
    def from_row(cls, row: sqlite3.Row) -> JobRow:
        return cls(
            job_id=row["job_id"],
            verb=row["verb"],
            args_json=row["args_json"],
            argv_json=row["argv_json"],
            status=row["status"],
            pid=row["pid"],
            created=row["created"],
            started=row["started"],
            finished=row["finished"],
            exit_code=row["exit_code"],
            run_id=row["run_id"],
            progress_path=row["progress_path"],
            log_path=row["log_path"],
            last_step=row["last_step"],
            last_total=row["last_total"],
            last_msg=row["last_msg"],
            eta_s=row["eta_s"],
        )

    def argv(self) -> list[str]:
        raw: list[Any] = json.loads(self.argv_json)
        return [str(item) for item in raw]


def _pid_alive(pid: int | None) -> bool:
    if pid is None or pid <= 0:
        return False
    if os.name == "nt":
        import ctypes

        # os.kill(pid, 0) on Windows is not a no-op existence check in all
        # builds and has interrupted later native calls (DuckDB) in this suite.
        synch = 0x00100000
        handle = ctypes.windll.kernel32.OpenProcess(synch, False, int(pid))
        if handle:
            ctypes.windll.kernel32.CloseHandle(handle)
            return True
        return False
    try:
        os.kill(pid, 0)
    except OSError:
        return False
    else:
        return True


class JobsStore:
    def __init__(self, db_path: Path) -> None:
        self.db_path = db_path
        self._con = connect(db_path)
        migrate(self._con)

    def close(self) -> None:
        self._con.close()

    def insert(
        self,
        *,
        verb: str,
        args: dict[str, Any],
        argv: list[str],
        progress_path: Path,
        log_path: Path,
        job_id: str | None = None,
    ) -> JobRow:
        jid = job_id or str(uuid.uuid4())
        self._con.execute(
            """
            INSERT INTO jobs (
                job_id, verb, args_json, argv_json, status, pid, created,
                started, finished, exit_code, run_id, progress_path, log_path,
                last_step, last_total, last_msg, eta_s
            ) VALUES (?, ?, ?, ?, ?, NULL, ?, NULL, NULL, NULL, NULL, ?, ?,
                      NULL, NULL, NULL, NULL)
            """,
            (
                jid,
                verb,
                json.dumps(args, separators=(",", ":")),
                json.dumps(argv, separators=(",", ":")),
                JobStatus.QUEUED.value,
                _now(),
                str(progress_path),
                str(log_path),
            ),
        )
        self._con.commit()
        row = self.get(jid)
        assert row is not None
        return row

    def get(self, job_id: str) -> JobRow | None:
        cur = self._con.execute("SELECT * FROM jobs WHERE job_id = ?", (job_id,))
        row = cur.fetchone()
        return JobRow.from_row(row) if row is not None else None

    def list_jobs(self, *, limit: int = 100) -> list[JobRow]:
        cur = self._con.execute(
            "SELECT * FROM jobs ORDER BY created DESC LIMIT ?",
            (limit,),
        )
        return [JobRow.from_row(r) for r in cur.fetchall()]

    def mark_running(self, job_id: str, pid: int) -> None:
        self._con.execute(
            "UPDATE jobs SET status = ?, pid = ?, started = ? WHERE job_id = ?",
            (JobStatus.RUNNING.value, pid, _now(), job_id),
        )
        self._con.commit()

    def mark_finished(
        self,
        job_id: str,
        *,
        status: JobStatus,
        exit_code: int | None,
        run_id: str | None = None,
    ) -> None:
        self._con.execute(
            """
            UPDATE jobs SET status = ?, exit_code = ?, finished = ?, run_id = COALESCE(?, run_id)
            WHERE job_id = ?
            """,
            (status.value, exit_code, _now(), run_id, job_id),
        )
        self._con.commit()

    def update_progress(
        self,
        job_id: str,
        *,
        step: int | None,
        total: int | None,
        msg: str | None,
        eta_s: float | None,
        run_id: str | None = None,
    ) -> None:
        self._con.execute(
            """
            UPDATE jobs SET last_step = ?, last_total = ?, last_msg = ?, eta_s = ?,
                run_id = COALESCE(?, run_id)
            WHERE job_id = ?
            """,
            (step, total, msg, eta_s, run_id, job_id),
        )
        self._con.commit()

    def add_event(self, job_id: str, level: str, msg: str) -> None:
        self._con.execute(
            "INSERT INTO job_events (job_id, ts, level, msg) VALUES (?, ?, ?, ?)",
            (job_id, _now(), level, msg),
        )
        self._con.commit()

    def events(self, job_id: str) -> list[sqlite3.Row]:
        cur = self._con.execute(
            "SELECT * FROM job_events WHERE job_id = ? ORDER BY ts ASC",
            (job_id,),
        )
        return list(cur.fetchall())

    def running_count(self) -> int:
        cur = self._con.execute(
            "SELECT COUNT(*) FROM jobs WHERE status IN (?, ?)",
            (JobStatus.QUEUED.value, JobStatus.RUNNING.value),
        )
        return int(cur.fetchone()[0])

    def next_queued(self) -> JobRow | None:
        cur = self._con.execute(
            "SELECT * FROM jobs WHERE status = ? ORDER BY created ASC LIMIT 1",
            (JobStatus.QUEUED.value,),
        )
        row = cur.fetchone()
        return JobRow.from_row(row) if row is not None else None

    def reconcile_orphans(self) -> list[str]:
        """RUNNING rows whose pid is dead become FAILED with reason orphaned."""
        cur = self._con.execute(
            "SELECT * FROM jobs WHERE status = ?",
            (JobStatus.RUNNING.value,),
        )
        orphaned: list[str] = []
        for raw in cur.fetchall():
            row = JobRow.from_row(raw)
            if _pid_alive(row.pid):
                continue
            self.mark_finished(row.job_id, status=JobStatus.FAILED, exit_code=None)
            self.add_event(row.job_id, "error", "orphaned")
            orphaned.append(row.job_id)
        return orphaned
