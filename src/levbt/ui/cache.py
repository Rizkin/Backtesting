"""In-memory last-good snapshot of light results tables."""

from __future__ import annotations

from dataclasses import dataclass, field
from typing import Any


@dataclass
class Snapshot:
    runs: list[dict[str, Any]] = field(default_factory=list)
    metrics: dict[str, dict[str, float]] = field(default_factory=dict)
    coverage: list[dict[str, Any]] = field(default_factory=list)
    stale: bool = False
    lock_holder_job_id: str | None = None


class SnapshotCache:
    def __init__(self) -> None:
        self._snap = Snapshot()

    def store(
        self,
        *,
        runs: list[dict[str, Any]],
        metrics: dict[str, dict[str, float]],
        coverage: list[dict[str, Any]],
    ) -> Snapshot:
        self._snap = Snapshot(
            runs=runs,
            metrics=metrics,
            coverage=coverage,
            stale=False,
            lock_holder_job_id=None,
        )
        return self._snap

    def mark_stale(self, lock_holder_job_id: str | None) -> Snapshot:
        self._snap.stale = True
        self._snap.lock_holder_job_id = lock_holder_job_id
        return self._snap

    def get(self) -> Snapshot:
        return self._snap
