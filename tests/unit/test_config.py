"""TASK-03: Settings defaults, .env.example load, unknown keys rejected."""

from __future__ import annotations

from pathlib import Path

import pytest
from pydantic import ValidationError

from levbt.config import Settings, get_settings
from levbt.contracts.strategy import FillAt

_ROOT = Path(__file__).resolve().parents[2]


def test_loads_from_env_example() -> None:
    settings = Settings(_env_file=_ROOT / ".env.example")
    assert settings.data_dir == Path("./data")
    assert settings.results_db == Path("./results/levbt.duckdb")
    assert settings.reports_dir == Path("./reports")


def test_every_default() -> None:
    settings = Settings(_env_file=None)
    assert settings.data_dir == Path("./data")
    assert settings.results_db == Path("./results/levbt.duckdb")
    assert settings.reports_dir == Path("./reports")
    assert settings.jobs_dir == Path("./jobs")
    assert settings.strategies_dir == Path("./strategies")
    assert settings.leverage_default == 10.0
    assert settings.leverage_cap == 20.0
    assert settings.margin_mode == "ISOLATED"
    assert settings.fee_maker_bps == 2.0
    assert settings.fee_taker_bps == 5.0
    assert settings.slippage_model == "fixed"
    assert settings.slippage_bps == 1.0
    assert settings.liq_fee_bps == 50.0
    assert len(settings.fallback_mm_tiers) >= 1
    assert settings.fill_at is FillAt.OPEN
    assert settings.pyramiding_max == 1
    assert settings.ruin_threshold_pct == 50.0
    assert settings.wf_mode == "rolling"
    assert settings.wf_is_bars > 0
    assert settings.wf_oos_bars > 0
    assert settings.mc_n_paths == 1000
    assert settings.mc_block_len is None
    assert settings.mc_seed == 42
    assert settings.optuna_n_trials == 200
    assert settings.optuna_n_jobs == -1
    assert settings.opt_commit_every == 10
    assert settings.max_concurrent_jobs == 1
    assert "binanceusdm" in settings.venue_whitelist
    assert settings.polygon_api_key == ""


def test_unknown_keys_rejected(tmp_path: Path) -> None:
    env = tmp_path / ".env"
    env.write_text("LEVBT_NOT_A_REAL_FIELD=1\n", encoding="utf-8")
    with pytest.raises(ValidationError):
        Settings(_env_file=env)


def test_get_settings_is_cached() -> None:
    get_settings.cache_clear()
    assert get_settings() is get_settings()
    get_settings.cache_clear()
