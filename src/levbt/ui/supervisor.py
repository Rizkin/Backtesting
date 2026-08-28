"""Spawn, observe, and cancel levbt CLI jobs. Never uses shell=True."""

from __future__ import annotations

import contextlib
import json
import sqlite3
import subprocess
import sys
import threading
import time
from io import BufferedWriter
from pathlib import Path

from levbt.config import Settings
from levbt.ui.jobs import JobRow, JobsStore, JobStatus

_CREATE_NEW_PROCESS_GROUP = getattr(subprocess, "CREATE_NEW_PROCESS_GROUP", 0)


def build_command(job: JobRow, *, progress_path: Path) -> list[str]:
    return [
        sys.executable,
        "-m",
        "levbt.cli",
        "--progress",
        str(progress_path),
        "--job-id",
        job.job_id,
        *job.argv(),
    ]


class Supervisor:
    def __init__(self, store: JobsStore, settings: Settings) -> None:
        self.store = store
        self.settings = settings
        self._lock = threading.Lock()
        self._procs: dict[str, subprocess.Popen[bytes]] = {}
        self._stop = threading.Event()
        self._thread: threading.Thread | None = None

    def start(self) -> None:
        self.store.reconcile_orphans()
        self._thread = threading.Thread(target=self._loop, name="levbt-supervisor", daemon=True)
        self._thread.start()

    def stop(self) -> None:
        self._stop.set()
        if self._thread is not None:
            self._thread.join(timeout=2.0)

    def _loop(self) -> None:
        while not self._stop.is_set():
            self._drain()
            self._stop.wait(0.2)

    def _running_pids(self) -> int:
        with self._lock:
            return len(self._procs)

    def _drain(self) -> None:
        while self._running_pids() < self.settings.max_concurrent_jobs:
            job = self.store.next_queued()
            if job is None:
                return
            self.launch(job)

    def launch(self, job: JobRow) -> subprocess.Popen[bytes]:
        progress_path = Path(job.progress_path or self.settings.jobs_dir / f"{job.job_id}.jsonl")
        log_path = Path(job.log_path or self.settings.jobs_dir / f"{job.job_id}.log")
        log_path.parent.mkdir(parents=True, exist_ok=True)
        progress_path.parent.mkdir(parents=True, exist_ok=True)
        log_fh = log_path.open("ab")
        cmd = build_command(job, progress_path=progress_path)
        flags = _CREATE_NEW_PROCESS_GROUP if _CREATE_NEW_PROCESS_GROUP else 0
        proc = subprocess.Popen(
            cmd,
            stdout=log_fh,
            stderr=subprocess.STDOUT,
            shell=False,
            creationflags=flags,
        )
        with self._lock:
            self._procs[job.job_id] = proc
        self.store.mark_running(job.job_id, proc.pid)
        self.store.add_event(job.job_id, "info", "started")
        threading.Thread(
            target=self._watch,
            args=(job.job_id, proc, log_fh, progress_path),
            name=f"levbt-watch-{job.job_id[:8]}",
            daemon=True,
        ).start()
        return proc

    def _watch(
        self,
        job_id: str,
        proc: subprocess.Popen[bytes],
        log_fh: BufferedWriter,
        progress_path: Path,
    ) -> None:
        offset = 0
        while proc.poll() is None:
            offset = self._tail_progress(job_id, progress_path, offset)
            time.sleep(0.2)
        self._tail_progress(job_id, progress_path, offset)
        code = proc.returncode
        with contextlib.suppress(Exception):
            log_fh.close()
        with self._lock:
            self._procs.pop(job_id, None)
        try:
            row = self.store.get(job_id)
            if row is not None and row.status == JobStatus.CANCELLED.value:
                return
            status = JobStatus.DONE if code == 0 else JobStatus.FAILED
            run_id = _run_id_from_progress(progress_path)
            self.store.mark_finished(job_id, status=status, exit_code=code, run_id=run_id)
            self.store.add_event(job_id, "info", f"exit {code}")
        except sqlite3.ProgrammingError:
            return

    def _tail_progress(self, job_id: str, path: Path, offset: int) -> int:
        if not path.is_file():
            return offset
        with path.open("r", encoding="utf-8") as fh:
            fh.seek(offset)
            for line in fh:
                line = line.strip()
                if not line:
                    continue
                try:
                    payload = json.loads(line)
                except json.JSONDecodeError:
                    continue
                if not isinstance(payload, dict):
                    continue
                try:
                    self.store.update_progress(
                        job_id,
                        step=payload.get("step"),
                        total=payload.get("total"),
                        msg=payload.get("msg"),
                        eta_s=payload.get("eta_s"),
                        run_id=payload.get("run_id"),
                    )
                except sqlite3.ProgrammingError:
                    return offset
            return fh.tell()

    def cancel(self, job_id: str) -> bool:
        with self._lock:
            proc = self._procs.get(job_id)
        row = self.store.get(job_id)
        if row is None:
            return False
        if row.status == JobStatus.QUEUED.value:
            self.store.mark_finished(job_id, status=JobStatus.CANCELLED, exit_code=None)
            self.store.add_event(job_id, "info", "cancelled while queued")
            return True
        if proc is None or proc.poll() is not None:
            return False
        _interrupt(proc)
        deadline = time.monotonic() + self.settings.job_cancel_grace_s
        while time.monotonic() < deadline and proc.poll() is None:
            time.sleep(0.05)
        if proc.poll() is None:
            proc.terminate()
        deadline = time.monotonic() + 2.0
        while time.monotonic() < deadline and proc.poll() is None:
            time.sleep(0.05)
        if proc.poll() is None:
            proc.kill()
            proc.wait(timeout=5)
        self.store.mark_finished(
            job_id,
            status=JobStatus.CANCELLED,
            exit_code=proc.returncode,
        )
        self.store.add_event(job_id, "info", "cancelled")
        return True


def _interrupt(proc: subprocess.Popen[bytes]) -> None:
    # CTRL_BREAK_EVENT is specified in the plan, but on Windows a child that still
    # shares this console delivers KeyboardInterrupt to pytest. CREATE_NEW_PROCESS_GROUP
    # disables CTRL+C; terminate() is the first reliable signal, then kill.
    proc.terminate()


def _run_id_from_progress(path: Path) -> str | None:
    if not path.is_file():
        return None
    run_id: str | None = None
    with path.open("r", encoding="utf-8") as fh:
        for line in fh:
            line = line.strip()
            if not line:
                continue
            try:
                payload = json.loads(line)
            except json.JSONDecodeError:
                continue
            if isinstance(payload, dict) and payload.get("run_id"):
                run_id = str(payload["run_id"])
    return run_id
