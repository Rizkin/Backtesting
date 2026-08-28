"""JSONL progress heartbeats written by CLI verbs, tailed by the UI supervisor.

This module is core-side. It must not import levbt.ui.
"""

from __future__ import annotations

import json
import time
from dataclasses import dataclass
from pathlib import Path
from typing import IO, Any


@dataclass
class Progress:
    job_id: str
    path: Path | None
    _fh: IO[str] | None = None
    _last_emit_monotonic: float = 0.0
    _pending: dict[str, Any] | None = None

    def _open(self) -> IO[str] | None:
        if self.path is None:
            return None
        if self._fh is None:
            self.path.parent.mkdir(parents=True, exist_ok=True)
            self._fh = self.path.open("a", encoding="utf-8")
        return self._fh

    def emit(
        self,
        *,
        stage: str,
        step: int | None = None,
        total: int | None = None,
        eta_s: float | None = None,
        msg: str = "",
        run_id: str | None = None,
    ) -> None:
        payload: dict[str, Any] = {
            "ts": time.time(),
            "stage": stage,
            "step": step,
            "total": total,
            "eta_s": eta_s,
            "msg": msg,
            "run_id": run_id,
            "job_id": self.job_id,
        }
        now = time.monotonic()
        if now - self._last_emit_monotonic < 1.0 and stage not in {"done", "failed"}:
            self._pending = payload
            return
        self._flush_line(payload)
        self._last_emit_monotonic = now
        self._pending = None

    def done(self, run_id: str | None = None) -> None:
        if self._pending is not None:
            self._flush_line(self._pending)
            self._pending = None
        self._flush_line(
            {
                "ts": time.time(),
                "stage": "done",
                "step": None,
                "total": None,
                "eta_s": 0.0,
                "msg": "done",
                "run_id": run_id,
                "job_id": self.job_id,
            }
        )
        self.close()

    def failed(self, error: str, run_id: str | None = None) -> None:
        if self._pending is not None:
            self._flush_line(self._pending)
            self._pending = None
        self._flush_line(
            {
                "ts": time.time(),
                "stage": "failed",
                "step": None,
                "total": None,
                "eta_s": None,
                "msg": error,
                "run_id": run_id,
                "error": error,
                "job_id": self.job_id,
            }
        )
        self.close()

    def _flush_line(self, payload: dict[str, Any]) -> None:
        fh = self._open()
        if fh is None:
            return
        fh.write(json.dumps(payload, separators=(",", ":")) + "\n")
        fh.flush()

    def close(self) -> None:
        if self._fh is not None:
            self._fh.close()
            self._fh = None


def noop() -> Progress:
    return Progress(job_id="", path=None)
