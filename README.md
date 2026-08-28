# levbt

Standalone research backtester for leveraged products (perps, leveraged ETFs), run locally
on Windows. Not a trading bot: nothing here deploys anywhere.

## Setup (Windows / PowerShell)

```powershell
winget install astral-sh.uv
uv sync
uv run poe check
```

`uv sync` creates `.venv` and installs everything, including a CPython 3.12 if one is not
already present. `uv run poe check` runs lint, typecheck and tests.

## Tasks

```powershell
uv run poe lint             # ruff
uv run poe typecheck        # mypy --strict
uv run poe test             # pytest
uv run poe check            # all three
```

## Layout

Source is under `src/levbt/`. Runtime artifacts are written to repo-root `data/`,
`results/`, `reports/` and `jobs/`, which are gitignored and are reached only through
config -- never through package-relative paths.

Work proceeds one task at a time through [CURSOR_PLAN.md](CURSOR_PLAN.md). The UI is a
separate plan, [CURSOR_PLAN_UI.md](CURSOR_PLAN_UI.md), with rules in
[.cursor/rules/levbt-ui.mdc](.cursor/rules/levbt-ui.mdc). Core TASK-32 (Streamlit) is
superseded; do not build a UI from the core plan. The engine rules are in
[.cursor/rules/levbt.mdc](.cursor/rules/levbt.mdc).

The project, architecture, and technical design are in
[docs/ARCHITECTURE.md](docs/ARCHITECTURE.md).

## UI

```powershell
uv run levbt ui serve --no-open
```

Binds `127.0.0.1:8787`. A non-loopback `--host` is refused unless `--allow-remote` is
passed (there is no auth). Vendored front-end: HTMX 2.0.4, ECharts 5.5.1 (no npm, no CDN
at runtime). The UI reads DuckDB read-only and launches `levbt` CLI jobs; it never writes
results or computes a metric.

Pages past the layout shell wait on the UI-07 API review gate in
[CURSOR_PLAN_UI.md](CURSOR_PLAN_UI.md).
