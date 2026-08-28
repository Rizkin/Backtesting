# FROZEN after TASK-02. Do not edit. Need a change → stop and ask.
"""Execution records: intents, fills, live position, closed trades, equity."""

from __future__ import annotations

from dataclasses import dataclass
from datetime import datetime
from enum import StrEnum

from levbt.contracts.strategy import Side


class FillReason(StrEnum):
    ENTRY = "ENTRY"
    EXIT_SIGNAL = "EXIT_SIGNAL"
    STOP = "STOP"
    TRAIL = "TRAIL"
    TARGET = "TARGET"
    LIQUIDATION = "LIQUIDATION"
    TIME = "TIME"
    END = "END"


@dataclass(frozen=True, slots=True, kw_only=True)
class OrderIntent:
    ts: datetime
    side: Side
    qty: float
    price: float
    reason: FillReason


@dataclass(frozen=True, slots=True, kw_only=True)
class Fill:
    ts: datetime
    side: Side
    qty: float
    price: float
    fee: float
    slippage: float
    reason: FillReason


@dataclass(frozen=True, slots=True, kw_only=True)
class Position:
    side: Side
    qty: float
    entry_price: float
    entry_ts: datetime
    leverage: float
    isolated_margin: float


@dataclass(frozen=True, slots=True, kw_only=True)
class Trade:
    entry: Fill
    exit: Fill
    pnl: float
    fees: float
    funding: float
    mae: float
    mfe: float
    bars_held: int
    r_multiple: float
    leverage: float
    liquidated: bool


@dataclass(frozen=True, slots=True, kw_only=True)
class EquityPoint:
    ts: datetime
    equity: float
    drawdown: float
    position_qty: float
    leverage: float
