"""HTTP API. Read results; launch typed jobs."""

from __future__ import annotations

import asyncio
import json
from collections.abc import AsyncIterator
from pathlib import Path
from typing import Annotated, Any

from fastapi import APIRouter, HTTPException, Query, Request
from fastapi.responses import StreamingResponse
from pydantic import ValidationError

from levbt.ui.api.models import JobRequest, resolve_strategy_file
from levbt.ui.jobs import JobStatus
from levbt.ui.reader import ResultsReader

router = APIRouter()


def _reader(request: Request) -> ResultsReader:
    reader = request.app.state.reader
    assert isinstance(reader, ResultsReader)
    return reader


@router.get("/api/health")
def health(request: Request) -> dict[str, object]:
    settings = request.app.state.settings
    db_path: Path = settings.results_db
    reachable = False
    try:
        if db_path.is_file():
            import duckdb

            con = duckdb.connect(str(db_path), read_only=True)
            con.close()
            reachable = True
    except Exception:
        reachable = False
    return {
        "version": request.app.state.version,
        "git_sha": request.app.state.git_sha,
        "paths": {
            "data_dir": str(settings.data_dir),
            "results_db": str(db_path),
            "reports_dir": str(settings.reports_dir),
            "jobs_dir": str(settings.jobs_dir),
        },
        "db_reachable": reachable,
    }


@router.get("/api/runs")
def api_runs(
    request: Request,
    strategy: str | None = None,
    kind: str | None = None,
    page: int = Query(default=1, ge=1),
    page_size: int = Query(default=50, ge=1, le=500),
) -> dict[str, object]:
    rows, stale = _reader(request).list_runs(
        strategy=strategy, kind=kind, page=page, page_size=page_size
    )
    return {"items": rows, "stale": stale}


@router.get("/api/runs/{run_id}")
def api_run(run_id: str, request: Request) -> dict[str, Any]:
    detail = _reader(request).run_detail(run_id)
    if detail is None:
        raise HTTPException(404, "run not found")
    return detail


@router.get("/api/runs/{run_id}/equity")
def api_equity(run_id: str, request: Request) -> dict[str, Any]:
    return _reader(request).equity(run_id)


@router.get("/api/runs/{run_id}/trades")
def api_trades(
    run_id: str,
    request: Request,
    page: int = Query(default=1, ge=1),
) -> dict[str, Any]:
    return _reader(request).trades(run_id, page=page)


@router.get("/api/runs/{run_id}/costs")
def api_costs(run_id: str, request: Request) -> dict[str, Any]:
    return _reader(request).costs(run_id)


@router.get("/api/compare")
def api_compare(
    request: Request,
    ids: Annotated[str, Query()],
) -> dict[str, object]:
    run_ids = [part.strip() for part in ids.split(",") if part.strip()]
    if not 2 <= len(run_ids) <= 4:
        raise HTTPException(422, "compare 2-4 run ids")
    details = []
    for rid in run_ids:
        d = _reader(request).run_detail(rid)
        if d is None:
            raise HTTPException(404, rid)
        details.append(d)
    return {"runs": details}


@router.get("/api/opt/{run_id}/trials")
def api_opt(run_id: str, request: Request) -> dict[str, object]:
    return {"items": _reader(request).opt_trials(run_id)}


@router.get("/api/wf/{run_id}/folds")
def api_wf(run_id: str, request: Request) -> dict[str, object]:
    return {"items": _reader(request).wf_folds(run_id)}


@router.get("/api/regime/{run_id}")
def api_regime(run_id: str, request: Request) -> dict[str, object]:
    return {"items": _reader(request).regime(run_id)}


@router.get("/api/scenarios/{run_id}")
def api_scenarios(run_id: str, request: Request) -> dict[str, object]:
    return {"items": _reader(request).scenarios(run_id)}


@router.get("/api/mc/{run_id}")
def api_mc(run_id: str, request: Request) -> dict[str, Any]:
    return _reader(request).mc(run_id)


@router.get("/api/data/coverage")
def api_coverage(request: Request) -> dict[str, object]:
    return {"items": _reader(request).coverage()}


@router.get("/api/strategies")
def api_strategies(request: Request) -> dict[str, object]:
    root: Path = request.app.state.settings.strategies_dir
    if not root.is_dir():
        return {"items": []}
    items = [{"path": str(p.relative_to(root)), "name": p.stem} for p in sorted(root.glob("*.py"))]
    return {"items": items}


@router.get("/api/jobs")
def api_jobs(request: Request) -> dict[str, object]:
    rows = request.app.state.store.list_jobs()
    return {"items": [row.__dict__ for row in rows]}


@router.post("/api/jobs", status_code=201)
def api_jobs_create(body: JobRequest, request: Request) -> dict[str, object]:
    settings = request.app.state.settings
    if hasattr(body, "strategy"):
        try:
            resolve_strategy_file(body.strategy, settings.strategies_dir)
        except ValueError as exc:
            raise HTTPException(422, str(exc)) from exc
    argv = body.argv()
    job_id = _new_id()
    progress_path = settings.jobs_dir / f"{job_id}.jsonl"
    log_path = settings.jobs_dir / f"{job_id}.log"
    row = request.app.state.store.insert(
        verb=body.verb,
        args=body.model_dump(mode="json"),
        argv=argv,
        progress_path=progress_path,
        log_path=log_path,
        job_id=job_id,
    )
    return {"job_id": row.job_id, "argv": argv, "status": row.status}


@router.delete("/api/jobs/{job_id}")
def api_jobs_cancel(job_id: str, request: Request) -> dict[str, object]:
    ok = request.app.state.supervisor.cancel(job_id)
    if not ok:
        raise HTTPException(404, "job not running")
    return {"job_id": job_id, "status": JobStatus.CANCELLED.value}


@router.get("/api/jobs/{job_id}/log")
def api_job_log(
    job_id: str,
    request: Request,
    tail: int = Query(default=200, ge=1, le=5000),
) -> dict[str, object]:
    row = request.app.state.store.get(job_id)
    if row is None or not row.log_path:
        raise HTTPException(404, "job not found")
    path = Path(row.log_path)
    if not path.is_file():
        return {"lines": []}
    text = path.read_text(encoding="utf-8", errors="replace").splitlines()
    return {"lines": text[-tail:]}


@router.get("/api/stream/jobs")
async def api_stream_jobs(
    request: Request,
    once: bool = False,
) -> StreamingResponse:
    store = request.app.state.store

    async def gen() -> AsyncIterator[str]:
        yield ": connected\n\n"
        while True:
            try:
                rows = store.list_jobs(limit=20)
            except Exception:
                break
            payload = [row.__dict__ for row in rows]
            yield f"data: {json.dumps(payload, default=str)}\n\n"
            if once:
                break
            if await request.is_disconnected():
                break
            await asyncio.sleep(0.25)

    return StreamingResponse(
        gen(),
        media_type="text/event-stream",
        headers={"Cache-Control": "no-cache", "X-Accel-Buffering": "no"},
    )


def _new_id() -> str:
    import uuid

    return str(uuid.uuid4())


# Imported so a mistyped body still maps to 422 rather than 500.
_ValidationError = ValidationError
