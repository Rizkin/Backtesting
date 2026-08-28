# CURSOR_PLAN_UI — levbt UI layer — execute top to bottom, one task per session

Read `.cursor/rules/levbt-ui.mdc` AND `.cursor/rules/levbt.mdc` first. Do not start a task
until the previous one's "Done when" is fully green. **[HUMAN]** tasks need input from me —
ask, don't invent.

Purpose: watch long jobs while they run, and browse/compare what they produced. Same repo,
package `levbt.ui`, launched with `levbt ui serve`.

**Prerequisite:** core TASK-21 (results DB) must be green. UI-01 → UI-06 can be built any
time after that. UI-12 needs core TASK-23, UI-13 needs TASK-24/26/27, UI-14 needs TASK-28/30
— build those pages only once the run kind they display actually exists.

Stack: FastAPI + uvicorn + Jinja2 + HTMX + ECharts (vendored, no npm). SQLite (WAL) for job
telemetry, DuckDB read-only for results.

*Why not Streamlit (core TASK-32, now superseded): it reruns the whole script per
interaction, has no way to supervise or cancel an external multi-hour subprocess, and would
hold its own DuckDB connection — which fails outright whenever a sweep holds the write lock.
Live monitoring is the requirement, so the job supervisor is the design centre, not the
charts.*

---

## PHASE U0 — SERVICE FOUNDATION

### UI-01: Scaffold + serve
**Do:** `src/levbt/ui/app.py` FastAPI app; deps added to pyproject: fastapi, uvicorn,
jinja2, httpx (test). Vendor HTMX + ECharts into `static/vendor/` with pinned versions noted
in README. CLI `levbt ui serve [--port 8787] [--host 127.0.0.1] [--allow-remote] [--no-open]`
— binds loopback, opens the browser unless `--no-open`, refuses a non-loopback host without
the flag. Base Jinja layout: dark theme, left nav (Dashboard, Runs, Compare, Jobs, Data,
Strategies), a global stale/warning banner slot, monospace numerics.
**Done when:** `uv run levbt ui serve` serves `/` and `/api/health` (version, git sha, paths,
db reachable) on Windows; `uv run poe check` green; non-loopback host without the flag exits
non-zero.

### UI-02: Progress protocol — TOUCHES CORE
**Do:** `src/levbt/obs/progress.py`: `Progress(job_id, path)` appending JSONL heartbeats
`{ts, stage, step, total, eta_s, msg, run_id?}`, flushed per write, at most 1 line/sec
(coalesce). Add global CLI flags `--progress <path> --job-id <id>` (no-ops when absent) and
wire emitters into: `data sync` (files/bars), `backtest` (bars), `opt` (trials done, best
objective so far), `wf` (folds), `mc trades|paths` (paths), `scenario run` (scenarios).
On exit write a terminal line `{stage: "done"|"failed", run_id, error?}`.
**Done when:** each verb run with `--progress` produces parseable JSONL ending in a terminal
line; a test asserts `levbt.obs` and every core module import nothing from `levbt.ui`;
running without `--progress` is byte-identical to before (regression test on a fixture run).

### UI-03: Jobs store
**Do:** `src/levbt/ui/jobs.py`: SQLite at `<jobs_dir>/jobs.db`, WAL, `busy_timeout`.
`jobs(job_id, verb, args_json, argv_json, status ∈ QUEUED|RUNNING|DONE|FAILED|CANCELLED,
pid, created, started, finished, exit_code, run_id, progress_path, log_path, last_step,
last_total, last_msg, eta_s)`, `job_events(job_id, ts, level, msg)`. Config: `jobs_dir`
default `./jobs`, `max_concurrent_jobs` default 1. Startup reconciliation: any RUNNING row
whose pid is dead → FAILED with reason `orphaned`.
**Done when:** two processes writing concurrently both succeed (integration test); orphan
reconciliation test; `/jobs/` added to `.gitignore` anchored.

### UI-04: Job supervisor
**Do:** `src/levbt/ui/supervisor.py`: queue honouring `max_concurrent_jobs`; spawn
`[sys.executable, "-m", "levbt.cli", verb, *argv]` with `CREATE_NEW_PROCESS_GROUP` on
Windows, `shell=False`; stdout+stderr → `<jobs_dir>/<job_id>.log`; background task tails the
progress JSONL into the job row; cancel = CTRL_BREAK, then terminate after a grace period
from config, then kill; status/exit code recorded either way.
**Done when:** fake long-running command can be launched, observed, cancelled; cancelled job
leaves no orphan process (asserted by pid check on Windows); killing the service mid-job
leaves the job row recoverable on restart (it keeps running or is marked orphaned — never
silently DONE).

### UI-05: Results reader + snapshot cache
**Do:** `src/levbt/ui/reader.py` (read-only DuckDB, parameterized SQL only) + `cache.py`:
on every successful read refresh an in-memory snapshot of the light tables (runs list,
metrics, data coverage); when the DB is write-locked, serve the snapshot with `stale=true`
and the lock-holder job id if known. Query helpers: runs list with filters, run detail,
equity (LTTB-downsampled to ≤2000 points, min/max envelope preserved), paginated trades,
opt trials, wf folds, regime slices, scenarios, mc percentiles, data coverage + gaps.
**Done when:** integration test spawns a writer holding the lock → every helper still
answers, flagged stale; a test greps the module for f-string/`%`/`+` SQL construction and
fails if found; downsampled series preserves the true min and max of each bucket.

### UI-06: HTTP API
**Do:** `src/levbt/ui/api/`. Read: `/api/runs` (filters: strategy, symbol, tf, kind, date
range, flags, tag, sort, page), `/api/runs/{id}`, `/api/runs/{id}/equity|trades|costs`,
`/api/compare?ids=`, `/api/opt/{id}/trials`, `/api/wf/{id}/folds`, `/api/regime/{id}`,
`/api/scenarios/{id}`, `/api/mc/{id}`, `/api/data/coverage`, `/api/strategies`.
Control: `GET /api/jobs`, `POST /api/jobs` (body = a discriminated pydantic union, one model
per whitelisted verb: backtest, data sync, data add, opt, wf, scenario run, mc trades,
mc paths, report — each field typed and range-checked; argv built from the model, never from
a raw string), `DELETE /api/jobs/{id}`, `GET /api/stream/jobs` (SSE: job status + progress),
`GET /api/jobs/{id}/log?tail=n`.
**Done when:** httpx tests cover every endpoint against a fixture DB; injection attempts
(`;`, `&&`, `../`, absolute path outside strategies dir, unknown verb) are all 422; SSE test
receives a progress event within 1s of a JSONL append.

### UI-07: **[HUMAN]** API review gate
**Stop.** I read the endpoint list and the job-request models before any page is built.
Changes are cheap now and expensive after eight templates depend on them.

---

## PHASE U1 — MONITORING PAGES

### UI-08: Dashboard
**Do:** `/` — running and queued jobs with live progress bar, elapsed, ETA, current stage
and a cancel button (SSE-driven, no polling); last 10 finished runs with key metrics; data
freshness per instrument (last bar age); disk usage of data/results/jobs; a warnings strip
listing runs carrying flags (`optimistic`, `mark_proxy`, `data_gap`, liquidations > 0) and
any job that failed since I last looked.
**Done when:** with a fake job emitting progress, the bar advances without a page reload;
cancel from the dashboard moves it to CANCELLED; warnings strip renders each flag class from
fixtures.

### UI-09: Jobs page
**Do:** `/jobs` — full history table (verb, args summary, status, duration, exit code,
resulting run_id link), live log tail (last N lines, follow toggle), progress detail,
relaunch-identical button (re-submits the same validated model), cancel.
**Done when:** log tail follows a growing file; relaunch produces an identical argv (test);
failed job shows the last stderr lines without the page erroring.

---

## PHASE U2 — RESULTS PAGES

### UI-10: Runs list
**Do:** `/runs` — filterable, sortable table: kind, strategy, symbol, tf, range, net P&L,
return %, Sharpe, Calmar, max DD, trades, liquidations, fees+funding as % of gross, flags,
seed, git sha, tag. Column presets per run kind, saved filters in localStorage, select 2–4 →
Compare. Row → run detail.
**Done when:** 10k fixture rows paginate and sort server-side under 300 ms; every displayed
column maps to a stored field (test asserts no derived value).

### UI-11: Run detail
**Do:** `/runs/{id}` — equity + drawdown with linked zoom; price chart with entry/exit
markers, stop line, liquidation line; paginated trade table (side, entry/exit, R, MAE/MFE,
bars held, fees, funding, liquidated); cost breakdown panel (gross → fees → slippage →
funding → net, always visible); monthly returns heatmap; MAE/MFE vs stop-distance scatter;
provenance block (config hash, strategy hash + source view, data snapshot id, seed, git sha,
flags); **Reproduce** button copying the exact CLI command; **Report** button launching
`levbt report <id>` as a job and linking the output when done.
**Done when:** renders for a BACKTEST and a WF_STITCHED fixture; every number on the page
traceable to a DuckDB row (test asserts the template context contains no computed field);
Reproduce output re-runs and yields an identical metrics row.

### UI-12: Compare
**Do:** `/compare?ids=` — 2–4 runs: normalized equity overlay, metric diff table with signed
deltas and best-per-row highlighting, param diff (only differing keys), cost diff, flag diff.
**Done when:** works across mixed run kinds and warns when comparing runs on different
symbols, timeframes or data snapshots.

### UI-13: Optimization explorer *(needs core TASK-23/25)*
**Do:** `/opt/{id}` — live trial stream while the sweep runs (from the jobs DB, not DuckDB);
objective vs trial index with running best; parallel-coordinates over the param space;
2-param heatmap with axis pickers; neighbourhood-robustness overlay; DSR / OOS-ratio /
cost-sensitivity panel; click a trial → its run detail. If the best trial's neighbourhood
score is below the config threshold, render an explicit overfit warning next to it.
**Done when:** live stream updates during a running sweep with DuckDB write-locked; heatmap
matches a hand-checked fixture grid; warning appears on a spiky fixture surface and not on a
smooth one.

### UI-14: Walk-forward, regimes, scenarios *(needs core TASK-24/26/27)*
**Do:** `/wf/{id}` fold timeline (IS/OOS bands), IS vs OOS objective per fold, param-drift
lines, stitched OOS equity. `/regime/{id}` metrics per regime label with trade counts.
`/scenarios/{id}` table across named windows vs full history.
**Done when:** each page renders from fixtures; fold OOS bands align with the stored fold
boundaries (test).

### UI-15: Monte Carlo *(needs core TASK-28/29/30)*
**Do:** `/mc/{id}` — percentile fan from `mc_percentiles`, histograms of final equity and max
DD with the real-history value marked, prob-of-ruin readout against the config threshold,
permutation p-value, leverage-stress table with the crossover leverage highlighted.
**Done when:** renders MC_TRADES, MC_PATHS and STRESS fixtures; the ruin threshold line comes
from config, not a literal.

---

## PHASE U3 — CONTROL + FINISH

### UI-16: Data page
**Do:** `/data` — per instrument/tf: coverage timeline with gaps visible, first/last bar,
rows, last sync, provider, credits spent; quality findings from `data_quality`; buttons that
launch `data add` / `data sync` / `data quality` / `data snapshot` as jobs; snapshot list with
the manifest hash and which runs used each.
**Done when:** gap fixture shows visible holes; each button creates the right job (argv test).

### UI-17: Strategies page
**Do:** `/strategies` — list `.py` files in the configured strategies dir with class name,
source hash, params, space, exits, sizing, and every past run of that hash; a **Backtest**
form (symbol, venue, tf, dates, equity, leverage, fill-at, seed, tag) and a **Sweep** form
(objective, constraints, search, n trials) that submit jobs. Read-only: never writes or edits
a strategy file.
**Done when:** a strategy whose file changed shows a new hash and is visually separated from
runs of the old hash; forms submit valid jobs; a path outside the strategies dir is rejected.

### UI-18: Notifications + polish
**Do:** Windows toast on job DONE/FAILED (optional dep; degrade to a log line if absent —
never a hard failure); consistent number formatting (2 dp money, bps costs, % returns);
empty states on every page; error boundary rendering the job log instead of a stack trace;
README section: start, ports, what the UI can and cannot do.
**Done when:** every page renders sensibly against an empty DB; toast path tested with the
dep absent.

---

## Execution order guardrails
- Phases strict; within a phase, tasks strict.
- After UI-07, stop: I review the API surface before templates are written.
- After UI-09, stop: I run one real multi-hour sweep and watch it through the dashboard end
  to end. Monitoring has to work before results pages get built — that is the whole point.
- Results pages get built only after the run kind they display exists in core.
- If a page needs a number that is not in DuckDB, stop and add it to core `metrics/`
  (TASK-20). Never compute it in the UI.
