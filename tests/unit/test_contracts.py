"""TASK-02: every frozen contract type is constructible."""

from __future__ import annotations

import dataclasses
import inspect
from datetime import UTC, datetime
from enum import Enum
from pathlib import Path

import numpy as np
import pytest

import levbt.contracts as contracts
from levbt.contracts import (
    AssetClass,
    Bar,
    DataRange,
    EquityPoint,
    ExitKind,
    Fill,
    FillAt,
    FillReason,
    FundingEvent,
    Instrument,
    MaeMfeStats,
    MarginTier,
    Metrics,
    OrderIntent,
    Position,
    ProductType,
    RunKind,
    RunMeta,
    Side,
    Signals,
    SizingKind,
    SizingSpec,
    StopSpec,
    StrategySpec,
    TargetSpec,
    Timeframe,
    Trade,
    TrailSpec,
    Venue,
)

_TS = datetime(2024, 1, 2, 15, 0, tzinfo=UTC)
_SRC = Path(__file__).resolve().parents[2] / "src" / "levbt" / "contracts"


def _fill(*, reason: FillReason, side: Side = Side.LONG) -> Fill:
    return Fill(
        ts=_TS,
        side=side,
        qty=1.0,
        price=30.0,
        fee=0.03,
        slippage=0.003,
        reason=reason,
    )


def _all_constructed() -> list[object]:
    venue = Venue("binanceusdm")
    tier = MarginTier(
        notional_floor=0.0,
        notional_cap=5_000.0,
        mm_rate=0.004,
        mm_amount=0.0,
        max_leverage=20.0,
    )
    instrument = Instrument(
        venue=venue,
        symbol="XAGUSDT",
        product_type=ProductType.PERP,
        asset_class=AssetClass.COMMODITY,
        tick_size=0.001,
        step_size=0.001,
        min_notional=5.0,
        contract_multiplier=1.0,
        funding_interval_h=8.0,
        mm_tiers=(tier,),
        leverage_cap=20.0,
        expense_ratio=None,
        session_calendar=None,
    )
    bar = Bar(_TS, 30.0, 30.5, 29.5, 30.2, 1_000.0)
    funding = FundingEvent(_TS, 0.0001)
    data_range = DataRange(_TS, datetime(2024, 1, 3, tzinfo=UTC), Timeframe.M15)
    signals = Signals(
        long_entry=np.array([True, False], dtype=np.bool_),
        long_exit=np.array([False, True], dtype=np.bool_),
        short_entry=np.array([False, False], dtype=np.bool_),
        short_exit=np.array([False, False], dtype=np.bool_),
    )
    stop = StopSpec(ExitKind.ATR, 2.0)
    trail = TrailSpec(ExitKind.CHANDELIER, 3.0)
    target = TargetSpec(ExitKind.RR, 2.0)
    none_stop = StopSpec(ExitKind.NONE, 0.0)
    pct_trail = TrailSpec(ExitKind.PCT, 0.02)
    pct_target = TargetSpec(ExitKind.PCT, 0.04)
    sizing = SizingSpec(SizingKind.RISK_USD, 10.0, None)
    kelly = SizingSpec(SizingKind.KELLY_FRACTION, 0.5, 50)
    frac = SizingSpec(SizingKind.FIXED_FRACTION, 0.2, None)
    spec = StrategySpec(
        name="EmaRsi",
        params={"ema_fast": 20},
        space={"ema_fast": (10, 40, 5)},
        exits={"stop": stop, "trail": trail, "target": target},
        sizing=sizing,
        allow_short=True,
        pyramiding_max=2,
        fill_at=FillAt.OPEN,
        time_exit_bars=48,
    )
    intent = OrderIntent(
        ts=_TS,
        side=Side.LONG,
        qty=1.0,
        price=30.0,
        reason=FillReason.ENTRY,
    )
    entry = _fill(reason=FillReason.ENTRY)
    exit_fill = _fill(reason=FillReason.STOP)
    position = Position(
        side=Side.LONG,
        qty=1.0,
        entry_price=30.0,
        entry_ts=_TS,
        leverage=10.0,
        isolated_margin=3.0,
    )
    flat = Position(
        side=Side.FLAT,
        qty=0.0,
        entry_price=0.0,
        entry_ts=_TS,
        leverage=0.0,
        isolated_margin=0.0,
    )
    trade = Trade(
        entry=entry,
        exit=exit_fill,
        pnl=-0.6,
        fees=0.06,
        funding=0.01,
        mae=0.4,
        mfe=0.2,
        bars_held=12,
        r_multiple=-0.5,
        leverage=10.0,
        liquidated=False,
    )
    liq_trade = Trade(
        entry=_fill(reason=FillReason.ENTRY, side=Side.SHORT),
        exit=_fill(reason=FillReason.LIQUIDATION, side=Side.SHORT),
        pnl=-3.0,
        fees=0.1,
        funding=0.0,
        mae=3.0,
        mfe=0.0,
        bars_held=2,
        r_multiple=-1.0,
        leverage=20.0,
        liquidated=True,
    )
    equity = EquityPoint(
        ts=_TS,
        equity=997.0,
        drawdown=0.003,
        position_qty=1.0,
        leverage=10.0,
    )
    meta = RunMeta(
        run_id="run-1",
        kind=RunKind.BACKTEST,
        parent_run_id=None,
        strategy_name="EmaRsi",
        strategy_hash="abc",
        config_hash="def",
        data_snapshot_id="snap-1",
        seed=42,
        git_sha="deadbeef",
        flags=frozenset({"mark_proxy"}),
    )
    mae_mfe = MaeMfeStats(
        mae_mean=0.4,
        mae_median=0.3,
        mfe_mean=0.5,
        mfe_median=0.4,
        mae_vs_stop_mean=0.8,
        mfe_vs_stop_mean=1.2,
    )
    metrics = Metrics(
        net_pnl=-0.66,
        net_pnl_pct_gross=-1.1,
        gross_pnl=0.6,
        gross_pnl_pct_gross=1.0,
        fees=0.06,
        fees_pct_gross=0.1,
        funding=0.01,
        funding_pct_gross=0.0167,
        slippage=0.003,
        slippage_pct_gross=0.005,
        return_pct=-0.066,
        cagr=-0.5,
        sharpe=-0.2,
        sortino=-0.3,
        calmar=-0.4,
        max_dd=0.05,
        max_dd_duration_bars=40,
        ulcer_index=0.02,
        win_rate=0.4,
        profit_factor=0.9,
        expectancy=-0.05,
        avg_r=-0.1,
        trades_per_day=2.0,
        exposure_pct=0.35,
        avg_leverage=8.0,
        max_leverage=10.0,
        liquidation_count=0,
        max_consecutive_losers=3,
        mae_mfe=mae_mfe,
        worst_5_trades=(trade,),
        tail_ratio=1.1,
        monthly_returns=(("2024-01", -0.02),),
    )
    extras = [_fill(reason=reason) for reason in FillReason]
    return [
        venue,
        tier,
        instrument,
        bar,
        funding,
        data_range,
        signals,
        stop,
        trail,
        target,
        none_stop,
        pct_trail,
        pct_target,
        sizing,
        kelly,
        frac,
        spec,
        intent,
        entry,
        exit_fill,
        position,
        flat,
        trade,
        liq_trade,
        equity,
        meta,
        mae_mfe,
        metrics,
        *extras,
    ]


def test_timeframe_seconds() -> None:
    assert Timeframe.M1.seconds == 60
    assert Timeframe.M5.seconds == 300
    assert Timeframe.M15.seconds == 900
    assert Timeframe.H1.seconds == 3600
    assert Timeframe.H4.seconds == 14400
    assert Timeframe.D1.seconds == 86400


def test_run_kind_includes_backtest() -> None:
    assert RunKind.BACKTEST.value == "BACKTEST"
    names = {k.name for k in RunKind}
    assert names == {
        "BACKTEST",
        "OPT_TRIAL",
        "WF_FOLD",
        "WF_STITCHED",
        "SCENARIO",
        "MC_TRADES",
        "MC_PATHS",
        "STRESS",
    }


def test_dataclasses_are_frozen() -> None:
    bar = Bar(_TS, 1.0, 1.0, 1.0, 1.0, 0.0)
    with pytest.raises(dataclasses.FrozenInstanceError):
        bar.o = 2.0  # type: ignore[misc]


def test_every_public_type_is_constructed() -> None:
    instances = _all_constructed()
    constructed_types: set[type[object]] = {type(obj) for obj in instances}
    for name, obj in inspect.getmembers(contracts):
        if name.startswith("_") or not inspect.isclass(obj):
            continue
        if obj.__module__ is None or not obj.__module__.startswith("levbt.contracts"):
            continue
        if issubclass(obj, Enum):
            assert list(obj), f"enum {name} has no members"
            continue
        if dataclasses.is_dataclass(obj):
            assert obj in constructed_types, f"{name} was never constructed"


@pytest.mark.parametrize("path", sorted(_SRC.glob("*.py")), ids=lambda p: p.name)
def test_frozen_header(path: Path) -> None:
    text = path.read_text(encoding="utf-8")
    assert text.startswith("# FROZEN after TASK-02."), path.name
