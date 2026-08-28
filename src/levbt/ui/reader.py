"""Read-only DuckDB access. Parameterized SQL only. Never writes results."""

from __future__ import annotations

import threading
from pathlib import Path
from typing import Any

import duckdb
import numpy as np

from levbt.ui.cache import Snapshot, SnapshotCache
from levbt.ui.lttb import downsample_envelope

_RUNS_LIST_STARTED = """
SELECT r.run_id, r.kind, r.strategy_name, r.seed, r.git_sha, r.flags,
       r.started, r.finished
FROM runs r
WHERE (? IS NULL OR r.strategy_name = ?)
  AND (? IS NULL OR r.kind = ?)
ORDER BY r.started DESC
LIMIT ? OFFSET ?
"""

_RUN_ONE = "SELECT * FROM runs WHERE run_id = ?"
_METRICS_ONE = "SELECT name, value FROM metrics WHERE run_id = ?"
_PARAMS_ONE = "SELECT key, value FROM params WHERE run_id = ?"
_EQUITY = """
SELECT EXTRACT(EPOCH FROM ts) AS ts_epoch, equity
FROM equity WHERE run_id = ? ORDER BY ts
"""
_TRADES_PAGE = """
SELECT * FROM trades WHERE run_id = ? ORDER BY entry_ts LIMIT ? OFFSET ?
"""
_TRADES_COUNT = "SELECT COUNT(*) FROM trades WHERE run_id = ?"
_FILLS = "SELECT * FROM fills WHERE run_id = ? ORDER BY ts"
_OPT_TRIALS = "SELECT * FROM opt_trials WHERE run_id = ? ORDER BY trial_id"
_WF_FOLDS = "SELECT * FROM wf_folds WHERE run_id = ? ORDER BY fold"
_REGIME = "SELECT * FROM regime_labels WHERE run_id = ?"
_SCENARIOS = "SELECT * FROM scenarios WHERE run_id = ?"
_MC = "SELECT * FROM mc_summary WHERE run_id = ?"
_MC_PCT = "SELECT * FROM mc_percentiles WHERE run_id = ? ORDER BY step"
_COVERAGE = "SELECT * FROM data_quality_snapshot"
_FLAGS = "SELECT run_id, flags FROM runs WHERE run_id = ?"


class ResultsReader:
    def __init__(self, db_path: Path, cache: SnapshotCache) -> None:
        self.db_path = db_path
        self.cache = cache

    def _connect(self) -> duckdb.DuckDBPyConnection:
        con = self._connect_nowait()
        if con is None:
            raise RuntimeError("results db locked or missing")
        return con

    def _connect_nowait(self, timeout_s: float = 0.25) -> duckdb.DuckDBPyConnection | None:
        """Open read-only. A writer lock makes duckdb.connect block — don't wait."""
        if not self.db_path.is_file():
            return None
        holder: list[duckdb.DuckDBPyConnection | BaseException] = []

        def _open() -> None:
            try:
                holder.append(duckdb.connect(str(self.db_path), read_only=True))
            except Exception as exc:
                holder.append(exc)

        t = threading.Thread(target=_open, daemon=True)
        t.start()
        t.join(timeout_s)
        if t.is_alive() or not holder:
            return None
        got = holder[0]
        if isinstance(got, BaseException):
            return None
        return got

    def _locked(self) -> bool:
        con = self._connect_nowait()
        if con is None:
            return self.db_path.is_file()
        con.close()
        return False

    def refresh_light(self, lock_holder_job_id: str | None = None) -> Snapshot:
        if not self.db_path.is_file() or self._locked():
            return self.cache.mark_stale(lock_holder_job_id)
        try:
            con = self._connect()
            try:
                runs = _dicts(con.execute("SELECT * FROM runs").fetchall(), con, "runs")
                metrics_rows = con.execute(
                    "SELECT run_id, name, value FROM metrics"
                ).fetchall()
            finally:
                con.close()
        except Exception:
            return self.cache.mark_stale(lock_holder_job_id)
        metrics: dict[str, dict[str, float]] = {}
        for run_id, name, value in metrics_rows:
            metrics.setdefault(str(run_id), {})[str(name)] = float(value)
        coverage: list[dict[str, Any]] = []
        try:
            con = self._connect()
            try:
                coverage = _dicts(
                    con.execute(_COVERAGE).fetchall(),
                    con,
                    "data_quality_snapshot",
                )
            finally:
                con.close()
        except Exception:
            coverage = []
        return self.cache.store(runs=runs, metrics=metrics, coverage=coverage)

    def snapshot(self, lock_holder_job_id: str | None = None) -> Snapshot:
        snap = self.refresh_light(lock_holder_job_id)
        return snap

    def list_runs(
        self,
        *,
        strategy: str | None = None,
        kind: str | None = None,
        page: int = 1,
        page_size: int = 50,
    ) -> tuple[list[dict[str, Any]], bool]:
        snap = self.snapshot()
        if snap.stale or not self.db_path.is_file():
            return snap.runs, True
        offset = (page - 1) * page_size
        try:
            con = self._connect()
            try:
                rows = con.execute(
                    _RUNS_LIST_STARTED,
                    [strategy, strategy, kind, kind, page_size, offset],
                ).fetchall()
                cols = [c[0] for c in con.description]
            finally:
                con.close()
        except Exception:
            return snap.runs, True
        return [dict(zip(cols, row, strict=True)) for row in rows], False

    def run_detail(self, run_id: str) -> dict[str, Any] | None:
        try:
            con = self._connect()
        except Exception:
            return None
        try:
            row = con.execute(_RUN_ONE, [run_id]).fetchone()
            if row is None:
                return None
            cols = [c[0] for c in con.description]
            detail = dict(zip(cols, row, strict=True))
            try:
                metrics = con.execute(_METRICS_ONE, [run_id]).fetchall()
                detail["metrics"] = {str(n): float(v) for n, v in metrics}
            except Exception:
                detail["metrics"] = {}
            try:
                params = con.execute(_PARAMS_ONE, [run_id]).fetchall()
                detail["params"] = {str(k): v for k, v in params}
            except Exception:
                detail["params"] = {}
        except Exception:
            return None
        finally:
            con.close()
        return detail

    def equity(self, run_id: str, max_points: int = 2000) -> dict[str, Any]:
        try:
            con = self._connect()
            try:
                rows = con.execute(_EQUITY, [run_id]).fetchall()
            finally:
                con.close()
        except Exception:
            return {"ts": [], "equity": [], "stale": True}
        if not rows:
            return {"ts": [], "equity": [], "stale": False}
        ts = np.asarray([float(r[0]) for r in rows], dtype=np.float64)
        eq = np.asarray([float(r[1]) for r in rows], dtype=np.float64)
        ts_o, eq_o = downsample_envelope(ts, eq, max_points=max_points)
        return {"ts": ts_o.tolist(), "equity": eq_o.tolist(), "stale": False}

    def trades(self, run_id: str, *, page: int = 1, page_size: int = 50) -> dict[str, Any]:
        offset = (page - 1) * page_size
        try:
            con = self._connect()
            try:
                counted = con.execute(_TRADES_COUNT, [run_id]).fetchone()
                total = int(counted[0]) if counted is not None else 0
                rows = con.execute(_TRADES_PAGE, [run_id, page_size, offset]).fetchall()
                cols = [c[0] for c in con.description]
            finally:
                con.close()
        except Exception:
            return {"items": [], "total": 0, "stale": True}
        return {
            "items": [dict(zip(cols, row, strict=True)) for row in rows],
            "total": total,
            "stale": False,
        }

    def costs(self, run_id: str) -> dict[str, Any]:
        detail = self.run_detail(run_id)
        if detail is None:
            return {"stale": True}
        m = detail.get("metrics", {})
        return {
            "gross_pnl": m.get("gross_pnl"),
            "fees": m.get("fees"),
            "slippage": m.get("slippage"),
            "funding": m.get("funding"),
            "net_pnl": m.get("net_pnl"),
            "fees_pct_gross": m.get("fees_pct_gross"),
            "funding_pct_gross": m.get("funding_pct_gross"),
            "slippage_pct_gross": m.get("slippage_pct_gross"),
            "stale": False,
        }

    def opt_trials(self, run_id: str) -> list[dict[str, Any]]:
        return self._rows(_OPT_TRIALS, [run_id])

    def wf_folds(self, run_id: str) -> list[dict[str, Any]]:
        return self._rows(_WF_FOLDS, [run_id])

    def regime(self, run_id: str) -> list[dict[str, Any]]:
        return self._rows(_REGIME, [run_id])

    def scenarios(self, run_id: str) -> list[dict[str, Any]]:
        return self._rows(_SCENARIOS, [run_id])

    def mc(self, run_id: str) -> dict[str, Any]:
        summary = self._rows(_MC, [run_id])
        percentiles = self._rows(_MC_PCT, [run_id])
        return {"summary": summary, "percentiles": percentiles}

    def coverage(self) -> list[dict[str, Any]]:
        snap = self.snapshot()
        return snap.coverage

    def _rows(self, sql: str, params: list[object]) -> list[dict[str, Any]]:
        try:
            con = self._connect()
            try:
                rows = con.execute(sql, params).fetchall()
                cols = [c[0] for c in con.description] if con.description else []
            finally:
                con.close()
        except Exception:
            return []
        return [dict(zip(cols, row, strict=True)) for row in rows]


def _dicts(
    rows: list[tuple[Any, ...]],
    con: duckdb.DuckDBPyConnection,
    _table: str,
) -> list[dict[str, Any]]:
    cols = [c[0] for c in con.description] if con.description else []
    return [dict(zip(cols, row, strict=True)) for row in rows]
