"""FastAPI application factory for the local monitoring UI."""

from __future__ import annotations

import subprocess
from collections.abc import AsyncIterator
from contextlib import asynccontextmanager
from pathlib import Path

from fastapi import FastAPI, Request
from fastapi.responses import HTMLResponse
from fastapi.staticfiles import StaticFiles
from fastapi.templating import Jinja2Templates

from levbt import __version__
from levbt.config import Settings, get_settings
from levbt.ui.api import router as api_router
from levbt.ui.cache import SnapshotCache
from levbt.ui.jobs import JobsStore
from levbt.ui.reader import ResultsReader
from levbt.ui.supervisor import Supervisor

_UI_DIR = Path(__file__).resolve().parent
_TEMPLATES = Jinja2Templates(directory=str(_UI_DIR / "templates"))
_NAV = [
    ("Dashboard", "/"),
    ("Runs", "/runs"),
    ("Compare", "/compare"),
    ("Jobs", "/jobs"),
    ("Data", "/data"),
    ("Strategies", "/strategies"),
]


def git_sha() -> str:
    try:
        raw = subprocess.check_output(
            ["git", "rev-parse", "HEAD"],
            stderr=subprocess.DEVNULL,
            cwd=str(Path.cwd()),
        )
    except (OSError, subprocess.CalledProcessError):
        return ""
    return raw.decode("utf-8").strip()


def is_loopback(host: str) -> bool:
    return host.lower() in {"127.0.0.1", "localhost", "::1", "0:0:0:0:0:0:0:1"}


def create_app(
    settings: Settings | None = None,
    *,
    start_supervisor: bool = True,
) -> FastAPI:
    cfg = settings or get_settings()
    store = JobsStore(cfg.jobs_dir / "jobs.db")
    cache = SnapshotCache()
    reader = ResultsReader(cfg.results_db, cache)
    supervisor = Supervisor(store, cfg)
    store.reconcile_orphans()

    @asynccontextmanager
    async def lifespan(_app: FastAPI) -> AsyncIterator[None]:
        if start_supervisor:
            supervisor.start()
        yield
        supervisor.stop()
        store.close()

    app = FastAPI(title="levbt", docs_url=None, redoc_url=None, lifespan=lifespan)
    app.state.settings = cfg
    app.state.store = store
    app.state.reader = reader
    app.state.supervisor = supervisor
    app.state.version = __version__
    app.state.git_sha = git_sha()

    static_dir = _UI_DIR / "static"
    static_dir.mkdir(parents=True, exist_ok=True)
    app.mount("/static", StaticFiles(directory=str(static_dir)), name="static")
    app.include_router(api_router)

    def _render(request: Request, title: str) -> HTMLResponse:
        return _TEMPLATES.TemplateResponse(
            request,
            "page.html",
            {
                "title": title,
                "nav": _NAV,
                "stale": False,
                "warning": None,
            },
        )

    @app.get("/", response_class=HTMLResponse)
    def dashboard(request: Request) -> HTMLResponse:
        return _render(request, "Dashboard")

    @app.get("/runs", response_class=HTMLResponse)
    def runs_page(request: Request) -> HTMLResponse:
        return _render(request, "Runs")

    @app.get("/compare", response_class=HTMLResponse)
    def compare_page(request: Request) -> HTMLResponse:
        return _render(request, "Compare")

    @app.get("/jobs", response_class=HTMLResponse)
    def jobs_page(request: Request) -> HTMLResponse:
        return _render(request, "Jobs")

    @app.get("/data", response_class=HTMLResponse)
    def data_page(request: Request) -> HTMLResponse:
        return _render(request, "Data")

    @app.get("/strategies", response_class=HTMLResponse)
    def strategies_page(request: Request) -> HTMLResponse:
        return _render(request, "Strategies")

    return app
