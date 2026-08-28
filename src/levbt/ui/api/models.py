"""Typed job request bodies. Argv is built from these fields, never from a raw string."""

from __future__ import annotations

import re
from datetime import date
from pathlib import Path
from typing import Annotated, Literal

from pydantic import BaseModel, Field, field_validator

from levbt.contracts.strategy import FillAt

_SAFE_TOKEN = re.compile(r"^[A-Za-z0-9_.:-]+$")
_SAFE_PATH = re.compile(r"^[A-Za-z0-9_./\\-]+$")
_INJECT = re.compile(r"[;&|`$]|&&|\.\.")


def _reject_inject(value: str) -> str:
    if _INJECT.search(value):
        raise ValueError("disallowed characters")
    return value


class StrategyRef(BaseModel):
    strategy: str

    @field_validator("strategy")
    @classmethod
    def _strategy_safe(cls, value: str) -> str:
        _reject_inject(value)
        if ":" not in value:
            raise ValueError("strategy must be path.py:ClassName")
        path_part, _, cls_name = value.partition(":")
        if not _SAFE_PATH.match(path_part.replace("\\", "/")):
            raise ValueError("unsafe strategy path")
        if not _SAFE_TOKEN.match(cls_name):
            raise ValueError("unsafe strategy class name")
        return value


def resolve_strategy_file(strategy: str, strategies_dir: Path) -> Path:
    path_part, _, _cls = strategy.partition(":")
    raw = Path(path_part)
    if raw.is_absolute():
        raise ValueError("absolute strategy path rejected")
    root = strategies_dir.resolve()
    resolved = (root / raw).resolve()
    if not str(resolved).startswith(str(root)):
        raise ValueError("strategy path escapes strategies dir")
    return resolved


class BacktestJob(StrategyRef):
    verb: Literal["backtest"] = "backtest"
    symbol: str
    venue: str
    tf: str
    start: date
    end: date
    equity: float = Field(default=1000.0, gt=0)
    leverage: float = Field(default=10.0, gt=0, le=20)
    fill_at: FillAt = FillAt.OPEN
    seed: int = 42
    tag: str | None = None

    @field_validator("symbol", "venue", "tf")
    @classmethod
    def _tokens(cls, value: str) -> str:
        _reject_inject(value)
        if not _SAFE_TOKEN.match(value):
            raise ValueError("unsafe token")
        return value

    def argv(self) -> list[str]:
        out = [
            "backtest",
            "--strategy",
            self.strategy,
            "--symbol",
            self.symbol,
            "--venue",
            self.venue,
            "--tf",
            self.tf,
            "--from",
            self.start.isoformat(),
            "--to",
            self.end.isoformat(),
            "--equity",
            str(self.equity),
            "--leverage",
            str(self.leverage),
            "--fill-at",
            self.fill_at.value,
            "--seed",
            str(self.seed),
        ]
        if self.tag:
            _reject_inject(self.tag)
            out.extend(["--tag", self.tag])
        return out


class DataSyncJob(BaseModel):
    verb: Literal["data_sync"] = "data_sync"

    def argv(self) -> list[str]:
        return ["data", "sync"]


class DataAddJob(BaseModel):
    verb: Literal["data_add"] = "data_add"
    venue: str
    symbol: str
    tf: str = "1m"
    start: date

    @field_validator("venue", "symbol", "tf")
    @classmethod
    def _tokens(cls, value: str) -> str:
        _reject_inject(value)
        if not _SAFE_TOKEN.match(value):
            raise ValueError("unsafe token")
        return value

    def argv(self) -> list[str]:
        return [
            "data",
            "add",
            self.venue,
            self.symbol,
            "--tf",
            self.tf,
            "--from",
            self.start.isoformat(),
        ]


class OptJob(StrategyRef):
    verb: Literal["opt"] = "opt"
    symbol: str
    tf: str
    start: date
    end: date
    search: Literal["optuna", "grid", "random"] = "optuna"
    n: int = Field(default=200, ge=1, le=100_000)
    objective: str = "calmar"
    max_dd: float | None = Field(default=None, gt=0, le=1)
    min_trades: int | None = Field(default=None, ge=0)

    @field_validator("symbol", "tf", "objective")
    @classmethod
    def _tokens(cls, value: str) -> str:
        _reject_inject(value)
        if not _SAFE_TOKEN.match(value):
            raise ValueError("unsafe token")
        return value

    def argv(self) -> list[str]:
        out = [
            "opt",
            "--strategy",
            self.strategy,
            "--symbol",
            self.symbol,
            "--tf",
            self.tf,
            "--from",
            self.start.isoformat(),
            "--to",
            self.end.isoformat(),
            "--search",
            self.search,
            "--n",
            str(self.n),
            "--objective",
            self.objective,
        ]
        if self.max_dd is not None:
            out.extend(["--constraint", f"max_dd={self.max_dd}"])
        if self.min_trades is not None:
            out.extend(["--constraint", f"min_trades={self.min_trades}"])
        return out


class WfJob(OptJob):
    verb: Literal["wf"] = "wf"  # type: ignore[assignment]

    def argv(self) -> list[str]:
        args = super().argv()
        args[0] = "wf"
        return args


class ScenarioRunJob(StrategyRef):
    verb: Literal["scenario_run"] = "scenario_run"
    set_path: str

    @field_validator("set_path")
    @classmethod
    def _set_path(cls, value: str) -> str:
        _reject_inject(value)
        if not _SAFE_PATH.match(value.replace("\\", "/")):
            raise ValueError("unsafe path")
        return value

    def argv(self) -> list[str]:
        return ["scenario", "run", self.strategy, "--set", self.set_path]


class McTradesJob(BaseModel):
    verb: Literal["mc_trades"] = "mc_trades"
    run_id: str
    n: int = Field(default=1000, ge=1, le=1_000_000)

    @field_validator("run_id")
    @classmethod
    def _run_id(cls, value: str) -> str:
        _reject_inject(value)
        if not _SAFE_TOKEN.match(value):
            raise ValueError("unsafe run_id")
        return value

    def argv(self) -> list[str]:
        return ["mc", "trades", self.run_id, "--n", str(self.n)]


class McPathsJob(StrategyRef):
    verb: Literal["mc_paths"] = "mc_paths"
    symbol: str
    tf: str
    gen: Literal["block", "garch", "gbm"] = "block"
    n: int = Field(default=1000, ge=1, le=100_000)
    horizon: str = "90d"

    @field_validator("symbol", "tf", "horizon")
    @classmethod
    def _tokens(cls, value: str) -> str:
        _reject_inject(value)
        if not _SAFE_TOKEN.match(value):
            raise ValueError("unsafe token")
        return value

    def argv(self) -> list[str]:
        return [
            "mc",
            "paths",
            self.strategy,
            "--symbol",
            self.symbol,
            "--tf",
            self.tf,
            "--gen",
            self.gen,
            "--n",
            str(self.n),
            "--horizon",
            self.horizon,
        ]


class ReportJob(BaseModel):
    verb: Literal["report"] = "report"
    run_id: str

    @field_validator("run_id")
    @classmethod
    def _run_id(cls, value: str) -> str:
        _reject_inject(value)
        if not _SAFE_TOKEN.match(value):
            raise ValueError("unsafe run_id")
        return value

    def argv(self) -> list[str]:
        return ["report", self.run_id]


_JobBody = (
    BacktestJob
    | DataSyncJob
    | DataAddJob
    | OptJob
    | WfJob
    | ScenarioRunJob
    | McTradesJob
    | McPathsJob
    | ReportJob
)
JobRequest = Annotated[_JobBody, Field(discriminator="verb")]
