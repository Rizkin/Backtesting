# FROZEN after TASK-02. Do not edit. Need a change → stop and ask.
"""Run metadata and the TASK-20 metrics record."""

from __future__ import annotations

from dataclasses import dataclass
from enum import StrEnum

from levbt.contracts.execution import Trade


class RunKind(StrEnum):
    BACKTEST = "BACKTEST"
    OPT_TRIAL = "OPT_TRIAL"
    WF_FOLD = "WF_FOLD"
    WF_STITCHED = "WF_STITCHED"
    SCENARIO = "SCENARIO"
    MC_TRADES = "MC_TRADES"
    MC_PATHS = "MC_PATHS"
    STRESS = "STRESS"


@dataclass(frozen=True, slots=True, kw_only=True)
class RunMeta:
    run_id: str
    kind: RunKind
    parent_run_id: str | None
    strategy_name: str
    strategy_hash: str
    config_hash: str
    data_snapshot_id: str
    seed: int
    git_sha: str
    flags: frozenset[str]


@dataclass(frozen=True, slots=True, kw_only=True)
class MaeMfeStats:
    """MAE/MFE in price units and as a multiple of stop distance."""

    mae_mean: float
    mae_median: float
    mfe_mean: float
    mfe_median: float
    mae_vs_stop_mean: float
    mfe_vs_stop_mean: float


@dataclass(frozen=True, slots=True, kw_only=True)
class Metrics:
    net_pnl: float
    net_pnl_pct_gross: float
    gross_pnl: float
    gross_pnl_pct_gross: float
    fees: float
    fees_pct_gross: float
    funding: float
    funding_pct_gross: float
    slippage: float
    slippage_pct_gross: float
    return_pct: float
    cagr: float
    sharpe: float
    sortino: float
    calmar: float
    max_dd: float
    max_dd_duration_bars: int
    ulcer_index: float
    win_rate: float
    profit_factor: float
    expectancy: float
    avg_r: float
    trades_per_day: float
    exposure_pct: float
    avg_leverage: float
    max_leverage: float
    liquidation_count: int
    max_consecutive_losers: int
    mae_mfe: MaeMfeStats
    worst_5_trades: tuple[Trade, ...]
    tail_ratio: float
    monthly_returns: tuple[tuple[str, float], ...]
