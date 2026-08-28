# FROZEN after TASK-02. Do not edit. Need a change → stop and ask.
"""Market identifiers, instruments, and bar/funding records."""

from __future__ import annotations

from dataclasses import dataclass
from datetime import datetime
from enum import StrEnum
from typing import Final

# Seconds per Timeframe member. Data, not a computation — Timeframe.seconds is specified.
_TIMEFRAME_SECONDS: Final[dict[str, int]] = {
    "1m": 60,
    "5m": 300,
    "15m": 900,
    "1h": 3600,
    "4h": 14400,
    "1d": 86400,
}


class AssetClass(StrEnum):
    CRYPTO = "CRYPTO"
    EQUITY = "EQUITY"
    ETF = "ETF"
    FX = "FX"
    COMMODITY = "COMMODITY"
    INDEX = "INDEX"


class ProductType(StrEnum):
    PERP = "PERP"
    LEVERAGED_ETF = "LEVERAGED_ETF"
    FUTURES_MARGIN = "FUTURES_MARGIN"
    SPOT = "SPOT"


class Timeframe(StrEnum):
    M1 = "1m"
    M5 = "5m"
    M15 = "15m"
    H1 = "1h"
    H4 = "4h"
    D1 = "1d"

    @property
    def seconds(self) -> int:
        return _TIMEFRAME_SECONDS[self.value]


@dataclass(frozen=True, slots=True)
class Venue:
    code: str


@dataclass(frozen=True, slots=True)
class MarginTier:
    notional_floor: float
    notional_cap: float
    mm_rate: float
    mm_amount: float
    max_leverage: float


@dataclass(frozen=True, slots=True, kw_only=True)
class Instrument:
    venue: Venue
    symbol: str
    product_type: ProductType
    asset_class: AssetClass
    tick_size: float
    step_size: float
    min_notional: float
    contract_multiplier: float
    funding_interval_h: float | None
    mm_tiers: tuple[MarginTier, ...]
    leverage_cap: float
    expense_ratio: float | None
    session_calendar: str | None


@dataclass(frozen=True, slots=True)
class Bar:
    ts: datetime
    o: float
    h: float
    l: float  # noqa: E741  # OHLCV low; name is specified by TASK-02
    c: float
    v: float


@dataclass(frozen=True, slots=True)
class FundingEvent:
    ts: datetime
    rate: float


@dataclass(frozen=True, slots=True)
class DataRange:
    start: datetime
    end: datetime
    timeframe: Timeframe
