"""Pydantic domain and API schemas for the Paper-Trading Control System."""

from __future__ import annotations

from typing import Any, Literal, Optional
from pydantic import BaseModel, Field


ActionType = Literal["BUY", "SELL", "HOLD"]
StrategyId = Literal[
    "sma_crossover",
    "rsi_mean_reversion",
    "macd_trend",
    "bollinger_reversion",
    "rl_sandbox",
]
SymbolId = Literal["SIM-IDX", "SIM-TECH", "SIM-GOLD", "CUSTOM-CSV"]
PromotionStatus = Literal["BASELINE_READY", "UNVERIFIED", "FAILED_GATE", "PAPER_ELIGIBLE"]
AuditSeverity = Literal["INFO", "WARNING", "CRITICAL"]
AuditCategory = Literal["SYSTEM", "CONTROL", "ORDER", "RISK", "MODEL", "SAFETY_BLOCK"]


class Bar(BaseModel):
    timestamp: str
    symbol: str
    open: float
    high: float
    low: float
    close: float
    volume: float


class TradeIntent(BaseModel):
    """Read-only signal emitted by a strategy. Strategies NEVER execute orders directly."""

    strategy_id: str
    action: ActionType
    target_fraction: float = Field(default=0.20, ge=0.0, le=1.0)
    confidence: float = Field(default=0.5, ge=0.0, le=1.0)
    reason_bn: str
    indicators: dict[str, float] = Field(default_factory=dict)


class RiskLimits(BaseModel):
    max_position_pct: float = Field(default=20.0, ge=1.0, le=50.0)
    leverage_allowed: bool = Field(default=False)
    max_leverage: float = Field(default=1.0)
    daily_loss_limit_pct: float = Field(default=3.0, ge=0.5, le=20.0)
    max_drawdown_limit_pct: float = Field(default=8.0, ge=1.0, le=35.0)
    max_data_stale_seconds: int = Field(default=30, ge=5, le=300)
    max_consecutive_errors: int = Field(default=3, ge=1, le=10)


class RiskLimitsUpdate(BaseModel):
    max_position_pct: Optional[float] = Field(default=None, ge=1.0, le=50.0)
    leverage_allowed: Optional[bool] = None
    max_leverage: Optional[float] = None
    daily_loss_limit_pct: Optional[float] = Field(default=None, ge=0.5, le=20.0)
    max_drawdown_limit_pct: Optional[float] = Field(default=None, ge=1.0, le=35.0)
    max_data_stale_seconds: Optional[int] = Field(default=None, ge=5, le=300)
    max_consecutive_errors: Optional[int] = Field(default=None, ge=1, le=10)


class RiskDecision(BaseModel):
    approved: bool
    approved_qty: float = 0.0
    capped: bool = False
    reason_code: str
    reason_bn: str


class RiskCheckItem(BaseModel):
    id: str
    label_bn: str
    status: Literal["OK", "WARN", "BREACHED", "LOCKED"]
    current_value: str
    limit_value: str


class RiskStatus(BaseModel):
    trading_allowed: bool
    emergency_stop_active: bool
    auto_stopped: bool
    halt_code: Optional[str] = None
    halt_reason_bn: Optional[str] = None
    current_drawdown_pct: float
    daily_pnl_pct: float
    position_exposure_pct: float
    data_age_seconds: float
    consecutive_errors: int
    peak_equity: float
    day_start_equity: float
    limits: RiskLimits
    checks: list[RiskCheckItem]


class PaperTrade(BaseModel):
    id: Optional[int] = None
    timestamp: str
    symbol: str
    side: Literal["BUY", "SELL"]
    quantity: float
    market_price: float
    fill_price: float
    notional: float
    fee: float
    slippage_cost: float
    realized_pnl: float
    strategy_id: str
    mode: Literal["paper"] = "paper"
    note_bn: str


class EquityPoint(BaseModel):
    timestamp: str
    step: int
    price: float
    equity: float
    cash: float
    drawdown_pct: float
    position_value: float


class AuditLogEntry(BaseModel):
    id: Optional[int] = None
    timestamp: str
    category: AuditCategory
    severity: AuditSeverity
    event_code: str
    message_bn: str
    metadata: dict[str, Any] = Field(default_factory=dict)


class StrategyInfo(BaseModel):
    id: StrategyId
    name_bn: str
    kind: Literal["baseline", "rl_experiment"]
    description_bn: str
    promotion_status: PromotionStatus
    paper_usable: bool
    live_usable: bool = False
    last_validation_summary_bn: Optional[str] = None


class PaperConfigUpdate(BaseModel):
    symbol: Optional[SymbolId] = None
    strategy_id: Optional[StrategyId] = None
    tick_interval_seconds: Optional[float] = Field(default=None, ge=0.2, le=30.0)
    fee_bps: Optional[float] = Field(default=None, ge=0.0, le=100.0)
    slippage_bps: Optional[float] = Field(default=None, ge=0.0, le=100.0)


class EmergencyStopRequest(BaseModel):
    reason_bn: str = Field(default="অপারেটর ম্যানুয়াল জরুরি স্টপ চাপিয়েছেন।")
    flatten_position: bool = Field(default=True)


class ResetHaltRequest(BaseModel):
    operator_note: str = Field(default="ঝুঁকি পর্যালোচনার পর পেপার-ট্রেডিং পুনরায় সচল করা হলো।")


class SimulateFaultRequest(BaseModel):
    fault_type: Literal["stale_data", "api_error"]


class SystemModeRequest(BaseModel):
    mode: Literal["paper", "live"]
    confirmation_phrase: Optional[str] = None


class BacktestRequest(BaseModel):
    symbol: SymbolId = "SIM-IDX"
    strategy_id: StrategyId = "sma_crossover"
    initial_capital: float = Field(default=10000.0, ge=500.0, le=1_000_000.0)
    fee_bps: float = Field(default=10.0, ge=0.0, le=100.0)
    slippage_bps: float = Field(default=5.0, ge=0.0, le=100.0)
    rl_episodes: int = Field(default=25, ge=5, le=80)


class BacktestMetrics(BaseModel):
    initial_capital: float
    final_equity: float
    net_return_pct: float
    gross_return_pct: float
    benchmark_buy_hold_pct: float
    total_fees: float
    total_slippage: float
    cost_drag_pct: float
    max_drawdown_pct: float
    sharpe_ratio: float
    sortino_ratio: float
    win_rate_pct: float
    profit_factor: float
    total_trades: int
    closed_trades: int
    risk_blocks_count: int
    kill_switch_triggered: bool


class BacktestResponse(BaseModel):
    run_id: Optional[int] = None
    symbol: str
    strategy_id: str
    fee_bps: float
    slippage_bps: float
    bars_tested: int
    metrics: BacktestMetrics
    equity_curve: list[dict[str, Any]]
    sample_trades: list[PaperTrade]
    disclaimer_bn: str


class WalkForwardRequest(BaseModel):
    symbol: SymbolId = "SIM-IDX"
    strategy_id: StrategyId = "rl_sandbox"
    n_folds: int = Field(default=4, ge=2, le=6)
    initial_capital: float = Field(default=10000.0, ge=500.0, le=1_000_000.0)
    fee_bps: float = Field(default=10.0, ge=0.0, le=100.0)
    slippage_bps: float = Field(default=5.0, ge=0.0, le=100.0)
    rl_episodes: int = Field(default=25, ge=5, le=80)


class WalkForwardFoldResult(BaseModel):
    fold: int
    train_bars: int
    test_bars: int
    in_sample_return_pct: float
    oos_return_pct: float
    oos_sharpe: float
    oos_max_drawdown_pct: float
    oos_trades: int
    baseline_oos_return_pct: float
    baseline_oos_sharpe: float


class WalkForwardResponse(BaseModel):
    run_id: Optional[int] = None
    symbol: str
    strategy_id: str
    n_folds: int
    folds: list[WalkForwardFoldResult]
    aggregate_oos_return_pct: float
    aggregate_oos_sharpe: float
    worst_fold_drawdown_pct: float
    total_oos_trades: int
    baseline_aggregate_oos_return_pct: float
    overfitting_gap_pct: float
    gate_passed: bool
    resulting_status: PromotionStatus
    verdict_bn: str
    gate_checks: list[dict[str, Any]]
    live_note_bn: str


class DashboardSnapshot(BaseModel):
    trading_mode: Literal["paper"] = "paper"
    live_mode_locked: bool = True
    paper_only_notice_bn: str
    worker_status: Literal["RUNNING", "PAUSED", "HALTED"]
    worker_heartbeat: str
    symbol: SymbolId
    active_strategy: StrategyId
    tick_interval_seconds: float
    fee_bps: float
    slippage_bps: float
    tick_count: int
    current_price: float
    price_change_pct: float
    initial_capital: float
    cash: float
    position_qty: float
    avg_entry_price: float
    position_value: float
    equity: float
    total_pnl: float
    total_pnl_pct: float
    realized_pnl: float
    unrealized_pnl: float
    total_fees: float
    total_slippage: float
    total_trades: int
    win_rate_pct: float
    last_signal: Optional[TradeIntent] = None
    risk: RiskStatus
    strategies: list[StrategyInfo]
    equity_curve: list[EquityPoint]
    recent_trades: list[PaperTrade]
    recent_audit_logs: list[AuditLogEntry]
    available_symbols: list[dict[str, str]]
    custom_csv_info: Optional[dict[str, Any]] = None


class CsvUploadRequest(BaseModel):
    filename: str = Field(default="uploaded.csv", max_length=160)
    csv_text: str = Field(..., min_length=20, max_length=2_000_000)


class CsvUploadResponse(BaseModel):
    symbol: Literal["CUSTOM-CSV"] = "CUSTOM-CSV"
    filename: str
    bars_loaded: int
    start_timestamp: str
    end_timestamp: str
    min_close: float
    max_close: float
    walk_forward_ready: bool
    message_bn: str


class MonteCarloRequest(BaseModel):
    symbol: SymbolId = "SIM-IDX"
    strategy_id: StrategyId = "sma_crossover"
    initial_capital: float = Field(default=10000.0, ge=500.0, le=1_000_000.0)
    fee_bps: float = Field(default=10.0, ge=0.0, le=100.0)
    slippage_bps: float = Field(default=5.0, ge=0.0, le=100.0)
    simulations: int = Field(default=500, ge=100, le=2000)
    rl_episodes: int = Field(default=25, ge=5, le=80)


class MonteCarloResponse(BaseModel):
    run_id: Optional[int] = None
    symbol: str
    strategy_id: str
    simulations: int
    closed_trades_sampled: int
    initial_capital: float
    p5_final_equity: float
    p50_final_equity: float
    p95_final_equity: float
    p5_return_pct: float
    p50_return_pct: float
    p95_return_pct: float
    median_max_drawdown_pct: float
    p95_worst_drawdown_pct: float
    prob_loss_pct: float
    prob_kill_switch_breach_pct: float
    kill_switch_limit_pct: float
    percentile_paths: list[dict[str, Any]]
    return_histogram: list[dict[str, Any]]
    interpretation_bn: str
    disclaimer_bn: str


class CompareStrategiesRequest(BaseModel):
    symbol: SymbolId = "SIM-IDX"
    initial_capital: float = Field(default=10000.0, ge=500.0, le=1_000_000.0)
    fee_bps: float = Field(default=10.0, ge=0.0, le=100.0)
    slippage_bps: float = Field(default=5.0, ge=0.0, le=100.0)


class CompareStrategyRow(BaseModel):
    strategy_id: StrategyId
    name_bn: str
    net_return_pct: float
    gross_return_pct: float
    cost_drag_pct: float
    max_drawdown_pct: float
    sharpe_ratio: float
    win_rate_pct: float
    total_trades: int
    kill_switch_triggered: bool


class CompareStrategiesResponse(BaseModel):
    symbol: str
    bars_tested: int
    fee_bps: float
    slippage_bps: float
    benchmark_buy_hold_pct: float
    rows: list[CompareStrategyRow]
    note_bn: str
