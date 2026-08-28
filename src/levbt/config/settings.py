"""Runtime configuration. Artifact paths resolve only through these fields."""

from __future__ import annotations

from enum import StrEnum
from functools import lru_cache
from pathlib import Path

from pydantic import Field, field_validator
from pydantic_settings import BaseSettings, SettingsConfigDict

from levbt.contracts.market import MarginTier
from levbt.contracts.strategy import FillAt


class MarginMode(StrEnum):
    ISOLATED = "ISOLATED"


class SlippageModel(StrEnum):
    FIXED = "fixed"
    BPS_SPREAD = "bps_spread"
    VOLUME_IMPACT = "volume_impact"


class WfMode(StrEnum):
    ROLLING = "rolling"
    ANCHORED = "anchored"


def default_fallback_mm_tiers() -> tuple[MarginTier, ...]:
    # Fallback when the instrument catalog has no leverageBracket row.
    return (
        MarginTier(
            notional_floor=0.0,
            notional_cap=10_000.0,
            mm_rate=0.005,
            mm_amount=0.0,
            max_leverage=20.0,
        ),
        MarginTier(
            notional_floor=10_000.0,
            notional_cap=50_000.0,
            mm_rate=0.01,
            mm_amount=50.0,
            max_leverage=15.0,
        ),
        MarginTier(
            notional_floor=50_000.0,
            notional_cap=1_000_000_000.0,
            mm_rate=0.025,
            mm_amount=500.0,
            max_leverage=10.0,
        ),
    )


class Settings(BaseSettings):
    model_config = SettingsConfigDict(
        env_file=".env",
        env_file_encoding="utf-8",
        extra="forbid",
        env_prefix="LEVBT_",
    )

    data_dir: Path = Path("./data")
    results_db: Path = Path("./results/levbt.duckdb")
    reports_dir: Path = Path("./reports")
    jobs_dir: Path = Path("./jobs")
    strategies_dir: Path = Path("./strategies")

    leverage_default: float = 10.0
    leverage_cap: float = 20.0
    margin_mode: MarginMode = MarginMode.ISOLATED
    fee_maker_bps: float = 2.0
    fee_taker_bps: float = 5.0
    slippage_model: SlippageModel = SlippageModel.FIXED
    slippage_bps: float = 1.0
    liq_fee_bps: float = 50.0
    fallback_mm_tiers: tuple[MarginTier, ...] = Field(default_factory=default_fallback_mm_tiers)

    fill_at: FillAt = FillAt.OPEN
    pyramiding_max: int = 1
    ruin_threshold_pct: float = 50.0

    wf_mode: WfMode = WfMode.ROLLING
    wf_is_bars: int = 43_200
    wf_oos_bars: int = 10_080

    mc_n_paths: int = 1000
    mc_block_len: int | None = None
    mc_seed: int = 42

    optuna_n_trials: int = 200
    optuna_n_jobs: int = -1
    opt_commit_every: int = 10

    max_concurrent_jobs: int = 1
    job_cancel_grace_s: float = 5.0

    venue_whitelist: tuple[str, ...] = (
        "binanceusdm",
        "binance",
        "bybit",
        "hyperliquid",
    )
    provider_credit_budget: int | None = None

    polygon_api_key: str = ""
    tiingo_api_key: str = ""
    databento_api_key: str = ""
    cryptocompare_api_key: str = ""
    coinalyze_api_key: str = ""

    @field_validator("venue_whitelist", mode="before")
    @classmethod
    def _split_venues(cls, value: object) -> object:
        if isinstance(value, str):
            return tuple(part.strip() for part in value.split(",") if part.strip())
        return value


@lru_cache(maxsize=1)
def get_settings() -> Settings:
    return Settings()
