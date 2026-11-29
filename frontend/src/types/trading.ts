export type StrategyId =
  | 'sma_crossover'
  | 'rsi_mean_reversion'
  | 'macd_trend'
  | 'bollinger_reversion'
  | 'rl_sandbox';
export type SymbolId = 'SIM-IDX' | 'SIM-TECH' | 'SIM-GOLD' | 'CUSTOM-CSV';
export type PromotionStatus = 'BASELINE_READY' | 'UNVERIFIED' | 'FAILED_GATE' | 'PAPER_ELIGIBLE';
export type AuditCategory = 'SYSTEM' | 'CONTROL' | 'ORDER' | 'RISK' | 'MODEL' | 'SAFETY_BLOCK';
export type AuditSeverity = 'INFO' | 'WARNING' | 'CRITICAL';

export interface TradeIntent {
  strategy_id: string;
  action: 'BUY' | 'SELL' | 'HOLD';
  target_fraction: number;
  confidence: number;
  reason_bn: string;
  indicators: Record<string, number>;
}

export interface RiskLimits {
  max_position_pct: number;
  leverage_allowed: boolean;
  max_leverage: number;
  daily_loss_limit_pct: number;
  max_drawdown_limit_pct: number;
  max_data_stale_seconds: number;
  max_consecutive_errors: number;
}

export interface RiskCheckItem {
  id: string;
  label_bn: string;
  status: 'OK' | 'WARN' | 'BREACHED' | 'LOCKED';
  current_value: string;
  limit_value: string;
}

export interface RiskStatus {
  trading_allowed: boolean;
  emergency_stop_active: boolean;
  auto_stopped: boolean;
  halt_code: string | null;
  halt_reason_bn: string | null;
  current_drawdown_pct: number;
  daily_pnl_pct: number;
  position_exposure_pct: number;
  data_age_seconds: number;
  consecutive_errors: number;
  peak_equity: number;
  day_start_equity: number;
  limits: RiskLimits;
  checks: RiskCheckItem[];
}

export interface PaperTrade {
  id?: number;
  timestamp: string;
  symbol: string;
  side: 'BUY' | 'SELL';
  quantity: number;
  market_price: number;
  fill_price: number;
  notional: number;
  fee: number;
  slippage_cost: number;
  realized_pnl: number;
  strategy_id: string;
  mode: 'paper';
  note_bn: string;
}

export interface EquityPoint {
  timestamp: string;
  step: number;
  price: number;
  equity: number;
  cash: number;
  drawdown_pct: number;
  position_value: number;
}

export interface AuditLogEntry {
  id?: number;
  timestamp: string;
  category: AuditCategory;
  severity: AuditSeverity;
  event_code: string;
  message_bn: string;
  metadata: Record<string, unknown>;
}

export interface StrategyInfo {
  id: StrategyId;
  name_bn: string;
  kind: 'baseline' | 'rl_experiment';
  description_bn: string;
  promotion_status: PromotionStatus;
  paper_usable: boolean;
  live_usable: boolean;
  last_validation_summary_bn: string | null;
}

export interface SymbolCatalogItem {
  id: SymbolId;
  name_bn: string;
  profile_bn: string;
}

export interface DashboardSnapshot {
  trading_mode: 'paper';
  live_mode_locked: boolean;
  paper_only_notice_bn: string;
  worker_status: 'RUNNING' | 'PAUSED' | 'HALTED';
  worker_heartbeat: string;
  symbol: SymbolId;
  active_strategy: StrategyId;
  tick_interval_seconds: number;
  fee_bps: number;
  slippage_bps: number;
  tick_count: number;
  current_price: number;
  price_change_pct: number;
  initial_capital: number;
  cash: number;
  position_qty: number;
  avg_entry_price: number;
  position_value: number;
  equity: number;
  total_pnl: number;
  total_pnl_pct: number;
  realized_pnl: number;
  unrealized_pnl: number;
  total_fees: number;
  total_slippage: number;
  total_trades: number;
  win_rate_pct: number;
  last_signal: TradeIntent | null;
  risk: RiskStatus;
  strategies: StrategyInfo[];
  equity_curve: EquityPoint[];
  recent_trades: PaperTrade[];
  recent_audit_logs: AuditLogEntry[];
  available_symbols: SymbolCatalogItem[];
  custom_csv_info?: {
    filename: string;
    bars_loaded: number;
    start_timestamp: string;
    end_timestamp: string;
    min_close: number;
    max_close: number;
    walk_forward_ready: boolean;
  } | null;
}

export interface CsvUploadResponse {
  symbol: 'CUSTOM-CSV';
  filename: string;
  bars_loaded: number;
  start_timestamp: string;
  end_timestamp: string;
  min_close: number;
  max_close: number;
  walk_forward_ready: boolean;
  message_bn: string;
}

export interface CompareStrategyRow {
  strategy_id: StrategyId;
  name_bn: string;
  net_return_pct: number;
  gross_return_pct: number;
  cost_drag_pct: number;
  max_drawdown_pct: number;
  sharpe_ratio: number;
  win_rate_pct: number;
  total_trades: number;
  kill_switch_triggered: boolean;
}

export interface CompareStrategiesResponse {
  symbol: string;
  bars_tested: number;
  fee_bps: number;
  slippage_bps: number;
  benchmark_buy_hold_pct: number;
  rows: CompareStrategyRow[];
  note_bn: string;
}

export interface MonteCarloResponse {
  run_id?: number;
  symbol: string;
  strategy_id: string;
  simulations: number;
  closed_trades_sampled: number;
  initial_capital: number;
  p5_final_equity: number;
  p50_final_equity: number;
  p95_final_equity: number;
  p5_return_pct: number;
  p50_return_pct: number;
  p95_return_pct: number;
  median_max_drawdown_pct: number;
  p95_worst_drawdown_pct: number;
  prob_loss_pct: number;
  prob_kill_switch_breach_pct: number;
  kill_switch_limit_pct: number;
  percentile_paths: Array<{ trade: number; p5: number; p50: number; p95: number }>;
  return_histogram: Array<{ range: string; count: number }>;
  interpretation_bn: string;
  disclaimer_bn: string;
}

export interface BacktestMetrics {
  initial_capital: number;
  final_equity: number;
  net_return_pct: number;
  gross_return_pct: number;
  benchmark_buy_hold_pct: number;
  total_fees: number;
  total_slippage: number;
  cost_drag_pct: number;
  max_drawdown_pct: number;
  sharpe_ratio: number;
  sortino_ratio: number;
  win_rate_pct: number;
  profit_factor: number;
  total_trades: number;
  closed_trades: number;
  risk_blocks_count: number;
  kill_switch_triggered: boolean;
}

export interface BacktestResponse {
  run_id?: number;
  symbol: string;
  strategy_id: string;
  fee_bps: number;
  slippage_bps: number;
  bars_tested: number;
  metrics: BacktestMetrics;
  equity_curve: Array<{
    timestamp: string;
    step: number;
    equity: number;
    benchmark: number;
    drawdown_pct: number;
    price: number;
  }>;
  sample_trades: PaperTrade[];
  disclaimer_bn: string;
}

export interface WalkForwardFold {
  fold: number;
  train_bars: number;
  test_bars: number;
  in_sample_return_pct: number;
  oos_return_pct: number;
  oos_sharpe: number;
  oos_max_drawdown_pct: number;
  oos_trades: number;
  baseline_oos_return_pct: number;
  baseline_oos_sharpe: number;
}

export interface WalkForwardResponse {
  run_id?: number;
  symbol: string;
  strategy_id: string;
  n_folds: number;
  folds: WalkForwardFold[];
  aggregate_oos_return_pct: number;
  aggregate_oos_sharpe: number;
  worst_fold_drawdown_pct: number;
  total_oos_trades: number;
  baseline_aggregate_oos_return_pct: number;
  overfitting_gap_pct: number;
  gate_passed: boolean;
  resulting_status: PromotionStatus;
  verdict_bn: string;
  gate_checks: Array<{
    id: string;
    label_bn: string;
    passed: boolean;
    detail: string;
  }>;
  live_note_bn: string;
}

export interface LiveBlockResponse {
  error_code: string;
  trading_mode: string;
  message_bn: string;
  required_gates: string[];
}
