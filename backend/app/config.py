"""Application configuration with hard Paper-Trading-Only safety defaults."""

from pathlib import Path
from pydantic import Field
from pydantic_settings import BaseSettings, SettingsConfigDict


# Hard compile-time latch for v1: no real broker adapter exists in this build.
PAPER_ONLY_BUILD: bool = True


class Settings(BaseSettings):
    """Environment-driven settings. Secrets must come from env vars, never source code."""

    model_config = SettingsConfigDict(
        env_file=(".env", "../.env"),
        env_file_encoding="utf-8",
        extra="ignore",
    )

    # Safety & mode locks
    trading_mode: str = Field(default="paper")
    live_trading_enabled: bool = Field(default=False)

    # Server
    backend_host: str = Field(default="0.0.0.0")
    backend_port: int = Field(default=8000)
    cors_origins: str = Field(default="*")

    # Storage (SQLite local fallback by default; optional Supabase Postgres mirror via env secrets)
    database_path: str = Field(
        default=str(Path(__file__).resolve().parent.parent / "data" / "paper_trading.db")
    )
    supabase_url: str = Field(default="")
    supabase_service_role_key: str = Field(default="")

    # Paper trading defaults
    initial_capital: float = Field(default=10000.0, gt=0)
    default_fee_bps: float = Field(default=10.0, ge=0, le=200)
    default_slippage_bps: float = Field(default=5.0, ge=0, le=200)
    paper_tick_interval_seconds: float = Field(default=2.0, ge=0.2, le=60.0)

    # Independent Risk Engine defaults (never editable by strategies/RL agents)
    risk_max_position_pct: float = Field(default=20.0, ge=1.0, le=100.0)
    risk_leverage_allowed: bool = Field(default=False)
    risk_max_leverage: float = Field(default=1.0)
    risk_daily_loss_limit_pct: float = Field(default=3.0, ge=0.5, le=25.0)
    risk_max_drawdown_limit_pct: float = Field(default=8.0, ge=1.0, le=50.0)
    risk_max_data_stale_seconds: int = Field(default=30, ge=5, le=300)
    risk_max_consecutive_errors: int = Field(default=3, ge=1, le=20)

    def effective_mode(self) -> str:
        """Always returns 'paper' in PAPER_ONLY_BUILD regardless of env overrides."""
        if PAPER_ONLY_BUILD:
            return "paper"
        return "live" if (self.live_trading_enabled and self.trading_mode == "live") else "paper"

    def cors_origin_list(self) -> list[str]:
        raw = self.cors_origins.strip()
        if raw == "*" or not raw:
            return ["*"]
        return [o.strip() for o in raw.split(",") if o.strip()]


settings = Settings()
