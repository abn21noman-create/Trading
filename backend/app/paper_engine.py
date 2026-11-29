"""Paper-Trading Simulation Engine & Worker State Coordinator.

Enforces clean architectural boundaries:
  MarketDataFeed  --->  Strategy (read-only TradeIntent)
                              |
                              v
                    Independent RiskEngine (hard limits & kill switches)
                              |
                              v
                    Simulated Paper Broker (fees + slippage, NO live orders)
                              |
                              v
                    SQLite / Supabase-compatible DB + Immutable AuditLog
"""

from __future__ import annotations

import asyncio
import threading
import time
from typing import Any, Optional

from app.audit import AuditLogger, utc_now_iso
from app.backtest import compare_baseline_strategies, create_strategy, run_backtest
from app.config import PAPER_ONLY_BUILD, Settings
from app.database import PaperDatabase
from app.market_data import (
    SimulatedLiveFeed,
    get_custom_csv_info,
    get_symbol_catalog,
    load_historical_bars,
    parse_and_save_custom_csv,
)
from app.models import (
    BacktestRequest,
    BacktestResponse,
    CompareStrategiesRequest,
    CompareStrategiesResponse,
    CsvUploadRequest,
    CsvUploadResponse,
    DashboardSnapshot,
    EquityPoint,
    MonteCarloRequest,
    MonteCarloResponse,
    PaperConfigUpdate,
    PaperTrade,
    RiskLimits,
    RiskLimitsUpdate,
    StrategyId,
    StrategyInfo,
    SymbolId,
    TradeIntent,
    WalkForwardRequest,
    WalkForwardResponse,
)
from app.monte_carlo import run_monte_carlo_stress_test
from app.risk_engine import RiskEngine
from app.strategies.base import BaseStrategy
from app.strategies.baseline import (
    BollingerReversionStrategy,
    MACDTrendATRStrategy,
    RSIMeanReversionStrategy,
    SMACrossoverStrategy,
)
from app.strategies.rl_agent import RLSandboxStrategy
from app.walk_forward import run_walk_forward_validation


class PaperTradingEngine:
    """Thread-safe paper-trading engine supporting both interactive API and headless worker."""

    def __init__(self, settings: Settings, db: Optional[PaperDatabase] = None) -> None:
        self.settings = settings
        if db is not None:
            self.db = db
        else:
            from app.supabase_sync import SupabaseSyncAdapter

            sync = SupabaseSyncAdapter(
                supabase_url=settings.supabase_url,
                service_role_key=settings.supabase_service_role_key,
            )
            self.db = PaperDatabase(settings.database_path, supabase_sync=sync)
        self.audit = AuditLogger(self.db)
        self._lock = threading.RLock()

        # Load persisted custom risk limits or defaults (leverage ALWAYS hard-locked OFF)
        saved_limits = self.db.load_risk_limits()
        default_limits = RiskLimits(
            max_position_pct=settings.risk_max_position_pct,
            leverage_allowed=False,
            max_leverage=1.0,
            daily_loss_limit_pct=settings.risk_daily_loss_limit_pct,
            max_drawdown_limit_pct=settings.risk_max_drawdown_limit_pct,
            max_data_stale_seconds=settings.risk_max_data_stale_seconds,
            max_consecutive_errors=settings.risk_max_consecutive_errors,
        )
        self.risk = RiskEngine(
            initial_equity=settings.initial_capital,
            limits=saved_limits or default_limits,
        )

        # Strategies (4 transparent Baselines ready by default; RL strictly starts UNVERIFIED)
        self.strategies: dict[StrategyId, BaseStrategy] = {
            "sma_crossover": SMACrossoverStrategy(),
            "rsi_mean_reversion": RSIMeanReversionStrategy(),
            "macd_trend": MACDTrendATRStrategy(),
            "bollinger_reversion": BollingerReversionStrategy(),
            "rl_sandbox": RLSandboxStrategy(),
        }

        # Runtime paper simulation state
        self.symbol: SymbolId = "SIM-IDX"
        self.active_strategy_id: StrategyId = "sma_crossover"
        self.feed = SimulatedLiveFeed(symbol=self.symbol, warmup_bars=60)
        self.tick_interval_seconds: float = settings.paper_tick_interval_seconds
        self.fee_bps: float = settings.default_fee_bps
        self.slippage_bps: float = settings.default_slippage_bps

        self.running: bool = False
        self.worker_heartbeat: str = utc_now_iso()
        self.tick_count: int = 0
        self.last_signal: Optional[TradeIntent] = None

        # Simulated Paper Account
        self.initial_capital: float = float(settings.initial_capital)
        self.cash: float = float(settings.initial_capital)
        self.position_qty: float = 0.0
        self.avg_entry_price: float = 0.0
        self.realized_pnl: float = 0.0
        self.total_fees: float = 0.0
        self.total_slippage: float = 0.0
        self.closed_trade_pnls: list[float] = []
        self.total_trades: int = 0
        self.open_reference_price: float = self.feed.current_bar().close

        # Seed initial snapshot cleanly for chart display
        if not self.db.list_equity_points(limit=1):
            self._record_equity_snapshot()

        self.audit.record(
            category="SYSTEM",
            severity="INFO",
            event_code="ENGINE_INITIALIZED",
            message_bn="পেপার-ট্রেডিং ইঞ্জিন নিরাপদে চালু হয়েছে (লাইভ মোড হার্ড-লকড বন্ধ, বেসলাইন স্ট্র্যাটেজি প্রস্তুত)।",
            metadata={
                "trading_mode": settings.effective_mode(),
                "paper_only_build": PAPER_ONLY_BUILD,
                "initial_capital": self.initial_capital,
                "active_strategy": self.active_strategy_id,
            },
        )

    @property
    def rl_strategy(self) -> RLSandboxStrategy:
        strat = self.strategies["rl_sandbox"]
        assert isinstance(strat, RLSandboxStrategy)
        return strat

    def _current_price(self) -> float:
        return self.feed.current_bar().close

    def _current_equity(self) -> float:
        return self.cash + self.position_qty * self._current_price()

    def _record_equity_snapshot(self) -> None:
        price = self._current_price()
        pos_val = self.position_qty * price
        equity = self.cash + pos_val
        dd = self.risk.compute_drawdown_pct(equity)
        self.db.insert_equity_point(
            EquityPoint(
                timestamp=utc_now_iso(),
                step=self.tick_count,
                price=round(price, 4),
                equity=round(equity, 2),
                cash=round(self.cash, 2),
                drawdown_pct=round(dd, 3),
                position_value=round(pos_val, 2),
            )
        )

    # ---- Worker Controls ----
    def start(self) -> DashboardSnapshot:
        with self._lock:
            if self.risk.emergency_stop_active or self.risk.auto_stopped:
                raise ValueError(
                    self.risk.halt_reason_bn
                    or "ঝুঁকি ইঞ্জিন ট্রেডিং বন্ধ রেখেছে। আগে কারণ পর্যালোচনা করে হ্যাল্ট রিসেট করুন।"
                )
            # Refresh data timestamp when operator resumes from clean pause
            self.feed.last_tick_epoch = time.time()
            self.running = True
            self.worker_heartbeat = utc_now_iso()
            self.audit.record(
                category="CONTROL",
                severity="INFO",
                event_code="PAPER_SIM_STARTED",
                message_bn=f"পেপার-ট্রেডিং সিমুলেশন চালু করা হয়েছে ({self.symbol}, স্ট্র্যাটেজি: {self.active_strategy_id})।",
                metadata={"symbol": self.symbol, "strategy_id": self.active_strategy_id},
            )
            return self.get_snapshot()

    def pause(self) -> DashboardSnapshot:
        with self._lock:
            self.running = False
            self.worker_heartbeat = utc_now_iso()
            self.audit.record(
                category="CONTROL",
                severity="INFO",
                event_code="PAPER_SIM_PAUSED",
                message_bn="পেপার-ট্রেডিং সিমুলেশন বিরতিতে (Paused) রাখা হয়েছে।",
            )
            return self.get_snapshot()

    def reset_account(self) -> DashboardSnapshot:
        with self._lock:
            self.running = False
            self.cash = self.initial_capital
            self.position_qty = 0.0
            self.avg_entry_price = 0.0
            self.realized_pnl = 0.0
            self.total_fees = 0.0
            self.total_slippage = 0.0
            self.closed_trade_pnls = []
            self.total_trades = 0
            self.tick_count = 0
            self.last_signal = None
            self.feed.reset(self.symbol)
            self.open_reference_price = self.feed.current_bar().close
            self.risk.clear_halt()
            self.risk.reset_equity_baseline(self.initial_capital)
            self.db.clear_paper_session_data()
            self._record_equity_snapshot()
            self.worker_heartbeat = utc_now_iso()
            self.audit.record(
                category="CONTROL",
                severity="INFO",
                event_code="PAPER_ACCOUNT_RESET",
                message_bn=f"পেপার অ্যাকাউন্ট ${self.initial_capital:,.2f} ব্যালান্সে রিসেট করা হয়েছে (অডিট লগ অক্ষত রাখা হয়েছে)।",
                metadata={"symbol": self.symbol, "initial_capital": self.initial_capital},
            )
            return self.get_snapshot()

    def update_config(self, cfg: PaperConfigUpdate) -> DashboardSnapshot:
        with self._lock:
            if cfg.strategy_id is not None and cfg.strategy_id != self.active_strategy_id:
                if cfg.strategy_id == "rl_sandbox" and self.rl_strategy.promotion_status != "PAPER_ELIGIBLE":
                    self.audit.record(
                        category="SAFETY_BLOCK",
                        severity="WARNING",
                        event_code="RL_PROMOTION_GATE_BLOCKED",
                        message_bn=(
                            "যাচাইহীন RL এজেন্ট পেপার-ট্রেডিংয়ে চালু করার চেষ্টা ব্লক করা হয়েছে। "
                            "আগে ব্যাকটেস্ট ও RL ল্যাবে Walk-Forward যাচাইকরণ পাস করতে হবে।"
                        ),
                        metadata={"current_rl_status": self.rl_strategy.promotion_status},
                    )
                    raise ValueError(
                        "RL স্যান্ডবক্স এজেন্ট এখনো Walk-Forward যাচাইকরণ পাস করেনি। "
                        "আগে 'ব্যাকটেস্ট ও RL ল্যাব' ট্যাবে Walk-Forward Validation পাস করুন।"
                    )
                self.active_strategy_id = cfg.strategy_id
                self.audit.record(
                    category="MODEL",
                    severity="INFO",
                    event_code="STRATEGY_SWITCHED",
                    message_bn=f"সক্রিয় পেপার স্ট্র্যাটেজি পরিবর্তন করে '{cfg.strategy_id}' করা হয়েছে।",
                    metadata={"strategy_id": cfg.strategy_id},
                )

            if cfg.symbol is not None and cfg.symbol != self.symbol:
                # Flatten paper position safely before switching symbol to avoid mismatched pricing
                if self.position_qty > 1e-9:
                    self._execute_paper_sell(
                        qty=self.position_qty,
                        market_price=self._current_price(),
                        note_bn=f"সিম্বল পরিবর্তনের আগে ({self.symbol} → {cfg.symbol}) ওপেন পেপার পজিশন ক্লোজ।",
                    )
                self.symbol = cfg.symbol
                self.feed.reset(self.symbol)
                self.open_reference_price = self.feed.current_bar().close
                self._record_equity_snapshot()
                self.audit.record(
                    category="CONTROL",
                    severity="INFO",
                    event_code="SYMBOL_CHANGED",
                    message_bn=f"সিমুলেটেড মার্কেট সিম্বল পরিবর্তন করে '{self.symbol}' করা হয়েছে।",
                )

            if cfg.tick_interval_seconds is not None:
                self.tick_interval_seconds = cfg.tick_interval_seconds
            if cfg.fee_bps is not None:
                self.fee_bps = cfg.fee_bps
            if cfg.slippage_bps is not None:
                self.slippage_bps = cfg.slippage_bps

            return self.get_snapshot()

    # ---- Risk Controls & Safety Drills ----
    def update_risk_limits(self, patch: RiskLimitsUpdate) -> tuple[bool, str, DashboardSnapshot]:
        with self._lock:
            ok, msg = self.risk.update_limits(patch)
            if not ok:
                self.audit.record(
                    category="SAFETY_BLOCK",
                    severity="WARNING",
                    event_code="LEVERAGE_OVERRIDE_BLOCKED",
                    message_bn=msg,
                    metadata=patch.model_dump(exclude_none=True),
                )
                return False, msg, self.get_snapshot()

            self.db.save_risk_limits(self.risk.limits, utc_now_iso())
            self.audit.record(
                category="RISK",
                severity="INFO",
                event_code="RISK_LIMITS_UPDATED",
                message_bn=msg,
                metadata=self.risk.limits.model_dump(),
            )
            return True, msg, self.get_snapshot()

    def emergency_stop(self, reason_bn: str, flatten_position: bool = True) -> DashboardSnapshot:
        with self._lock:
            self.running = False
            self.risk.trigger_emergency_stop(reason_bn)
            flattened = False
            if flatten_position and self.position_qty > 1e-9:
                self._execute_paper_sell(
                    qty=self.position_qty,
                    market_price=self._current_price(),
                    note_bn="ম্যানুয়াল জরুরি স্টপ: ওপেন পেপার পজিশন তাৎক্ষণিক ক্লোজ করা হয়েছে।",
                )
                flattened = True
            self._record_equity_snapshot()
            self.worker_heartbeat = utc_now_iso()
            self.audit.record(
                category="RISK",
                severity="CRITICAL",
                event_code="MANUAL_EMERGENCY_STOP",
                message_bn=f"জরুরি স্টপ সক্রিয়! সিমুলেশন তাৎক্ষণিক বন্ধ করা হয়েছে। কারণ: {reason_bn}",
                metadata={"flattened_position": flattened},
            )
            return self.get_snapshot()

    def reset_halt(self, operator_note: str) -> DashboardSnapshot:
        with self._lock:
            prev_code = self.risk.halt_code
            self.risk.clear_halt()
            # Re-anchor peak/day baseline after manual review so operator can resume paper test cleanly
            eq = self._current_equity()
            self.risk.reset_equity_baseline(eq)
            self.feed.last_tick_epoch = time.time()
            self.feed._pending_api_errors = 0
            self.audit.record(
                category="RISK",
                severity="WARNING",
                event_code="HALT_MANUALLY_CLEARED",
                message_bn=f"অপারেটর হ্যাল্ট ({prev_code or 'NONE'}) রিসেট করেছেন। নোট: {operator_note}",
                metadata={"previous_halt_code": prev_code, "equity_at_reset": round(eq, 2)},
            )
            return self.get_snapshot()

    def simulate_fault(self, fault_type: str) -> DashboardSnapshot:
        """Safe safety drill: injects stale data or consecutive API errors so user sees auto-stop work."""
        with self._lock:
            if fault_type == "stale_data":
                stale_secs = self.risk.limits.max_data_stale_seconds + 25
                self.feed.inject_stale_data(stale_seconds=float(stale_secs))
                self.audit.record(
                    category="RISK",
                    severity="WARNING",
                    event_code="FAULT_DRILL_STALE_DATA",
                    message_bn=f"নিরাপত্তা পরীক্ষা: {stale_secs} সেকেন্ড পুরোনো স্টেল ডেটা ইনজেক্ট করা হয়েছে।",
                )
                # Run immediate health check so auto-stop engages deterministically
                self.step_once(from_drill=True)
            elif fault_type == "api_error":
                needed = self.risk.limits.max_consecutive_errors
                self.feed.inject_api_errors(count=needed)
                self.audit.record(
                    category="RISK",
                    severity="WARNING",
                    event_code="FAULT_DRILL_API_ERROR",
                    message_bn=f"নিরাপত্তা পরীক্ষা: পরপর {needed}টি API/ডেটা ত্রুটি ইনজেক্ট করা হয়েছে।",
                )
                for _ in range(needed):
                    self.step_once(from_drill=True)
                    if self.risk.auto_stopped:
                        break
            return self.get_snapshot()

    def attempt_mode_change(self, requested_mode: str) -> tuple[bool, dict[str, Any]]:
        """Hard gate: always blocks live mode in v1 and records an audit trail."""
        with self._lock:
            if requested_mode == "paper":
                return True, {
                    "trading_mode": "paper",
                    "message_bn": "সিস্টেম নিরাপদ পেপার-ট্রেডিং মোডে আছে।",
                }

            self.audit.record(
                category="SAFETY_BLOCK",
                severity="CRITICAL",
                event_code="LIVE_MODE_BLOCKED",
                message_bn=(
                    "লাইভ ট্রেডিং মোড চালুর চেষ্টা হার্ড-ব্লক করা হয়েছে! "
                    "প্রথম সংস্করণ শুধুমাত্র পেপার-ট্রেডিং; কোনো বাস্তব ব্রোকার অর্ডার কোড সংযুক্ত নয়।"
                ),
                metadata={"requested_mode": requested_mode, "paper_only_build": PAPER_ONLY_BUILD},
            )
            return False, {
                "error_code": "LIVE_MODE_HARD_LOCKED",
                "trading_mode": "paper",
                "message_bn": (
                    "লাইভ ট্রেডিং ডিফল্টে ও হার্ড-কোডভাবে বন্ধ আছে। বাস্তব অ্যাকাউন্টে যাওয়ার আগে "
                    "দীর্ঘ পেপার-ট্রেডিং, Walk-Forward যাচাই, বাংলাদেশ রেগুলেশন (Bangladesh Bank / BSEC) "
                    "কমপ্লায়েন্স, No-Withdrawal API Key এবং আপনার স্পষ্ট লিখিত অনুমোদন প্রয়োজন।"
                ),
                "required_gates": [
                    "বৈধ রেগুলেটেড মার্কেট ও বাংলাদেশ আইনগত কমপ্লায়েন্স নিশ্চিতকরণ",
                    "কমপক্ষে ৩০–৯০ দিনের স্থিতিশীল পেপার-ট্রেডিং ও Walk-Forward পাস",
                    "Withdrawal Permission ছাড়া ব্রোকার API Key (শুধুমাত্র environment secrets-এ)",
                    "আলাদা Background Worker মনিটরিং ও ব্যাকআপ কিল-সুইচ পরীক্ষা",
                    "ব্যবহারকারীর চূড়ান্ত ও স্পষ্ট অনুমোদন",
                ],
            }

    # ---- Single Paper Simulation Tick ----
    def step_once(self, from_drill: bool = False) -> DashboardSnapshot:
        """Advance paper simulation by 1 tick: Health Check -> Next Bar -> Strategy -> RiskEngine -> Paper Fill."""
        with self._lock:
            self.worker_heartbeat = utc_now_iso()
            equity_before = self._current_equity()

            # 1. Check independent RiskEngine health BEFORE doing anything
            healthy, halt_code, halt_reason = self.risk.check_health(
                equity=equity_before,
                last_tick_epoch=self.feed.last_tick_epoch,
                now_epoch=time.time(),
                check_staleness=True,
            )
            if not healthy:
                was_running = self.running
                self.running = False
                if was_running or from_drill:
                    self.audit.record(
                        category="RISK",
                        severity="CRITICAL",
                        event_code=halt_code or "AUTO_STOP_TRIGGERED",
                        message_bn=halt_reason or "ঝুঁকি ইঞ্জিন অটো-স্টপ সক্রিয় করেছে।",
                        metadata={"equity": round(equity_before, 2)},
                    )
                # Auto-flatten on drawdown / daily loss kill switch
                if halt_code in ("KILL_SWITCH_MAX_DRAWDOWN", "AUTO_STOP_DAILY_LOSS") and self.position_qty > 1e-9:
                    self._execute_paper_sell(
                        qty=self.position_qty,
                        market_price=self._current_price(),
                        note_bn=f"অটো-স্টপ ({halt_code}): ওপেন পজিশন সুরক্ষার জন্য ক্লোজ।",
                    )
                    self._record_equity_snapshot()
                return self.get_snapshot()

            # 2. Fetch next simulated market bar (catching API/feed errors into RiskEngine)
            try:
                bar = self.feed.next_bar()
                self.risk.record_api_success()
            except Exception as exc:
                tripped, err_msg = self.risk.record_api_error()
                self.audit.record(
                    category="RISK",
                    severity="CRITICAL" if tripped else "WARNING",
                    event_code="AUTO_STOP_API_ERROR" if tripped else "MARKET_FEED_ERROR",
                    message_bn=err_msg or f"মার্কেট ডেটা ত্রুটি ({self.risk.consecutive_errors}/{self.risk.limits.max_consecutive_errors}): {exc}",
                    metadata={"consecutive_errors": self.risk.consecutive_errors},
                )
                if tripped:
                    self.running = False
                return self.get_snapshot()

            self.tick_count += 1
            equity_now = self._current_equity()

            # Re-check drawdown & daily loss immediately after price update
            healthy_after, halt_code_after, halt_reason_after = self.risk.check_health(
                equity=equity_now,
                last_tick_epoch=self.feed.last_tick_epoch,
                now_epoch=time.time(),
                check_staleness=True,
            )
            if not healthy_after:
                self.running = False
                self.audit.record(
                    category="RISK",
                    severity="CRITICAL",
                    event_code=halt_code_after or "AUTO_STOP_TRIGGERED",
                    message_bn=halt_reason_after or "ঝুঁকি সীমা অতিক্রম করায় অটো-স্টপ চালু হয়েছে।",
                    metadata={"equity": round(equity_now, 2)},
                )
                if self.position_qty > 1e-9:
                    self._execute_paper_sell(
                        qty=self.position_qty,
                        market_price=bar.close,
                        note_bn=f"কিল-সুইচ ({halt_code_after}): ঝুঁকি কমাতে পজিশন ক্লোজ।",
                    )
                self._record_equity_snapshot()
                return self.get_snapshot()

            # 3. Ask active strategy for a read-only TradeIntent
            strategy = self.strategies[self.active_strategy_id]
            intent = strategy.decide(
                bars=self.feed.history(),
                position_qty=self.position_qty,
                cash=self.cash,
                equity=equity_now,
            )
            self.last_signal = intent

            # 4. Pass TradeIntent through independent RiskEngine
            if intent.action != "HOLD":
                decision = self.risk.evaluate_intent(
                    intent=intent,
                    cash=self.cash,
                    position_qty=self.position_qty,
                    current_price=bar.close,
                    equity=equity_now,
                    trading_mode=self.settings.effective_mode(),
                    fee_bps=self.fee_bps,
                    slippage_bps=self.slippage_bps,
                )
                if decision.approved and decision.approved_qty > 0:
                    if intent.action == "BUY":
                        self._execute_paper_buy(
                            qty=decision.approved_qty,
                            market_price=bar.close,
                            note_bn=f"{intent.reason_bn} ({decision.reason_bn})",
                        )
                    elif intent.action == "SELL":
                        self._execute_paper_sell(
                            qty=decision.approved_qty,
                            market_price=bar.close,
                            note_bn=intent.reason_bn,
                        )
                elif decision.reason_code not in ("NO_ACTION",):
                    self.audit.record(
                        category="RISK",
                        severity="WARNING",
                        event_code=decision.reason_code,
                        message_bn=f"ঝুঁকি ইঞ্জিন অর্ডার ব্লক করেছে: {decision.reason_bn}",
                        metadata={"action": intent.action, "strategy_id": intent.strategy_id},
                    )

            self._record_equity_snapshot()
            return self.get_snapshot()

    def _execute_paper_buy(self, qty: float, market_price: float, note_bn: str) -> None:
        fill_price = market_price * (1.0 + self.slippage_bps / 10000.0)
        notional = qty * fill_price
        fee = notional * (self.fee_bps / 10000.0)
        if notional + fee > self.cash:
            return
        slippage_cost = qty * abs(fill_price - market_price)
        new_qty = self.position_qty + qty
        self.avg_entry_price = (
            (self.position_qty * self.avg_entry_price + qty * fill_price) / new_qty if new_qty > 0 else fill_price
        )
        self.position_qty = new_qty
        self.cash -= notional + fee
        self.total_fees += fee
        self.total_slippage += slippage_cost
        self.total_trades += 1

        trade = PaperTrade(
            timestamp=utc_now_iso(),
            symbol=self.symbol,
            side="BUY",
            quantity=round(qty, 6),
            market_price=round(market_price, 4),
            fill_price=round(fill_price, 4),
            notional=round(notional, 2),
            fee=round(fee, 4),
            slippage_cost=round(slippage_cost, 4),
            realized_pnl=0.0,
            strategy_id=self.active_strategy_id,
            note_bn=note_bn,
        )
        trade.id = self.db.insert_trade(trade)
        self.audit.record(
            category="ORDER",
            severity="INFO",
            event_code="PAPER_BUY_FILLED",
            message_bn=(
                f"[পেপার BUY] {self.symbol} পরিমাণ {trade.quantity:.4f} @ ${trade.fill_price:.2f} "
                f"(ফি ${trade.fee:.2f}, স্লিপেজ ${trade.slippage_cost:.2f})"
            ),
            metadata={"trade_id": trade.id, "notional": trade.notional, "strategy_id": self.active_strategy_id},
        )

    def _execute_paper_sell(self, qty: float, market_price: float, note_bn: str) -> None:
        qty = min(qty, self.position_qty)
        if qty <= 1e-9:
            return
        fill_price = market_price * (1.0 - self.slippage_bps / 10000.0)
        notional = qty * fill_price
        fee = notional * (self.fee_bps / 10000.0)
        slippage_cost = qty * abs(market_price - fill_price)
        realized = (fill_price - self.avg_entry_price) * qty - fee

        self.cash += notional - fee
        self.position_qty = max(0.0, self.position_qty - qty)
        if self.position_qty <= 1e-9:
            self.position_qty = 0.0
            self.avg_entry_price = 0.0

        self.realized_pnl += realized
        self.total_fees += fee
        self.total_slippage += slippage_cost
        self.total_trades += 1
        self.closed_trade_pnls.append(realized)

        trade = PaperTrade(
            timestamp=utc_now_iso(),
            symbol=self.symbol,
            side="SELL",
            quantity=round(qty, 6),
            market_price=round(market_price, 4),
            fill_price=round(fill_price, 4),
            notional=round(notional, 2),
            fee=round(fee, 4),
            slippage_cost=round(slippage_cost, 4),
            realized_pnl=round(realized, 2),
            strategy_id=self.active_strategy_id,
            note_bn=note_bn,
        )
        trade.id = self.db.insert_trade(trade)
        self.audit.record(
            category="ORDER",
            severity="INFO",
            event_code="PAPER_SELL_FILLED",
            message_bn=(
                f"[পেপার SELL] {self.symbol} পরিমাণ {trade.quantity:.4f} @ ${trade.fill_price:.2f} | "
                f"রিয়েলাইজড P&L: ${trade.realized_pnl:+.2f}"
            ),
            metadata={"trade_id": trade.id, "realized_pnl": trade.realized_pnl, "strategy_id": self.active_strategy_id},
        )

    # ---- Backtest & Walk-Forward Lab ----
    def execute_backtest(self, req: BacktestRequest) -> BacktestResponse:
        bars = load_historical_bars(req.symbol)
        strategy = create_strategy(req.strategy_id)

        if isinstance(strategy, RLSandboxStrategy):
            # Strict 60/40 train/test split even in single backtest so we NEVER test on training bars!
            split_idx = int(len(bars) * 0.60)
            strategy.train(
                train_bars=bars[:split_idx],
                episodes=req.rl_episodes,
                fee_bps=req.fee_bps,
                slippage_bps=req.slippage_bps,
                seed=42,
            )
            eval_bars = bars[max(0, split_idx - 36) :]
        else:
            eval_bars = bars

        with self._lock:
            limits = self.risk.limits.model_copy()

        result = run_backtest(
            bars=eval_bars,
            strategy=strategy,
            initial_capital=req.initial_capital,
            fee_bps=req.fee_bps,
            slippage_bps=req.slippage_bps,
            risk_limits=limits,
        )
        run_id = self.db.insert_validation_run(
            timestamp=utc_now_iso(),
            run_type="backtest",
            symbol=req.symbol,
            strategy_id=req.strategy_id,
            gate_passed=None,
            summary=result.metrics.model_dump(),
        )
        result.run_id = run_id
        self.audit.record(
            category="MODEL",
            severity="INFO",
            event_code="BACKTEST_COMPLETED",
            message_bn=(
                f"ব্যাকটেস্ট সম্পন্ন ({req.strategy_id} · {req.symbol}): নিট রিটার্ন "
                f"{result.metrics.net_return_pct:+.2f}%, Sharpe {result.metrics.sharpe_ratio:+.2f}, "
                f"সর্বোচ্চ DD {result.metrics.max_drawdown_pct:.2f}%।"
            ),
            metadata={"run_id": run_id, "fee_bps": req.fee_bps, "slippage_bps": req.slippage_bps},
        )
        return result

    def execute_walk_forward(self, req: WalkForwardRequest) -> WalkForwardResponse:
        bars = load_historical_bars(req.symbol)
        with self._lock:
            limits = self.risk.limits.model_copy()

        result, trained_rl = run_walk_forward_validation(
            bars=bars,
            strategy_id=req.strategy_id,
            n_folds=req.n_folds,
            initial_capital=req.initial_capital,
            fee_bps=req.fee_bps,
            slippage_bps=req.slippage_bps,
            risk_limits=limits,
            rl_episodes=req.rl_episodes,
        )

        with self._lock:
            if req.strategy_id == "rl_sandbox":
                if trained_rl is not None and result.gate_passed:
                    self.strategies["rl_sandbox"] = trained_rl
                else:
                    self.rl_strategy.promotion_status = "FAILED_GATE"
                    self.rl_strategy.last_validation_summary_bn = (
                        f"Walk-Forward গেট ব্যর্থ ({req.symbol}, OOS {result.aggregate_oos_return_pct:+.2f}%, "
                        f"সর্বোচ্চ DD {result.worst_fold_drawdown_pct:.2f}%) — পেপার প্রোমোশন ব্লক।"
                    )
                    # If RL was somehow active, fall back immediately to safe baseline
                    if self.active_strategy_id == "rl_sandbox":
                        self.active_strategy_id = "sma_crossover"

        run_id = self.db.insert_validation_run(
            timestamp=utc_now_iso(),
            run_type="walk_forward",
            symbol=req.symbol,
            strategy_id=req.strategy_id,
            gate_passed=result.gate_passed,
            summary={
                "aggregate_oos_return_pct": result.aggregate_oos_return_pct,
                "aggregate_oos_sharpe": result.aggregate_oos_sharpe,
                "worst_fold_drawdown_pct": result.worst_fold_drawdown_pct,
                "overfitting_gap_pct": result.overfitting_gap_pct,
                "resulting_status": result.resulting_status,
            },
        )
        result.run_id = run_id

        self.audit.record(
            category="MODEL",
            severity="INFO" if result.gate_passed else "WARNING",
            event_code="WALK_FORWARD_PASSED" if result.gate_passed else "WALK_FORWARD_FAILED",
            message_bn=(
                f"Walk-Forward যাচাইকরণ ({req.strategy_id} · {req.symbol}): "
                f"{'পাস (পেপার-অনুমোদিত)' if result.gate_passed else 'ব্যর্থ (ব্লক)'} — "
                f"OOS রিটার্ন {result.aggregate_oos_return_pct:+.2f}%, গ্যাপ {result.overfitting_gap_pct:+.2f}%।"
            ),
            metadata={"run_id": run_id, "gate_passed": result.gate_passed, "status": result.resulting_status},
        )
        return result

    def execute_compare_baselines(self, req: CompareStrategiesRequest) -> CompareStrategiesResponse:
        bars = load_historical_bars(req.symbol)
        with self._lock:
            limits = self.risk.limits.model_copy()
        result = compare_baseline_strategies(
            bars=bars,
            initial_capital=req.initial_capital,
            fee_bps=req.fee_bps,
            slippage_bps=req.slippage_bps,
            risk_limits=limits,
        )
        self.audit.record(
            category="MODEL",
            severity="INFO",
            event_code="BASELINE_COMPARISON_COMPLETED",
            message_bn=f"৪টি বেসলাইন স্ট্র্যাটেজির তুলনামূলক ব্যাকটেস্ট সম্পন্ন ({req.symbol}, {result.bars_tested} বার)।",
            metadata={"symbol": req.symbol, "fee_bps": req.fee_bps, "slippage_bps": req.slippage_bps},
        )
        return result

    def execute_monte_carlo(self, req: MonteCarloRequest) -> MonteCarloResponse:
        bars = load_historical_bars(req.symbol)
        with self._lock:
            limits = self.risk.limits.model_copy()
        result = run_monte_carlo_stress_test(
            bars=bars,
            strategy_id=req.strategy_id,
            initial_capital=req.initial_capital,
            fee_bps=req.fee_bps,
            slippage_bps=req.slippage_bps,
            simulations=req.simulations,
            risk_limits=limits,
            rl_episodes=req.rl_episodes,
        )
        run_id = self.db.insert_validation_run(
            timestamp=utc_now_iso(),
            run_type="monte_carlo",
            symbol=req.symbol,
            strategy_id=req.strategy_id,
            gate_passed=result.prob_kill_switch_breach_pct < 25.0,
            summary={
                "simulations": result.simulations,
                "p5_return_pct": result.p5_return_pct,
                "p50_return_pct": result.p50_return_pct,
                "p95_worst_drawdown_pct": result.p95_worst_drawdown_pct,
                "prob_loss_pct": result.prob_loss_pct,
                "prob_kill_switch_breach_pct": result.prob_kill_switch_breach_pct,
            },
        )
        result.run_id = run_id
        self.audit.record(
            category="MODEL",
            severity="WARNING" if result.prob_kill_switch_breach_pct >= 25.0 else "INFO",
            event_code="MONTE_CARLO_COMPLETED",
            message_bn=(
                f"Monte Carlo স্ট্রেস টেস্ট ({req.strategy_id} · {req.symbol}, {req.simulations} পাথ): "
                f"খারাপ ৫% রিটার্ন {result.p5_return_pct:+.2f}%, ৯৫% সর্বোচ্চ DD {result.p95_worst_drawdown_pct:.2f}%, "
                f"কিল-সুইচ ঝুঁকি {result.prob_kill_switch_breach_pct:.1f}%।"
            ),
            metadata={"run_id": run_id, "prob_kill_switch_breach_pct": result.prob_kill_switch_breach_pct},
        )
        return result

    def upload_custom_csv(self, req: CsvUploadRequest) -> CsvUploadResponse:
        meta = parse_and_save_custom_csv(req.csv_text, req.filename)
        self.audit.record(
            category="SYSTEM",
            severity="INFO",
            event_code="CUSTOM_CSV_UPLOADED",
            message_bn=(
                f"কাস্টম ঐতিহাসিক CSV আপলোড সফল ({meta['filename']}): {meta['bars_loaded']}টি বার লোড হয়েছে "
                f"({meta['start_timestamp']} → {meta['end_timestamp']})।"
            ),
            metadata=meta,
        )
        return CsvUploadResponse(
            filename=meta["filename"],
            bars_loaded=meta["bars_loaded"],
            start_timestamp=meta["start_timestamp"],
            end_timestamp=meta["end_timestamp"],
            min_close=meta["min_close"],
            max_close=meta["max_close"],
            walk_forward_ready=meta["walk_forward_ready"],
            message_bn=(
                f"সফল! '{meta['filename']}' থেকে {meta['bars_loaded']}টি বৈধ OHLCV বার লোড হয়েছে। "
                "এখন ব্যাকটেস্ট, তুলনামূলক পরীক্ষা, Monte Carlo ও পেপার রিপ্লেতে 'CUSTOM-CSV' বেছে নিন।"
            ),
        )

    # ---- Snapshot ----
    def _build_strategy_infos(self) -> list[StrategyInfo]:
        rl = self.rl_strategy
        return [
            StrategyInfo(
                id="sma_crossover",
                name_bn=self.strategies["sma_crossover"].name_bn,
                kind="baseline",
                description_bn=self.strategies["sma_crossover"].description_bn,
                promotion_status="BASELINE_READY",
                paper_usable=True,
                live_usable=False,
                last_validation_summary_bn="ডিফল্ট স্বচ্ছ ট্রেন্ড বেসলাইন — পেপার-ট্রেডিংয়ের জন্য প্রস্তুত।",
            ),
            StrategyInfo(
                id="rsi_mean_reversion",
                name_bn=self.strategies["rsi_mean_reversion"].name_bn,
                kind="baseline",
                description_bn=self.strategies["rsi_mean_reversion"].description_bn,
                promotion_status="BASELINE_READY",
                paper_usable=True,
                live_usable=False,
                last_validation_summary_bn="রেঞ্জ-বাউন্ড RSI বেসলাইন — পেপার-ট্রেডিংয়ের জন্য প্রস্তুত।",
            ),
            StrategyInfo(
                id="macd_trend",
                name_bn=self.strategies["macd_trend"].name_bn,
                kind="baseline",
                description_bn=self.strategies["macd_trend"].description_bn,
                promotion_status="BASELINE_READY",
                paper_usable=True,
                live_usable=False,
                last_validation_summary_bn="MACD মোমেন্টাম + ATR ভোলাটিলিটি-সমন্বিত সাইজিং বেসলাইন।",
            ),
            StrategyInfo(
                id="bollinger_reversion",
                name_bn=self.strategies["bollinger_reversion"].name_bn,
                kind="baseline",
                description_bn=self.strategies["bollinger_reversion"].description_bn,
                promotion_status="BASELINE_READY",
                paper_usable=True,
                live_usable=False,
                last_validation_summary_bn="বলিঞ্জার ব্যান্ড (20, 2σ) + ATR সাইজিং মিন-রিভার্শন বেসলাইন।",
            ),
            StrategyInfo(
                id="rl_sandbox",
                name_bn=rl.name_bn,
                kind="rl_experiment",
                description_bn=rl.description_bn,
                promotion_status=rl.promotion_status,
                paper_usable=rl.promotion_status == "PAPER_ELIGIBLE",
                live_usable=False,
                last_validation_summary_bn=rl.last_validation_summary_bn,
            ),
        ]

    def get_snapshot(self) -> DashboardSnapshot:
        with self._lock:
            price = self._current_price()
            pos_val = self.position_qty * price
            equity = self.cash + pos_val
            unrealized = (price - self.avg_entry_price) * self.position_qty if self.position_qty > 1e-9 else 0.0
            total_pnl = equity - self.initial_capital
            total_pnl_pct = (total_pnl / self.initial_capital * 100.0) if self.initial_capital > 0 else 0.0
            price_chg = (
                (price - self.open_reference_price) / self.open_reference_price * 100.0
                if self.open_reference_price > 0
                else 0.0
            )
            wins = [p for p in self.closed_trade_pnls if p > 0]
            win_rate = (len(wins) / len(self.closed_trade_pnls) * 100.0) if self.closed_trade_pnls else 0.0

            risk_status = self.risk.build_status(
                equity=equity,
                position_value=pos_val,
                last_tick_epoch=self.feed.last_tick_epoch,
            )

            if self.risk.emergency_stop_active or self.risk.auto_stopped:
                worker_status = "HALTED"
            elif self.running:
                worker_status = "RUNNING"
            else:
                worker_status = "PAUSED"

            return DashboardSnapshot(
                trading_mode="paper",
                live_mode_locked=True,
                paper_only_notice_bn=(
                    "পেপার-ট্রেডিং সিমুলেশন মোড (লাইভ অর্ডার হার্ড-লকড বন্ধ)। "
                    "কোনো বাস্তব টাকা ঝুঁকিতে নেই; ট্রেডিংয়ে লাভের কোনো নিশ্চয়তা নেই।"
                ),
                worker_status=worker_status,
                worker_heartbeat=self.worker_heartbeat,
                symbol=self.symbol,
                active_strategy=self.active_strategy_id,
                tick_interval_seconds=self.tick_interval_seconds,
                fee_bps=self.fee_bps,
                slippage_bps=self.slippage_bps,
                tick_count=self.tick_count,
                current_price=round(price, 4),
                price_change_pct=round(price_chg, 2),
                initial_capital=round(self.initial_capital, 2),
                cash=round(self.cash, 2),
                position_qty=round(self.position_qty, 6),
                avg_entry_price=round(self.avg_entry_price, 4),
                position_value=round(pos_val, 2),
                equity=round(equity, 2),
                total_pnl=round(total_pnl, 2),
                total_pnl_pct=round(total_pnl_pct, 2),
                realized_pnl=round(self.realized_pnl, 2),
                unrealized_pnl=round(unrealized, 2),
                total_fees=round(self.total_fees, 2),
                total_slippage=round(self.total_slippage, 2),
                total_trades=self.total_trades,
                win_rate_pct=round(win_rate, 1),
                last_signal=self.last_signal,
                risk=risk_status,
                strategies=self._build_strategy_infos(),
                equity_curve=self.db.list_equity_points(limit=180),
                recent_trades=self.db.list_trades(limit=50),
                recent_audit_logs=self.db.list_audit_logs(limit=60),
                available_symbols=get_symbol_catalog(),
                custom_csv_info=get_custom_csv_info(),
            )

    async def background_loop(self, stop_event: asyncio.Event) -> None:
        """Async worker loop that advances ticks when running and keeps heartbeat fresh."""
        while not stop_event.is_set():
            try:
                if self.running:
                    self.step_once()
                else:
                    self.worker_heartbeat = utc_now_iso()
            except Exception as exc:
                self.audit.record(
                    category="SYSTEM",
                    severity="CRITICAL",
                    event_code="WORKER_LOOP_EXCEPTION",
                    message_bn=f"ওয়ার্কার লুপে অপ্রত্যাশিত ত্রুটি — নিরাপত্তার জন্য বিরতি: {exc}",
                )
                self.running = False
            await asyncio.sleep(max(0.25, self.tick_interval_seconds))
