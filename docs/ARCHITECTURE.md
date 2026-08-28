# levbt — project, architecture, and technical design

This document describes **what levbt is**, **how the repository was created**,
**how it is structured today**, and **how the remaining system is designed to
fit together**. It is written against the code and plans as of TASK-03 + UI-06
(UI-07 human gate). The execution plans remain the source of task order:
[CURSOR_PLAN.md](../CURSOR_PLAN.md) (engine) and
[CURSOR_PLAN_UI.md](../CURSOR_PLAN_UI.md) (UI).

Standing invariants live in [.cursor/rules/levbt.mdc](../.cursor/rules/levbt.mdc).
UI-specific constraints live in
[.cursor/rules/levbt-ui.mdc](../.cursor/rules/levbt-ui.mdc). If this document
and those files ever disagree, the rules files and the plans win.

---

## 1. Purpose

**levbt** is a standalone research backtester for leveraged products, run on a
Windows laptop. It is not a trading bot, not a VPS service, and not a live
execution stack. Nothing here deploys anywhere. There is no Docker, systemd,
Telegram, or exchange API key for trading.

It exists to answer: given a Python strategy class written as-is, historical
bars from one local store, and honest costs (fees, slippage, funding,
liquidation), what happens to equity — and how fragile is that answer under
optimization, walk-forward, regimes, scenarios, and Monte Carlo.

Products in scope:

| Product type | Margin | Funding | Liquidation | Notes |
|---|---|---|---|---|
| `PERP` | Isolated (default) | Yes, from stored history | Yes | 10× default, 20× hard cap |
| `LEVERAGED_ETF` | No | No | No | Daily-reset L×, expense ratio |
| `SPOT` | No | No | No | Equities / FX / commodities via yfinance |
| `FUTURES_MARGIN` | Yes | No | Roll cost | TASK-34 only, on request |

---

## 2. How the project was created

The repo was not generated from a cookiecutter. It was specified as two
planning files, then scaffolded task-by-task so that later work cannot silently
redesign earlier contracts.

### 2.1 Three layout decisions (locked before TASK-01)

These were resolved before any `pyproject.toml` existed, because they freeze
the import path, the lockfile, and which files Cursor loads:

1. **src layout.** Package code lives at `src/levbt/`. Runtime artifacts live
   at repo-root `/data/`, `/results/`, `/reports/`, `/jobs/` and are reached
   **only** through config (`data_dir`, `results_db`, `reports_dir`, `jobs_dir`).
   `.gitignore` patterns are anchored with a leading slash (`/data/`) so that
   `src/levbt/data/` (source) is never ignored.
2. **No pandas-ta, no TA-Lib.** `numpy>=2`. Indicators (TASK-13) are in-house
   on numpy/pandas. pandas-ta is unmaintained and numpy-2-incompatible; TA-Lib
   needs a native Windows build. TA-Lib may appear only as an auto-skipping
   optional parity test.
3. **Rules at `.cursor/rules/*.mdc`.** Current Cursor loads that path, not a
   bare `.cursorrules`. Core rules are `alwaysApply: true`. UI rules apply to
   `src/levbt/ui/**` and `src/levbt/obs/**`.

### 2.2 Tooling bootstrap (TASK-01)

On a machine that had Python 3.13.3 and git, but not `uv`:

```powershell
winget install astral-sh.uv
```

`uv` 0.12.6 then fetched **CPython 3.12.10** into `.venv`, pinned by
`.python-version` (`3.12`). `requires-python = ">=3.12"` alone would have
picked the system 3.13; the pin exists so interpreter version is part of
reproducibility.

Build backend is **hatchling** with `packages = ["src/levbt"]`. The console
script is:

```toml
[project.scripts]
levbt = "levbt.cli:app"
```

Quality gates are poethepoet tasks, not a Makefile (Windows-native, no bash):

```powershell
uv sync              # create .venv, install deps from uv.lock
uv run poe lint      # ruff
uv run poe typecheck # mypy --strict on src/levbt
uv run poe test      # pytest
uv run poe check     # all three, in that order
```

A Typer app with **zero** commands cannot build a click command (`levbt --help`
crashes). A Typer app with **exactly one** command collapses into a bare CLI,
so `levbt version` is parsed as an extra argument. The working shape is a
callback plus subcommands, which is also required for later groups (`data`,
`opt`, `ui`).

### 2.3 Execution method

Work follows `CURSOR_PLAN.md` top to bottom, one task per session. A task is
not started until the previous **"Done when"** is fully green. Tasks marked
**[HUMAN]** require input; they are not invented.

Human gates on the core plan:

| After | Stop until |
|---|---|
| TASK-08 | Which paid data APIs, plan limits, keys in `.env` |
| TASK-14 | You write one real strategy against the API before the engine exists |
| TASK-21 | You run `levbt backtest` on real history and check numbers by hand |
| TASK-25 | Robustness report before regimes / Monte Carlo |
| TASK-27 | Named scenario windows as YAML |

The UI plan (`CURSOR_PLAN_UI.md`) is a **second track**, not a replacement for
core. Its prerequisite is TASK-21 (results DB). UI-01–UI-06 were built early so
the job supervisor exists before multi-hour sweeps. **UI-07 is a human API
review gate** — pages (UI-08+) are not built until that review happens.

Core TASK-32 (Streamlit results browser) is **superseded**. Streamlit reruns
the whole script per interaction, cannot supervise a multi-hour subprocess, and
would hold its own DuckDB connection — which fails outright when a sweep holds
the write lock.

### 2.4 What is implemented vs scaffolded

| Area | Status |
|---|---|
| Tooling, src layout, CLI stub | Done (TASK-01) |
| Frozen contracts | Done (TASK-02). **Do not edit.** |
| Config (`pydantic-settings`) | Done (TASK-03) |
| Data providers, store, sync, quality | Scaffold packages only (TASK-04–12) |
| Indicators, Strategy API, lookahead | Scaffold (TASK-13–15) |
| Engine, metrics, results DB, `levbt backtest` | Not started (TASK-16–21) |
| Opt / WF / regimes / scenarios / MC / reports | Scaffold (TASK-22–31, 33–34) |
| UI service foundation + HTTP API | Done (UI-01–UI-06). **Stopped at UI-07.** |
| UI monitoring and results pages | Not started (UI-08–UI-18) |

Empty `__init__.py` files under `data/`, `engine/`, `indicators/`, etc. reserve
the import paths. They are not implementations.

---

## 3. Repository layout

### 3.1 Source vs artifacts (do not conflate)

```
D:\Backtesting\
├── src/levbt/          # THE PACKAGE. Tracked. Import as `levbt`.
├── tests/              # unit / property / fixtures / integration
├── scripts/            # smoke scripts (not pytest; may hit the network)
├── docs/               # this document
├── CURSOR_PLAN.md      # engine task list
├── CURSOR_PLAN_UI.md   # UI task list
├── pyproject.toml
├── uv.lock
├── .python-version     # 3.12
├── .env.example        # copy to .env; .env is gitignored
├── data/               # ARTIFACT. gitignored. parquet + market.duckdb
├── results/            # ARTIFACT. gitignored. levbt.duckdb
├── reports/            # ARTIFACT. gitignored. derived markdown/PNG
└── jobs/               # ARTIFACT. gitignored. jobs.db + JSONL + logs
```

`.gitignore` entries for artifacts are **anchored**:

```
/data/
/results/
/reports/
/jobs/
```

Unanchored `data/` would also match `src/levbt/data/` and silently drop source
from git. TASK-01's done-when checks this:

```powershell
git check-ignore src/levbt/data/__init__.py   # must print nothing (exit 1)
git check-ignore data/x                       # must match /data/
```

### 3.2 Package map

```
src/levbt/
  __init__.py              # __version__, `from levbt import ind` alias
  py.typed
  contracts/               # FROZEN after TASK-02
    market.py              # Venue, Instrument, Bar, Timeframe, …
    strategy.py            # Signals, StopSpec, SizingSpec, StrategySpec
    execution.py           # OrderIntent, Fill, Position, Trade, EquityPoint
    results.py             # RunKind, RunMeta, Metrics, MaeMfeStats
  config/
    settings.py            # pydantic-settings; LEVBT_* env prefix
  data/                    # (TASK-04+) providers, store, resample, quality
  indicators/              # (TASK-13) in-house EMA/RSI/ATR/… ; imported as ind
  strategy/                # (TASK-14/15) Strategy base, lookahead detector
  engine/                  # (TASK-16–19) products, exits, sizing, fills, run
    products/
  metrics/                 # (TASK-20)
  results/                 # (TASK-21) DuckDB writer/reader — NOT the .duckdb file
  opt/  walkforward/  regime/  scenarios/  mc/  report/
  obs/                     # core-side progress JSONL; MUST NOT import levbt.ui
    progress.py
  ui/                      # FastAPI client of results; NEVER writes DuckDB
    app.py
    jobs.py  supervisor.py  reader.py  cache.py  lttb.py
    api/                   # HTTP routes + typed job models
    templates/  static/
  cli/
    __init__.py            # Typer app
    ui.py                  # `levbt ui serve`
    __main__.py            # python -m levbt.cli
```

`engine/exits.py`, `engine/sizing.py`, `engine/fills.py`, `engine/run.py`, and
`data/quality.py` are specified as **modules**, not packages. Those filenames
were left free at scaffold time so later tasks are not forced to delete a
directory.

---

## 4. Configuration

All runtime paths and product defaults live in `levbt.config.Settings`
(pydantic-settings). Unknown `LEVBT_*` keys are **rejected** (`extra="forbid"`).
Secrets exist only in `.env` (gitignored). `.env.example` is the template.

Environment prefix: `LEVBT_`. Examples: `LEVBT_DATA_DIR`, `LEVBT_RESULTS_DB`,
`LEVBT_POLYGON_API_KEY`.

Defaults (values in config, never hardcoded in engine logic):

| Field | Default | Role |
|---|---|---|
| `data_dir` | `./data` | Hive parquet + `market.duckdb` |
| `results_db` | `./results/levbt.duckdb` | Source of truth for runs |
| `reports_dir` | `./reports` | Derived markdown/PNG |
| `jobs_dir` | `./jobs` | SQLite telemetry + logs + JSONL |
| `strategies_dir` | `./strategies` | User strategy files (UI path sandbox) |
| `leverage_default` / `leverage_cap` | 10 / 20 | PERP |
| `margin_mode` | `ISOLATED` | Cross is TASK-34 |
| `fee_maker_bps` / `fee_taker_bps` | 2 / 5 | |
| `slippage_model` / `slippage_bps` | `fixed` / 1 | |
| `liq_fee_bps` | 50 | Isolated liquidation fee |
| `fill_at` | `open` | Next-bar open; `close` tags `optimistic` |
| `ruin_threshold_pct` | 50 | MC / stress |
| `max_concurrent_jobs` | 1 | UI supervisor |
| `opt_commit_every` | 10 | DuckDB write-lock discipline |

`fallback_mm_tiers` is a tuple of frozen `MarginTier` records used when the
instrument catalog has no Binance `leverageBracket` row.

Load path: `.env` if present, else defaults. Tests load `.env.example` and
assert every default.

---

## 5. Frozen contracts (TASK-02)

`src/levbt/contracts/` is **frozen**. File headers say `FROZEN after TASK-02`.
These are dataclasses/enums with **no business logic**. Changing a field after
this point is a breaking change across data, engine, metrics, UI, and DuckDB
schema — stop and ask.

### 5.1 Market

- `Venue(code)` — open string identifier (`binanceusdm`, …), not a closed enum,
  because the venue whitelist lives in config.
- `AssetClass` — CRYPTO, EQUITY, ETF, FX, COMMODITY, INDEX.
- `ProductType` — PERP, LEVERAGED_ETF, FUTURES_MARGIN, SPOT.
- `Timeframe` — `1m, 5m, 15m, 1h, 4h, 1d` with `.seconds`.
- `MarginTier` — notional floor/cap, maintenance-margin rate and amount,
  max leverage.
- `Instrument` — tick/step, min notional, multiplier, funding interval,
  `mm_tiers`, leverage cap, expense ratio, session calendar name.
- `Bar(ts, o, h, l, c, v)` — `ts` is bar **open** time, tz-aware UTC. Field
  `l` is the OHLC low (name specified by the plan; ruff E741 is noqa'd).
- `FundingEvent(ts, rate)`, `DataRange(start, end, timeframe)`.

### 5.2 Strategy

- `Side` — LONG, SHORT, FLAT.
- `FillAt` — `open` | `close`.
- `Signals` — four bool numpy arrays: long/short × entry/exit.
- `StopSpec` / `TrailSpec` / `TargetSpec` — kind in
  `{PCT, ATR, RR, CHANDELIER, NONE}` plus `value`.
- `SizingSpec` — `RISK_USD` | `FIXED_FRACTION` | `KELLY_FRACTION`.
- `StrategySpec` — name, params, search space, exits, sizing, allow_short,
  pyramiding_max, fill_at, time_exit_bars.

The **user-facing** Strategy class (TASK-14) is a thin wrapper over these
specs. The example API is frozen in the plan and must not be redesigned:

```python
from levbt.strategy import Strategy, Signals, Stop, Trail, Target, Sizing
from levbt import ind

class EmaRsi(Strategy):
    params = dict(ema_fast=20, ema_slow=50, rsi_len=14, rsi_buy=35, rsi_sell=65)
    space  = dict(ema_fast=(10, 40, 5), ema_slow=(40, 120, 10), rsi_buy=(20, 45, 5))
    exits  = dict(stop=Stop.atr(2.0), trail=Trail.atr(3.0), target=Target.rr(2.0))
    sizing = Sizing.risk_usd(10)
    allow_short = True
    pyramiding_max = 2

    def indicators(self, df): ...
    def signals(self, df) -> Signals: ...
```

Loader form: `--strategy path/to/file.py:EmaRsi`.

### 5.3 Execution and results

- `FillReason` — ENTRY, EXIT_SIGNAL, STOP, TRAIL, TARGET, LIQUIDATION, TIME, END.
- `Fill`, `OrderIntent`, `Position`, `Trade` (closed round trip), `EquityPoint`.
- `RunKind` — BACKTEST, OPT_TRIAL, WF_FOLD, WF_STITCHED, SCENARIO, MC_TRADES,
  MC_PATHS, STRESS.
- `RunMeta` — run_id, kind, parent, strategy name+hash, config hash, data
  snapshot id, seed, git sha, flags (`optimistic`, `mark_proxy`, `data_gap`, …).
- `Metrics` — TASK-20 fields as explicit attributes, including costs as `$` and
  `% of gross`. Nested `MaeMfeStats`. `worst_5_trades: tuple[Trade, ...]`.

---

## 6. Target architecture (core)

Once TASK-04 through TASK-21 exist, a backtest is a single pipeline. Every
later verb (`opt`, `wf`, `scenario`, `mc`) **reuses the same**
load → `run(...)` → persist path. There is no second engine.

```mermaid
flowchart TB
  subgraph ingest [Data ingest]
    P[Providers: Binance Vision, CCXT, yfinance, paid]
    V[OHLCV validator]
    S[Hive Parquet under config.data_dir]
    C[market.duckdb catalog]
    P --> V --> S
    S --> C
  end

  subgraph research [Research run]
    Strat[User Strategy class]
    Ind[indicators]
    Eng["engine.run(strategy, instrument, data, cfg, seed)"]
    Met[metrics]
    Strat --> Ind --> Eng --> Met
  end

  subgraph truth [Source of truth]
    RDB["config.results_db DuckDB"]
  end

  C --> Eng
  Met --> RDB
  RDB --> Report[report markdown/PNG]
  RDB --> UI[UI read-only]
```

### 6.1 Data plane (TASK-04–12)

Providers implement a Protocol: `capabilities`, `fetch_ohlcv`, `fetch_funding`,
`fetch_mark_ohlcv`, `fetch_instrument`. Pagination, rate limits, and retry live
in a shared base. Tests never touch the network; recorded fixtures live in
`tests/fixtures/`.

Standard frame: `ts` (UTC, tz-aware), `o h l c v`, optional `quote_volume` /
`trades`. Validator (in-house, no extra dep): sorted unique timestamps,
`l ≤ o,c ≤ h`. Gaps are **never silently filled**; they go to `data_quality`
and set a warning flag on the run.

Store: Hive-partitioned parquet

```
<data_dir>/parquet/venue=…/symbol=…/tf=…/year=…/month=…/part.parquet
```

plus DuckDB `<data_dir>/market.duckdb` with views over parquet
(`hive_partitioning=true`) and tables `instruments`, `sync_log`,
`data_snapshot`. `snapshot()` hashes the manifest (files, row counts, min/max
ts). That snapshot id is stamped on every run.

CLI (planned): `levbt data add | sync | status | snapshot | quality`.

Resample and MTF alignment shift higher-timeframe columns so a row only sees
bars whose **close ≤ row ts**.

### 6.2 Engine plane (TASK-16–21)

`run(strategy, instrument, data, cfg, seed) -> RunResult` is the only
implementation, used for every `RunKind`.

Internal order:

1. Skip warmup bars (from indicator windows).
2. Vectorized `indicators` + `signals` on **closed** bars.
3. One bar loop over numpy arrays: position, pyramiding, exits, funding at
   funding timestamps, liquidation, mark-to-market.
4. Persist via `src/levbt/results/` into `config.results_db`.

**No lookahead.** Signals on bar `t` (closed) execute at bar `t+1` open by
default. `fill_at="close"` exists and tags `optimistic=True`.

**Pessimistic fills.** If stop and target are both touchable in one bar, the
stop fills. A gap through a stop fills at the open (worse), not at the stop.
A bar that opens beyond liquidation is a liquidation, not a stop.

**Costs are never off.** Fees, slippage, and funding apply in backtests, every
opt trial, and every Monte Carlo path. A metrics table without cost lines is a
bug. Missing funding history → rate 0 **plus a warning flag**, never an
invented rate. Positive funding rate: longs pay.

**Isolated liquidation.** Liq price from initial margin, maintenance-margin
rate, and maintenance amount per notional tier (Binance leverageBracket;
fallback tiers in config). Position closed at liq price; isolated margin lost;
liquidation fee applied. Stops/liq trigger on mark bars when stored, else last
price with `mark_proxy=True`.

**Sizing.** `min(rule, leverage_cap × equity / price)`, quantized to tick/step,
rejected (logged) if below min notional — never silently clipped.

**DuckDB write-lock discipline (TASK-21).** DuckDB allows one writer **or**
many readers per file. Open read-write, write the batch, **close**. Never hold
a write connection across a whole run, sweep, or MC job. `opt` commits every
`opt_commit_every` trials (default 10). A long-held write lock makes the UI
unable to open the file at all.

**CLI once TASK-21 exists:**

```powershell
uv run levbt backtest --strategy f.py:Cls --symbol XAGUSDT --venue binanceusdm `
  --tf 15m --from 2024-01-01 --to 2024-06-01 `
  [--equity 1000] [--leverage 10] [--fill-at open] [--seed 42] [--tag note]
```

Prints the metrics table and `run_id`. Same-seed reruns are byte-identical.
Stored metrics must equal the in-process `run(...)` result.

### 6.3 Research plane (TASK-22–33)

Still a single `run(...)` underneath:

- **opt** — grid / random / Optuna TPE; joblib spawn pool; persist every trial.
- **wf** — anchored or rolling; stitched OOS as `WF_STITCHED` with `WF_FOLD`
  children.
- **robustness** — neighbourhood score, deflated Sharpe, cost sensitivity.
- **regime** — labels only; never auto-applied to live selection.
- **scenario** — YAML windows; comparison vs full history.
- **mc trades** — bootstrap / shuffle / drop-k / start offset.
- **mc paths** — block bootstrap / GARCH-t / GBM; OHLC shape sampling;
  strategy run on each path.
- **stress** — leverage grid; report only, no auto-selection.
- **report** — DuckDB → markdown + PNG under `reports/<run_id>/`.

---

## 7. UI architecture (built through UI-06)

The UI is a **client**. It is not part of the engine. Package `levbt.ui`,
launched as `levbt ui serve`. Stack: FastAPI + uvicorn + Jinja2 + HTMX +
ECharts (vendored; **no npm, no CDN at runtime**). Versions pinned in
`src/levbt/ui/static/vendor/VERSIONS.txt` (HTMX 2.0.4, ECharts 5.5.1).

### 7.1 Two stores on purpose

```mermaid
flowchart LR
  CLI["levbt CLI subprocess"]
  RDB["results/levbt.duckdb\nengine writes"]
  JDB["jobs/jobs.db\nSQLite WAL telemetry"]
  JSONL["jobs/<id>.jsonl\nprogress heartbeats"]
  UI["levbt.ui FastAPI"]

  CLI -->|run + persist| RDB
  CLI -->|append| JSONL
  UI -->|read-only| RDB
  UI -->|spawn argv| CLI
  UI -->|status / tail| JDB
  JSONL -->|supervisor tail| JDB
```

- **Results DuckDB** is the source of truth. The UI never writes it. If a
  number is not in DuckDB, it belongs in core `metrics/` (TASK-20), not in a
  template or a JS file.
- **Jobs SQLite** is ephemeral telemetry (status, pid, log path, last
  progress). Deleting it loses no backtests. It exists because while a sweep
  **writes** DuckDB, no other process can open that file — including the UI.
  Live monitoring must therefore not depend on reading DuckDB.

Progress heartbeats are JSONL, written by **core** through `levbt.obs.progress`.
`levbt.obs` and every non-UI module import **nothing** from `levbt.ui`. Global
CLI flags `--progress <path> --job-id <id>` no-op when absent, so a run without
the UI is byte-identical.

When DuckDB is write-locked, the reader times out (~250 ms — `connect(read_only=True)`
otherwise **blocks**) and serves the last in-memory snapshot with `stale=true`.
The page must show a banner, never spin, never 500.

### 7.2 Bind and process model

- Default bind: `127.0.0.1:8787`. Non-loopback `--host` is refused unless
  `--allow-remote` (no auth; the flag prints a warning).
- Jobs spawn `[sys.executable, "-m", "levbt.cli", --progress, --job-id, *argv]`
  with `shell=False` and Windows `CREATE_NEW_PROCESS_GROUP`.
- Argv is built from a **discriminated pydantic union**, one model per
  whitelisted verb. User strings never reach a shell. Strategy paths must
  resolve inside `strategies_dir`; `;`, `&&`, `../`, absolute paths → 422.
- Cancel: terminate, grace period, then kill. (CTRL_BREAK was specified but
  delivers `KeyboardInterrupt` to the parent console on Windows; terminate is
  the reliable first signal.)
- Startup reconciliation: RUNNING rows whose pid is dead → FAILED `orphaned`.
  A job is never silently marked DONE because the UI process restarted.

### 7.3 HTTP surface (UI-07 review)

Read: `/api/health`, `/api/runs`, `/api/runs/{id}`,
`/api/runs/{id}/equity|trades|costs`, `/api/compare?ids=`,
`/api/opt/{id}/trials`, `/api/wf/{id}/folds`, `/api/regime/{id}`,
`/api/scenarios/{id}`, `/api/mc/{id}`, `/api/data/coverage`, `/api/strategies`.

Control: `GET|POST /api/jobs`, `DELETE /api/jobs/{id}`,
`GET /api/jobs/{id}/log`, `GET /api/stream/jobs` (SSE).

POST verbs: `backtest`, `data_sync`, `data_add`, `opt`, `wf`, `scenario_run`,
`mc_trades`, `mc_paths`, `report`.

Equity series are downsampled server-side (per-bucket min/max envelope,
≤ 2000 points). Trade tables are paginated. The UI never ships a full table
to the browser.

Pages past the layout shell (Dashboard, Jobs, Runs, Compare, Opt, WF, MC,
Data, Strategies) wait on UI-07.

---

## 8. Numerics, time, and reproducibility

- Engine arithmetic: **float64**. Quantize price to tick and qty to step **at
  fill time only**. Money displayed to 2 dp. Never compare floats with `==`;
  tests use tolerances.
- Timestamps: tz-aware UTC everywhere. Bar `ts` = bar **open**. A bar is
  usable only after it closes.
- Every persisted run stamps config hash, strategy source hash
  (`inspect.getsource`), data snapshot id, seed, git sha.
- Same inputs → byte-identical outputs (tested from TASK-19 / TASK-21 onward).
- Process pools: `spawn` start method and `if __name__ == "__main__":` guard
  (Windows).
- Paths: `pathlib` only. Every `open()` uses `encoding="utf-8"`. No
  `shell=True`.

---

## 9. Testing and quality

```
tests/
  unit/           # fast, no network
  property/       # hypothesis (engine invariants, lookahead)
  fixtures/       # recorded provider payloads
  integration/    # multi-component, still no network
```

Rules:

- Tests never touch the network. Provider tests use fixtures.
- `uv run poe check` is the merge bar: ruff, mypy strict, pytest.
- Never weaken a test or loosen a tolerance to make it pass.
- Never edit a user strategy's rules "to make it work".
- Optional TA-Lib parity tests auto-skip when TA-Lib is not installed.

Current suite (scaffold + contracts + config + UI-01–06): 44 unit tests.

---

## 10. CLI map

**Working today**

| Command | Meaning |
|---|---|
| `levbt version` | Print package version; emits progress `done` if `--progress` set |
| `levbt ui serve [--port 8787] [--host 127.0.0.1] [--allow-remote] [--no-open]` | Local UI |
| `levbt debug-sleep` | Hidden; supervisor tests only |

**Planned (do not invent extra verbs)**

| Command | Task |
|---|---|
| `levbt data add\|sync\|status\|snapshot\|quality` | 10, 12 |
| `levbt backtest --strategy --symbol --venue --tf --from --to …` | 21 |
| `levbt runs ls\|show\|diff` | 21 |
| `levbt opt` / `levbt opt robustness` | 23, 25 |
| `levbt wf` | 24 |
| `levbt regime` | 26 |
| `levbt scenario run` | 27 |
| `levbt mc trades\|paths` | 28, 29 |
| `levbt report` | 31 |

Global flags on every verb: `--progress`, `--job-id`.

---

## 11. Dependency policy

Runtime (justified in `pyproject.toml`): numpy≥2, pandas, pyarrow, duckdb,
optuna, arch, matplotlib, ccxt, yfinance, pydantic-settings, typer, joblib,
fastapi, uvicorn, jinja2.

Dev: ruff, mypy, pytest, hypothesis, poethepoet, httpx.

**Never:** pandas-ta, TA-Lib (as a dependency), Makefile, Docker for this
project, Streamlit.

Optional later: numba (TASK-33, behind a parity test), quantstats (report
`--tearsheet` flag only). Any other dependency needs a PR note first.

Interpreter: CPython 3.12, pinned in `.python-version`. pandas may resolve to
3.x (copy-on-write / PyArrow strings); `uv.lock` pins the exact set.

---

## 12. How to work in this repo

1. Read `.cursor/rules/levbt.mdc` (always) and, for UI files,
   `.cursor/rules/levbt-ui.mdc`.
2. Take the next unfinished task from `CURSOR_PLAN.md` (core) or, after UI-07,
   `CURSOR_PLAN_UI.md`. Do not skip ahead. Do not start a [HUMAN] task without
   asking.
3. Implement only that task. Leave user strategies and frozen contracts alone.
4. `uv run poe check` must be green before the task is done.
5. After TASK-14 / TASK-21 / TASK-25 / UI-07 / UI-09: **stop** and wait for
   the human.

Windows setup from a clean checkout:

```powershell
winget install astral-sh.uv
uv sync
uv run poe check
uv run levbt version
uv run levbt ui serve --no-open
```

A backtest is **not runnable** until TASK-21. Until then, `levbt backtest`
does not exist; the engine function `run(...)` does not exist; the results DB
writer does not exist.
