# FROZEN after TASK-02. Do not edit. Need a change → stop and ask.
"""Strategy-facing specs: signals, exits, sizing, fill timing."""

from __future__ import annotations

from collections.abc import Mapping
from dataclasses import dataclass
from enum import StrEnum

import numpy as np
from numpy.typing import NDArray


class Side(StrEnum):
    LONG = "LONG"
    SHORT = "SHORT"
    FLAT = "FLAT"


class FillAt(StrEnum):
    OPEN = "open"
    CLOSE = "close"


class ExitKind(StrEnum):
    PCT = "PCT"
    ATR = "ATR"
    RR = "RR"
    CHANDELIER = "CHANDELIER"
    NONE = "NONE"


class SizingKind(StrEnum):
    RISK_USD = "RISK_USD"
    FIXED_FRACTION = "FIXED_FRACTION"
    KELLY_FRACTION = "KELLY_FRACTION"


@dataclass(frozen=True, slots=True)
class Signals:
    long_entry: NDArray[np.bool_]
    long_exit: NDArray[np.bool_]
    short_entry: NDArray[np.bool_]
    short_exit: NDArray[np.bool_]


@dataclass(frozen=True, slots=True)
class StopSpec:
    kind: ExitKind
    value: float


@dataclass(frozen=True, slots=True)
class TrailSpec:
    kind: ExitKind
    value: float


@dataclass(frozen=True, slots=True)
class TargetSpec:
    kind: ExitKind
    value: float


@dataclass(frozen=True, slots=True)
class SizingSpec:
    kind: SizingKind
    value: float
    lookback: int | None


@dataclass(frozen=True, slots=True, kw_only=True)
class StrategySpec:
    name: str
    params: Mapping[str, object]
    space: Mapping[str, object]
    exits: Mapping[str, StopSpec | TrailSpec | TargetSpec]
    sizing: SizingSpec
    allow_short: bool
    pyramiding_max: int
    fill_at: FillAt
    time_exit_bars: int | None
