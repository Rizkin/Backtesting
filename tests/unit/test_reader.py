"""UI-05 reader: parameterized SQL only, envelope downsample, stale-on-lock."""

from __future__ import annotations

import ast
from pathlib import Path

import duckdb
import numpy as np

from levbt.ui.cache import SnapshotCache
from levbt.ui.lttb import downsample_envelope
from levbt.ui.reader import ResultsReader

_READER = Path(__file__).resolve().parents[2] / "src" / "levbt" / "ui" / "reader.py"


def test_reader_has_no_dynamic_sql() -> None:
    tree = ast.parse(_READER.read_text(encoding="utf-8"))
    for node in ast.walk(tree):
        if isinstance(node, ast.JoinedStr):
            raise AssertionError("f-string in reader.py (dynamic SQL risk)")
        if isinstance(node, ast.BinOp) and isinstance(node.op, ast.Mod):
            raise AssertionError("% formatting in reader.py (dynamic SQL risk)")
        if (
            isinstance(node, ast.Call)
            and isinstance(node.func, ast.Attribute)
            and node.func.attr == "format"
        ):
            raise AssertionError(".format() in reader.py (dynamic SQL risk)")


def test_downsample_preserves_bucket_minmax() -> None:
    n = 10_000
    ts = np.arange(n, dtype=np.float64)
    values = np.sin(ts / 50.0)
    values[123] = -10.0
    values[456] = 10.0
    ts_o, val_o = downsample_envelope(ts, values, max_points=2000)
    assert ts_o.shape[0] <= 2000
    assert ts_o[0] == ts[0]
    assert ts_o[-1] == ts[-1]
    assert val_o.min() == values.min()
    assert val_o.max() == values.max()


def _schema(con: duckdb.DuckDBPyConnection) -> None:
    con.execute(
        """
        CREATE TABLE runs (
            run_id VARCHAR, kind VARCHAR, strategy_name VARCHAR,
            seed INTEGER, git_sha VARCHAR, flags VARCHAR,
            started TIMESTAMP, finished TIMESTAMP
        );
        CREATE TABLE metrics (run_id VARCHAR, name VARCHAR, value DOUBLE);
        CREATE TABLE equity (run_id VARCHAR, ts TIMESTAMP, equity DOUBLE);
        INSERT INTO runs VALUES
            ('r1', 'BACKTEST', 'EmaRsi', 42, 'abc', '',
             TIMESTAMP '2024-01-01', TIMESTAMP '2024-01-02');
        INSERT INTO metrics VALUES ('r1', 'net_pnl', 1.5);
        INSERT INTO equity VALUES
            ('r1', TIMESTAMP '2024-01-01 00:00:00', 1000),
            ('r1', TIMESTAMP '2024-01-01 00:01:00', 1001);
        """
    )


def test_reader_roundtrip(tmp_path: Path) -> None:
    db = tmp_path / "levbt.duckdb"
    con = duckdb.connect(str(db))
    _schema(con)
    con.close()
    reader = ResultsReader(db, SnapshotCache())
    items, stale = reader.list_runs()
    assert stale is False
    assert items[0]["run_id"] == "r1"
    detail = reader.run_detail("r1")
    assert detail is not None
    assert detail["metrics"]["net_pnl"] == 1.5
    eq = reader.equity("r1")
    assert eq["stale"] is False
    assert len(eq["equity"]) == 2


def test_reader_stale_when_write_locked(tmp_path: Path) -> None:
    db = tmp_path / "levbt.duckdb"
    writer = duckdb.connect(str(db))
    _schema(writer)
    writer.execute("BEGIN")
    writer.execute("INSERT INTO metrics VALUES ('r1', 'lock', 0)")
    reader = ResultsReader(db, SnapshotCache())
    reader.cache.store(runs=[{"run_id": "cached"}], metrics={}, coverage=[])
    _items, stale = reader.list_runs()
    snap = reader.snapshot()
    writer.close()
    assert stale is True or snap.stale is True
