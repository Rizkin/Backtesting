# CURSOR_PLAN — levbt — execute top to bottom, one task per session

Read `.cursor/rules/levbt.mdc` first. Do not start a task until the previous one's "Done when" is fully
green. Tasks marked **[HUMAN]** need input from me before you start — ask, don't invent.

Target: standalone research backtester for leveraged products, on my Windows laptop.
Strategies are Python classes I write, as-is. Data from many sources into one local
Parquet + DuckDB store. Optimization, walk-forward, regime slices, scenarios, Monte Carlo
(synthetic price paths AND trade resampling). Every result lands in DuckDB.

---

## PHASE 0 — SCAFFOLD

### TASK-01: Repo + tooling
**Do:** pyproject.toml (python 3.12, managed by `uv`, `numpy>=2`; NO pandas-ta, NO TA-Lib —
indicators are in-house, TASK-13); ruff, `mypy --strict`, pytest, hypothesis; poethepoet
tasks `lint`, `typecheck`, `test`, `check` (= all three). Source lives under `src/levbt/`
(package `levbt`, subpackages per the rules-file layout, `__init__.py`s). Runtime artifact
dirs live at repo root and are NOT packages: `/data/`, `/results/`, `/reports/` — `.gitignore`
entries anchored with a leading slash (`/data/`, `/results/`, `/reports/`, `.env`, `.venv/`)
so `src/levbt/data/` and `src/levbt/results/` are never ignored. `.env.example`. README stub:
Windows setup (`winget install astral-sh.uv`, `uv sync`, `uv run poe check`).
**Done when:** from PowerShell, `uv sync` then `uv run poe check` is green on the empty
skeleton; `git check-ignore src/levbt/data/__init__.py` returns nothing, `git check-ignore
data/x` matches.

### TASK-02: contracts/
**Do:** Frozen dataclasses/enums, no logic.
- `contracts/market.py`: Venue, AssetClass, ProductType {PERP, LEVERAGED_ETF, FUTURES_MARGIN,
  SPOT}, Timeframe {1m,5m,15m,1h,4h,1d} with `.seconds`, MarginTier(notional_floor,
  notional_cap, mm_rate, mm_amount, max_leverage), Instrument(venue, symbol, product_type,
  asset_class, tick_size, step_size, min_notional, contract_multiplier, funding_interval_h |
  None, mm_tiers: tuple[MarginTier, ...], leverage_cap, expense_ratio | None, session_calendar
  | None), Bar(ts,o,h,l,c,v), FundingEvent(ts, rate), DataRange(start, end, timeframe).
- `contracts/strategy.py`: Side, Signals(long_entry, long_exit, short_entry, short_exit —
  bool arrays), StopSpec / TrailSpec / TargetSpec(kind ∈ {PCT, ATR, RR, CHANDELIER, NONE},
  value), SizingSpec(kind ∈ {RISK_USD, FIXED_FRACTION, KELLY_FRACTION}, value, lookback),
  StrategySpec(name, params, space, exits, sizing, allow_short, pyramiding_max, fill_at,
  time_exit_bars | None).
- `contracts/execution.py`: OrderIntent, Fill(ts, side, qty, price, fee, slippage, reason ∈
  {ENTRY, EXIT_SIGNAL, STOP, TRAIL, TARGET, LIQUIDATION, TIME, END}), Position, Trade (closed
  round trip: entry/exit fills, pnl, fees, funding, mae, mfe, bars_held, r_multiple,
  leverage, liquidated: bool), EquityPoint(ts, equity, drawdown, position_qty, leverage).
- `contracts/results.py`: RunKind {BACKTEST, OPT_TRIAL, WF_FOLD, WF_STITCHED, SCENARIO,
  MC_TRADES, MC_PATHS, STRESS}, RunMeta(run_id, kind, parent_run_id | None, strategy_name,
  strategy_hash, config_hash, data_snapshot_id, seed, git_sha, flags: frozenset[str]),
  Metrics (fields exactly as TASK-20).
**Done when:** mypy strict clean; a unit test constructs every type; file header says FROZEN.

### TASK-03: config/
**Do:** pydantic-settings. Fields: data_dir (default `./data`), results_db (default
`./results/levbt.duckdb`), reports_dir (default `./reports`) — all runtime artifacts resolve
through these, never through package-relative paths; per-product defaults per the rules
file (leverage_default=10, leverage_cap=20, margin_mode=ISOLATED, fee_maker_bps=2,
fee_taker_bps=5, slippage_model=fixed, slippage_bps=1, liq_fee_bps, fallback_mm_tiers),
fill_at=open, pyramiding_max=1, ruin_threshold_pct=50, wf defaults (mode=rolling, is_bars,
oos_bars), mc defaults (n_paths=1000, block_len=None→sqrt(n), seed=42), optuna defaults
(n_trials=200, n_jobs=-1), provider settings (venue whitelist, budgets, keys from env).
**Done when:** loads from .env.example; test asserts every default; unknown keys rejected.

---

## PHASE 1 — DATA

### TASK-04: Provider protocol + registry
**Do:** `data/providers/base.py`: Protocol with `capabilities()` (asset classes, timeframes,
has_funding, has_mark, max_history, credit_cost_per_call), `fetch_ohlcv(symbol, tf, start,
end)`, `fetch_funding`, `fetch_mark_ohlcv`, `fetch_instrument(symbol) -> Instrument`;
pagination, rate limiting, retry with backoff built into a shared base. Standard frame
schema: `ts`(UTC) `o h l c v` [+ `quote_volume`, `trades`] validated by an in-house validator
(no new dep): tz-aware, sorted, unique ts, l ≤ o,c ≤ h. Registry by provider name; each
catalog instrument records its provider.
**Done when:** a fake provider in tests satisfies the Protocol; validator rejects tz-naive,
unsorted, duplicate and l>h frames.

### TASK-05: Binance public data provider (free)
**Do:** `data/providers/binance_vision.py`: bulk zips from data.binance.vision for USDM
futures and spot — klines, markPriceKlines, fundingRate, monthly first then daily for the
tail, REST fallback for the last hours; CHECKSUM verification; resumable. exchangeInfo +
leverageBracket → Instrument with mm_tiers (cite the doc URL in a `# ref:` comment).
**Done when:** recorded-fixture tests decode each file type; fixture instrument parsed with
tiers; `scripts/smoke_binance.py` (not a test) pulls one day of XAGUSDT 1m + funding.

### TASK-06: CCXT provider (free, many venues)
**Do:** `data/providers/ccxt_provider.py`: generic over ccxt — OHLCV pagination,
`fetchFundingRateHistory` where `exchange.has` says so, market metadata → Instrument
(precision → tick/step, limits → min_notional, `fetchLeverageTiers` where supported).
Venue whitelist from config.
**Done when:** recorded fixtures for two venues (binanceusdm + one of bybit/hyperliquid);
capabilities mirror `exchange.has`.

### TASK-07: yfinance provider (free equities / ETF / FX / commodities)
**Do:** `data/providers/yfinance_provider.py`: daily + intraday within yfinance limits
(chunked requests); adjusted vs unadjusted explicit in config; a configurable list of
leveraged-ETF tickers → product_type LEVERAGED_ETF with expense ratio from `info` when
present, else config (placeholders TQQQ, SQQQ, AGQ, ZSL — I confirm); everything else SPOT.
Session calendar from exchange metadata.
**Done when:** fixture tests; adjusted and unadjusted paths both covered; LEVERAGED_ETF
instruments carry expense_ratio.

### TASK-08: **[HUMAN]** Paid / credit-based providers
**Human provides:** which paid APIs (e.g. Polygon, Tiingo, Databento, CryptoCompare,
Coinalyze), plan limits, keys in `.env`.
**Do:** one module per API following TASK-04; a budget guard (max calls / credits per sync
from config) that stops the sync cleanly; credits spent logged to `sync_log`.
**Done when:** fixture tests per provider; budget-guard test; grep proves no key exists
outside env.

### TASK-09: Store (Parquet + DuckDB catalog)
**Do:** `src/levbt/data/store/`: Hive-partitioned Parquet under `config.data_dir` —
`<data_dir>/parquet/venue=…/symbol=…/tf=…/year=…/month=…/part.parquet`; DuckDB
`<data_dir>/market.duckdb` with views `ohlcv`, `mark_ohlcv`, `funding` over the parquet
(`hive_partitioning=true`) and tables `instruments`, `sync_log(provider, symbol, tf, range,
rows, credits, started, finished, status)`, `data_snapshot(id, created_at, manifest_hash)`.
Upsert dedupes on (venue, symbol, tf, ts). `snapshot()` hashes the manifest (files + row
counts + min/max ts) → snapshot id stamped on every run.
**Done when:** syncing the same range twice → zero duplicates; snapshot id stable on
identical rerun and changes when one row changes.

### TASK-10: Sync orchestrator + data CLI
**Do:** `levbt data add <venue> <symbol> --tf 1m --from 2019-01-01` (registers instrument,
fetches), `levbt data sync` (incremental for all registered), `levbt data status` (symbol,
tf, first, last, rows, gaps, last sync), `levbt data snapshot`. Concurrency per provider
within its rate limit; Ctrl-C safe; resumes without re-downloading completed partitions.
**Done when:** status renders; interrupted sync resumes correctly (fake-provider test);
per-provider concurrency respected (test).

### TASK-11: Resampler + multi-timeframe alignment
**Do:** `data/resample.py`: base tf → any higher tf (correct OHLCV aggregation, UTC
boundaries, session calendar for equities). `data/mtf.py`: `align(low_df, high_df)` exposes
higher-tf columns shifted so a row only sees higher-tf bars that have closed at or before
the row's ts.
**Done when:** known 1m fixture → exact 5m/1h/1d; alignment test: no row can see a
higher-tf bar whose close > row ts.

### TASK-12: Data quality
**Do:** `data/quality.py`: missing bars per tf/calendar, duplicates, zero/negative prices,
volume anomalies, spikes (|return| > k·rolling σ, k from config), funding gaps. Findings →
`data_quality` table. `levbt data quality <symbol>` prints a report.
**Done when:** fixture with injected defects → every defect class found; clean fixture →
zero findings.

---

## PHASE 2 — STRATEGY API

### TASK-13: Indicators
**Do:** `src/levbt/indicators/` written in-house on numpy/pandas only (pandas-ta is
numpy-2-incompatible and unmaintained; TA-Lib needs a native build — neither is a dependency):
EMA (`ewm(span, adjust=False)`), SMA, RSI / ATR / ADX with Wilder smoothing, Bollinger,
Keltner, Donchian, VWAP (session-reset where a calendar exists), realized vol, rolling
z-score, percentile rank, pivots, `cross_above(a, b)` / `cross_below`. All return series
aligned to input, NaN warmup, past-only windows. `warmup_bars(...)` computed per strategy so
the engine skips warmup. Exposed to strategies as `from levbt import ind`.
**Done when:** each indicator pinned on a ≤20-bar hand-computed table from the textbook
definition (Wilder's worked examples for RSI/ATR/ADX) committed in the test file; optional
parity test against TA-Lib that auto-skips when TA-Lib is not installed; shift test:
appending future bars never changes past values.

### TASK-14: Strategy base class — THIS exact API, do not redesign it
**Do:** `strategy/base.py`. I write strategies like this and nothing more:

```python
from levbt.strategy import Strategy, Signals, Stop, Trail, Target, Sizing
from levbt import ind

class EmaRsi(Strategy):
    params = dict(ema_fast=20, ema_slow=50, rsi_len=14, rsi_buy=35, rsi_sell=65)
    # optional; (lo, hi, step) for numeric, list for categorical — used by opt/
    space  = dict(ema_fast=(10, 40, 5), ema_slow=(40, 120, 10), rsi_buy=(20, 45, 5))
    exits  = dict(stop=Stop.atr(2.0), trail=Trail.atr(3.0), target=Target.rr(2.0))
    sizing = Sizing.risk_usd(10)   # or Sizing.fixed_fraction(0.2) / Sizing.kelly(0.5, lookback=50)
    allow_short = True
    pyramiding_max = 2

    def indicators(self, df):
        df["ema_f"] = ind.ema(df.close, self.p.ema_fast)
        df["ema_s"] = ind.ema(df.close, self.p.ema_slow)
        df["rsi"]   = ind.rsi(df.close, self.p.rsi_len)
        df["atr"]   = ind.atr(df, 14)
        h1 = self.data("1h")                     # higher tf, already lookahead-safe
        df["h1_up"] = ind.ema(h1.close, 50) > ind.ema(h1.close, 200)

    def signals(self, df) -> Signals:
        return Signals(
            long_entry  = (df.ema_f > df.ema_s) & (df.rsi < self.p.rsi_buy) & df.h1_up,
            long_exit   = df.close < df.ema_f,
            short_entry = (df.ema_f < df.ema_s) & (df.rsi > self.p.rsi_sell) & ~df.h1_up,
            short_exit  = df.close > df.ema_f,
        )
```

Rules: `self.p` = params merged with overrides (attribute access); `df` is a copy of the
instrument frame at the run timeframe; `Signals` accepts bool Series/arrays, NaN → False;
`Stop.pct/atr`, `Trail.pct/atr/chandelier`, `Target.pct/rr`, `Stop.none()`; optional hooks
`on_bar(state) -> None` for stateful logic and `stop_price(df, i, side) -> float` for custom
stops; `time_exit_bars` optional. Strategy source (via `inspect.getsource`) is hashed into
RunMeta. Loader: `levbt ... --strategy path/to/file.py:EmaRsi`.
**Done when:** the example above runs through a stub engine; hash changes when the file
changes; mypy strict clean; a strategy missing `signals` fails with a clear message.

### TASK-15: Lookahead detector
**Do:** `strategy/lookahead.py`: run `indicators`+`signals` on `data[:t]` and on full data;
assert equality up to `t` for random `t` (hypothesis). AST scan flags `shift(-n)`,
`iloc[i+…]`, `.tail`, `.max()/.min()` over the full column inside `signals` as warnings.
**Done when:** a deliberately leaky fixture strategy fails; the TASK-14 example passes.

---

## PHASE 3 — ENGINE

### TASK-16: Product models
**Do:** `engine/products/perp.py` (isolated margin: `liq_price(entry, qty, side, leverage,
tiers)` using Binance's published formula with maintenance amount — cite URL; `margin_required`;
`funding_pnl(position, rate)`; liquidation fee), `engine/products/leveraged_etf.py`
(daily-reset L× synthetic from an underlying series: `r_etf = L·r_under − expense/252 −
borrow/252`; OR pass-through when the ETF's own prices are stored; no liquidation; short
borrow cost param). Pure functions, no state.
**Done when:** liq price pinned on 5 hand-computed cases incl. a tier boundary; funding sign
test (positive rate debits longs, credits shorts); 3× ETF on a +10%/−10% two-day path
reproduces the known decay number.

### TASK-17: Exits + sizing
**Do:** `engine/exits.py`: fixed % stop, ATR stop, trailing (%, ATR, chandelier), target (%,
RR vs stop distance), time exit, signal exit; per-bar resolution follows the rules-file
pessimistic rule; trail ratchets only on closed bars. `engine/sizing.py`: risk_usd ÷ stop
distance, fixed fraction of equity, fractional Kelly from rolling closed-trade stats
(lookback, floor 0, cap at leverage cap); then min(rule, leverage_cap·equity/price),
tick/step quantization, min_notional check; rejections logged with reason.
**Done when:** table tests per exit kind and per sizing kind; pessimistic ordering tests
(stop+target → stop; gap through stop → open fill; open beyond liq → liquidation); Kelly
never exceeds cap and is 0 when edge ≤ 0.

### TASK-18: Fill simulator
**Do:** `engine/fills.py`: entry at next open (default) or close; slippage models fixed bps |
bps + half-spread (if spread columns exist) | volume impact k·(qty/bar_volume); maker/taker
fee by order type; stops/liquidation checked on mark bars when present else last, via
high/low touch; bars adjacent to a data gap → no fills + warning flag.
**Done when:** fixture path + intents → exact expected fills/fees/slippage; gap test.

### TASK-19: Bar loop + run
**Do:** `engine/run.py`: `run(strategy, instrument, data, cfg, seed) -> RunResult`. Warmup
skip → vectorized signals → ONE bar loop over numpy arrays handling position state,
pyramiding, exits, funding at funding timestamps, liquidation, mark-to-market equity on close
(and on mark if present), `on_bar` hook. Single implementation for every run kind.
**Done when:** end-to-end on an XAGUSDT fixture; property tests: isolated-mode equity never
< 0; no open position without a live stop when a stop is configured; identical output over 3
reruns; every trade's pnl == Σ fills − fees − funding within 1e-9; total funding == Σ funding
events × position at each event.

### TASK-20: Metrics
**Do:** `metrics/`: net pnl, gross pnl, fees, funding, slippage (each as $ and % of gross),
return %, CAGR, Sharpe and Sortino (bar-frequency-aware annualization), Calmar, max DD +
duration, ulcer index, win rate, profit factor, expectancy, avg R, trades/day, exposure %,
avg and max leverage used, liquidation count, max consecutive losers, MAE/MFE stats vs stop
distance, worst 5 trades, tail ratio, monthly returns table.
**Done when:** pinned on a synthetic trade list with hand-computed answers; annualization
test across 1m/1h/1d gives consistent Sharpe for the same daily-equivalent series.

### TASK-21: Results DB
**Do:** `src/levbt/results/`: DuckDB at `config.results_db` (default `./results/levbt.duckdb`).
Tables: `runs` (RunMeta + flags + started/
finished), `params(run_id, key, value)`, `metrics(run_id, name, value)`, `trades`, `fills`,
`equity(run_id, ts, equity, drawdown, position_qty, leverage)`, `opt_trials`, `wf_folds`,
`mc_summary`, `mc_percentiles(run_id, step, p05, p25, p50, p75, p95)` (never every path),
`regime_labels`, `scenarios`, `data_quality_snapshot`. Batched writes via pyarrow; readers
return DataFrames. Idempotent schema migration.
Connection discipline (DuckDB allows one writer OR many readers per file): open read-write,
write the batch, close. NEVER hold a write connection open across a whole run, sweep or MC
job — commit per run, and for `opt` per N trials (config, default 10). A long-held write lock
makes every other process unable to open the file at all, including the UI.
CLI (this is where a backtest first becomes runnable): `levbt backtest --strategy f.py:Cls
--symbol XAGUSDT --venue binanceusdm --tf 15m --from --to [--equity 1000] [--leverage 10]
[--fill-at open|close] [--seed 42] [--tag note]` → loads the instrument + bars from the data
store, calls TASK-19 `run(...)`, persists a BACKTEST run, prints the TASK-20 metrics table
and the new run_id. Also `levbt runs ls | show <id> | diff <a> <b>`. Every later verb (`opt`,
`wf`, `scenario`, `mc`) reuses this same load → `run(...)` → persist path; no second code
path.
**Done when:** run → persist → read back equals in-memory result; migration runs twice
cleanly; `diff` prints metric deltas for two fixture runs; `levbt backtest` on the XAGUSDT
fixture emits a run_id whose stored metrics equal the in-process `run(...)` result, and
rerunning with the same seed produces byte-identical stored output.

---

## PHASE 4 — OPTIMIZATION

### TASK-22: Objectives + constraints
**Do:** `opt/objectives.py` registry: net_pnl, sharpe, sortino, calmar, pnl_over_maxdd,
custom callable. Constraints: max_dd ≤ x, min_trades ≥ n, liquidations == 0, prob_ruin ≤ p
(wired in TASK-28). Infeasible → score −inf with reason string persisted.
**Done when:** unit test per objective/constraint; penalty composition tested.

### TASK-23: Search
**Do:** `opt/search.py`: grid, random, Optuna TPE with pruning on min_trades; explicit seeds;
joblib process pool (spawn, `__main__` guard); every trial persisted to `opt_trials`
(params, metrics, objective, duration) as it finishes; resume from DB after interruption.
`levbt opt --strategy f.py:Cls --symbol XAGUSDT --tf 15m --from --to --search optuna --n 500
--objective calmar --constraint max_dd=0.3 --constraint min_trades=100`.
**Done when:** grid over 2 params equals brute force on a fixture; Optuna resumes after a
kill with no duplicated trials; parallel results identical to serial.

### TASK-24: Walk-forward
**Do:** `walkforward/`: anchored and rolling; IS/OOS windows in bars or days; re-optimize per
fold via TASK-23; stitched OOS equity persisted as a WF_STITCHED run with folds as
WF_FOLD children; report IS vs OOS degradation per fold and a param-drift table.
`levbt wf ...` with the same flags as `opt`.
**Done when:** 3-fold fixture with a known optimum drift; test proves stitched OOS equity is
built only from OOS-window fills.

### TASK-25: Robustness stats
**Do:** `opt/robustness.py`: parameter-surface neighbourhood score (mean objective of ±1-step
neighbours ÷ peak), deflated Sharpe ratio (trial count, skew, kurtosis — cite Bailey & López
de Prado), OOS/IS ratio, cost sensitivity (rerun best params at 1.5× and 2× costs).
Optional flag: PBO via CSCV. `levbt opt robustness <opt_run_id>`.
**Done when:** DSR pinned to a hand-computed example; neighbourhood score ranks a smooth
fixture surface above a spiky one; cost-sensitivity table generates.

---

## PHASE 5 — REGIMES + SCENARIOS

### TASK-26: Regime labels
**Do:** `regime/`: per-bar labels — trend {UP, DOWN, CHOP} from ADX + EMA slope, volatility
tercile from realized-vol percentile over a lookback, funding regime for perps {NEG, LOW,
HIGH, EXTREME}; combined label → `regime_labels`. `levbt regime <run_id>` slices any run's
metrics per regime. Regime-conditional optimization = TASK-23 restricted to bars carrying a
label; report only, never auto-applied.
**Done when:** fixture with designed regimes labels correctly; per-regime trade counts sum to
the run total.

### TASK-27: **[HUMAN]** Scenario library
**Human provides:** named historical windows as YAML (e.g. 2020-03 crash, 2022 bear, silver
squeeze windows, chop stretches) with symbol, start, end, tags.
**Do:** `scenarios/`: YAML schema + validation; `levbt scenario run f.py:Cls --set
scenarios.yaml` → SCENARIO runs plus a comparison table across scenarios and vs the
full-history run.
**Done when:** schema tests; runs over fixture windows; comparison table generates.

---

## PHASE 6 — MONTE CARLO

### TASK-28: Trade-sequence resampling
**Do:** `mc/trades.py`: from a run's closed trades — (a) bootstrap with replacement, (b) order
shuffle, (c) drop-k% random trades, (d) random start offset; N paths; distributions of final
equity, max DD, longest DD, prob of ruin (equity < ruin_threshold_pct of start, or any
liquidation); percentile fan → `mc_percentiles`, summary → `mc_summary`; feeds the prob_ruin
constraint in TASK-22. `levbt mc trades <run_id> --n 10000`.
**Done when:** pinned on a tiny trade list with an analytically known bootstrap mean; same
seed → identical output.

### TASK-29: Synthetic price paths ("random future")
**Do:** `mc/paths.py` generators on log returns of the run tf: stationary block bootstrap
(block_len default √n), GARCH(1,1) with Student-t innovations fitted via `arch`, GBM with
fitted drift/vol. OHLC synthesized by sampling historical (o,h,l)−c relative shapes
conditioned on |return| decile; funding series bootstrapped from history for perps; mark =
last + sampled basis noise. Runs the strategy on every path through TASK-19; outputs as
TASK-28 plus a distribution for every metric; permutation p-value (real-history objective vs
distribution on synthetic paths). `levbt mc paths f.py:Cls --symbol --tf --gen block --n 1000
--horizon 90d`.
**Done when:** generated paths reproduce historical mean, vol, kurtosis and autocorrelation
of |returns| within tolerance (test); 100% of bars satisfy l ≤ o,c ≤ h; same seed → identical.

### TASK-30: Ruin + leverage stress
**Do:** `mc/stress.py`: for leverage ∈ {2,3,5,10,15,20} rerun TASK-28 and TASK-29 summaries;
table of prob_ruin, median final equity, P95 max DD, liquidation rate per leverage; flag the
leverage where prob_ruin crosses the config threshold. STRESS run kind. Report only, no
auto-selection.
**Done when:** monotonicity test: prob_ruin non-decreasing in leverage on the fixture; table
generates.

---

## PHASE 7 — REPORTS, UI, PERFORMANCE

### TASK-31: Reports
**Do:** `report/`: reads DuckDB only. Markdown + PNG (matplotlib): equity / drawdown /
underwater, trade scatter (R vs bars held), MAE/MFE, monthly heatmap, param heatmaps (opt),
WF fold chart, regime table, scenario table, MC fan + histograms, leverage-stress table.
Optional `--tearsheet` flag → quantstats HTML (add dep only behind the flag).
`levbt report <run_id>` → `reports/<run_id>/`.
**Done when:** report generates for every run kind from fixtures; every figure has title,
axes labels and a run_id footer.

### TASK-32: Results browser — SUPERSEDED
Streamlit is dropped. The UI is its own plan: `CURSOR_PLAN_UI.md` + rules
`.cursor/rules/levbt-ui.mdc`. Do not build a UI from this file. Skip to TASK-33.

### TASK-33: Performance
**Do:** profile the TASK-19 loop; add a numba path (optional dep) for the state loop;
must be bit-identical to the pure path (parity test on 3 fixtures); `scripts/bench.py`
prints bars/sec; check process-pool utilization during `opt`.
**Done when:** parity green; benchmark prints; `opt --n 500` on 2 years of 1m data
finishes within the budget I set after seeing the first benchmark.

### TASK-34: Extensions — only if I ask
FUTURES_MARGIN product with roll cost; cross-margin mode; multi-instrument portfolio runs;
Freqtrade strategy exporter (so a proven strategy can move to the VPS bot without a hand
port). Nothing in this task starts without an explicit request.

---

## Execution order guardrails
- Phases are strict. Within a phase, tasks are strict.
- After TASK-14, stop: I write one real strategy against the API before Phase 3 starts.
  If the API needs to change, it changes then — not after the engine exists.
- After TASK-21, stop: I run `levbt backtest` on real history and check the numbers by hand
  before any optimization code exists.
- After TASK-25, stop: robustness report to me before regimes/MC.
- Nothing here touches the VPS. No Docker, no systemd, no Telegram, no exchange keys.
