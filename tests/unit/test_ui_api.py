"""UI-01 serve constraints, health, layout; UI-06 API surface."""

from __future__ import annotations

from pathlib import Path

import pytest
from fastapi.testclient import TestClient
from typer import Exit

from levbt.cli.ui import serve
from levbt.config import Settings
from levbt.ui.app import create_app, is_loopback


def _app(tmp_path: Path) -> TestClient:
    settings = Settings(
        _env_file=None,
        data_dir=tmp_path / "data",
        results_db=tmp_path / "results" / "levbt.duckdb",
        reports_dir=tmp_path / "reports",
        jobs_dir=tmp_path / "jobs",
        strategies_dir=tmp_path / "strategies",
    )
    settings.strategies_dir.mkdir(parents=True)
    (settings.strategies_dir / "ema.py").write_text("class EmaRsi:\n    pass\n", encoding="utf-8")
    return TestClient(create_app(settings, start_supervisor=False))


def test_loopback_hosts() -> None:
    assert is_loopback("127.0.0.1")
    assert is_loopback("localhost")
    assert not is_loopback("0.0.0.0")
    assert not is_loopback("192.168.1.5")


def test_serve_refuses_non_loopback(tmp_path: Path) -> None:
    with pytest.raises(Exit) as exc:
        serve(port=8787, host="0.0.0.0", allow_remote=False, no_open=True)
    assert exc.value.exit_code == 1


def test_health_and_pages(tmp_path: Path) -> None:
    with _app(tmp_path) as client:
        health = client.get("/api/health")
        assert health.status_code == 200
        body = health.json()
        assert "version" in body
        assert "git_sha" in body
        assert "paths" in body
        assert "db_reachable" in body
        for path in ("/", "/runs", "/compare", "/jobs", "/data", "/strategies"):
            page = client.get(path)
            assert page.status_code == 200
            assert b"nav" in page.content or b"Dashboard" in page.content
            assert b"htmx.min.js" in page.content
            assert b"echarts.min.js" in page.content


def test_job_backtest_builds_argv(tmp_path: Path) -> None:
    with _app(tmp_path) as client:
        r = client.post(
            "/api/jobs",
            json={
                "verb": "backtest",
                "strategy": "ema.py:EmaRsi",
                "symbol": "XAGUSDT",
                "venue": "binanceusdm",
                "tf": "15m",
                "start": "2024-01-01",
                "end": "2024-02-01",
            },
        )
        assert r.status_code == 201
        argv = r.json()["argv"]
        assert argv[0] == "backtest"
        assert "--strategy" in argv
        assert "ema.py:EmaRsi" in argv


@pytest.mark.parametrize(
    "payload",
    [
        {
            "verb": "backtest",
            "strategy": "../secret.py:X",
            "symbol": "XAGUSDT",
            "venue": "binanceusdm",
            "tf": "15m",
            "start": "2024-01-01",
            "end": "2024-02-01",
        },
        {
            "verb": "backtest",
            "strategy": "ema.py:EmaRsi;rm",
            "symbol": "XAGUSDT",
            "venue": "binanceusdm",
            "tf": "15m",
            "start": "2024-01-01",
            "end": "2024-02-01",
        },
        {
            "verb": "backtest",
            "strategy": "ema.py:EmaRsi",
            "symbol": "XAG&&USDT",
            "venue": "binanceusdm",
            "tf": "15m",
            "start": "2024-01-01",
            "end": "2024-02-01",
        },
        {"verb": "not_a_verb"},
        {
            "verb": "report",
            "run_id": "abc/../../etc",
        },
        {
            "verb": "mc_trades",
            "run_id": "run;id",
            "n": 10,
        },
    ],
)
def test_job_injection_rejected(tmp_path: Path, payload: dict[str, object]) -> None:
    with _app(tmp_path) as client:
        r = client.post("/api/jobs", json=payload)
        assert r.status_code == 422


def test_absolute_strategy_rejected(tmp_path: Path) -> None:
    with _app(tmp_path) as client:
        r = client.post(
            "/api/jobs",
            json={
                "verb": "backtest",
                "strategy": str(Path("C:/Windows/ema.py:EmaRsi")),
                "symbol": "XAGUSDT",
                "venue": "binanceusdm",
                "tf": "15m",
                "start": "2024-01-01",
                "end": "2024-02-01",
            },
        )
        assert r.status_code == 422


def test_sse_jobs_stream(tmp_path: Path) -> None:
    with _app(tmp_path) as client:
        response = client.get("/api/stream/jobs", params={"once": "true"})
        assert response.status_code == 200
        assert "data:" in response.text or response.text.startswith(":")


def test_read_endpoints_empty_db(tmp_path: Path) -> None:
    with _app(tmp_path) as client:
        assert client.get("/api/runs").status_code == 200
        assert client.get("/api/runs/missing").status_code == 404
        assert client.get("/api/data/coverage").status_code == 200
        assert client.get("/api/strategies").status_code == 200
        assert client.get("/api/opt/x/trials").status_code == 200
        assert client.get("/api/wf/x/folds").status_code == 200
        assert client.get("/api/regime/x").status_code == 200
        assert client.get("/api/scenarios/x").status_code == 200
        assert client.get("/api/mc/x").status_code == 200
        assert client.get("/api/compare?ids=a,b").status_code == 404
        assert client.get("/api/jobs").status_code == 200
