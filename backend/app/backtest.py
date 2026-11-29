"""Event-driven historical backtester with realistic fees, slippage, and independent RiskEngine.

Anti-look-ahead guarantee:
- Strategy sees bars[:t+1] (through bar t close).
- Any approved order fills at bar t+1 OPEN price with adverse slippage and trading fee.
"""

from __future__ import annotations

import math
from typing import Any, Optional

from app.models import (
    BacktestMetrics,
    BacktestResponse,
    Bar,
    CompareStrategiesResponse,
    CompareStrategyRow,
    PaperTrade,
    RiskLimits,
    StrategyId,
)
from app.risk_engine import RiskEngine
from app.strategies.base import BaseStrategy
from app.strategies.baseline import (
    BollingerReversionStrategy,
    MACDTrendATRStrategy,
    RSIMeanReversionStrategy,
    SMACrossoverStrategy,
)
from app.strategies.rl_agent import RLSandboxStrategy


BASELINE_STRATEGY_IDS: list[StrategyId] = [
    "sma_crossover",
    "rsi_mean_reversion",
    "macd_trend",
    "bollinger_reversion",
]


def create_strategy(strategy_id: StrategyId) -> BaseStrategy:
    if strategy_id == "sma_crossover":
        return SMACrossoverStrategy()
    if strategy_id == "rsi_mean_reversion":
        return RSIMeanReversionStrategy()
    if strategy_id == "macd_trend":
        return MACDTrendATRStrategy()
    if strategy_id == "bollinger_reversion":
        return BollingerReversionStrategy()
    if strategy_id == "rl_sandbox":
        return RLSandboxStrategy()
    raise ValueError(f"অজানা স্ট্র্যাটেজি আইডি: {strategy_id}")


def _compute_sharpe_sortino(equity_values: list[float], periods_per_year: float = 24.0 * 252.0) -> tuple[float, float]:
    if len(equity_values) < 3:
        return 0.0, 0.0
    rets: list[float] = []
    for i in range(1, len(equity_values)):
        prev = equity_values[i - 1]
        if prev > 0:
            rets.append((equity_values[i] - prev) / prev)
    if len(rets) < 2:
        return 0.0, 0.0
    mean_r = sum(rets) / len(rets)
    var = sum((r - mean_r) ** 2 for r in rets) / (len(rets) - 1)
    std = math.sqrt(max(0.0, var))
    sharpe = (mean_r / std) * math.sqrt(periods_per_year) if std > 1e-12 else 0.0

    neg = [r for r in rets if r < 0]
    if len(neg) >= 2:
        down_var = sum(r * r for r in neg) / len(neg)
        down_std = math.sqrt(max(0.0, down_var))
        sortino = (mean_r / down_std) * math.sqrt(periods_per_year) if down_std > 1e-12 else 0.0
    else:
        sortino = sharpe
    return round(max(-15.0, min(15.0, sharpe)), 3), round(max(-15.0, min(15.0, sortino)), 3)


def run_backtest(
    bars: list[Bar],
    strategy: BaseStrategy,
    initial_capital: float = 10000.0,
    fee_bps: float = 10.0,
    slippage_bps: float = 5.0,
    risk_limits: Optional[RiskLimits] = None,
    day_bars: int = 24,
) -> BacktestResponse:
    """Execute a deterministic backtest with transaction costs and RiskEngine enforcement."""
    if len(bars) < strategy.warmup_bars + 5:
        raise ValueError("ব্যাকটেস্ট চালানোর জন্য পর্যাপ্ত ঐতিহাসিক বার নেই।")

    risk = RiskEngine(initial_equity=initial_capital, limits=risk_limits or RiskLimits())
    cash = float(initial_capital)
    position_qty = 0.0
    avg_entry_price = 0.0
    total_fees = 0.0
    total_slippage = 0.0
    risk_blocks = 0
    kill_switch_triggered = False

    trades: list[PaperTrade] = []
    closed_pnls: list[float] = []
    equity_points: list[dict[str, Any]] = []
    equity_series: list[float] = []

    start_idx = strategy.warmup_bars
    start_price = bars[start_idx].open
    end_price = bars[-1].close
    buy_hold_pct = ((end_price - start_price) / start_price * 100.0) if start_price > 0 else 0.0

    for t in range(start_idx, len(bars) - 1):
        bar = bars[t]
        next_bar = bars[t + 1]

        # Reset daily loss baseline every simulated trading day (24 hourly bars)
        if (t - start_idx) % day_bars == 0:
            cur_eq = cash + position_qty * bar.close
            risk.day_start_equity = cur_eq
            # Daily loss auto-stop resets on new trading day, but Max Drawdown Kill Switch NEVER auto-resets!
            if risk.auto_stopped and risk.halt_code == "AUTO_STOP_DAILY_LOSS":
                risk.clear_halt()

        equity_before = cash + position_qty * bar.close
        dd_pct = risk.compute_drawdown_pct(equity_before)
        equity_series.append(equity_before)

        # Downsample equity curve gracefully for clean charting (keep <= 160 points)
        stride = max(1, (len(bars) - start_idx) // 140)
        if (t - start_idx) % stride == 0 or t == len(bars) - 2:
            bh_eq = initial_capital * (bar.close / start_price) if start_price > 0 else initial_capital
            equity_points.append(
                {
                    "timestamp": bar.timestamp,
                    "step": t - start_idx,
                    "equity": round(equity_before, 2),
                    "benchmark": round(bh_eq, 2),
                    "drawdown_pct": round(dd_pct, 2),
                    "price": round(bar.close, 4),
                }
            )

        healthy, halt_code, _ = risk.check_health(
            equity=equity_before,
            last_tick_epoch=0.0,
            now_epoch=0.0,
            check_staleness=False,
        )
        if not healthy:
            if halt_code == "KILL_SWITCH_MAX_DRAWDOWN":
                kill_switch_triggered = True
            # Flatten open position on kill switch / daily loss halt at next_bar open
            if position_qty > 1e-9:
                mkt_p = next_bar.open
                fill_p = mkt_p * (1.0 - slippage_bps / 10000.0)
                notional = position_qty * fill_p
                fee = notional * (fee_bps / 10000.0)
                slip_cost = position_qty * abs(mkt_p - fill_p)
                realized = (fill_p - avg_entry_price) * position_qty - fee
                cash += notional - fee
                total_fees += fee
                total_slippage += slip_cost
                closed_pnls.append(realized)
                trades.append(
                    PaperTrade(
                        timestamp=next_bar.timestamp,
                        symbol=bar.symbol,
                        side="SELL",
                        quantity=round(position_qty, 6),
                        market_price=round(mkt_p, 4),
                        fill_price=round(fill_p, 4),
                        notional=round(notional, 2),
                        fee=round(fee, 4),
                        slippage_cost=round(slip_cost, 4),
                        realized_pnl=round(realized, 2),
                        strategy_id=strategy.strategy_id,
                        note_bn=f"ঝুঁকি কিল-সুইচ ({halt_code}) দ্বারা স্বয়ংক্রিয় পজিশন ক্লোজ।",
                    )
                )
                position_qty = 0.0
                avg_entry_price = 0.0
            continue

        # Strategy observes strictly historical bars up to index t
        intent = strategy.decide(
            bars=bars[: t + 1],
            position_qty=position_qty,
            cash=cash,
            equity=equity_before,
        )
        if intent.action == "HOLD":
            continue

        exec_price_mkt = next_bar.open
        decision = risk.evaluate_intent(
            intent=intent,
            cash=cash,
            position_qty=position_qty,
            current_price=exec_price_mkt,
            equity=equity_before,
            trading_mode="paper",
            fee_bps=fee_bps,
            slippage_bps=slippage_bps,
        )
        if not decision.approved:
            if decision.reason_code not in ("NO_ACTION", "SHORT_SELLING_BLOCKED", "POSITION_LIMIT_REACHED"):
                risk_blocks += 1
            elif decision.reason_code == "POSITION_LIMIT_REACHED":
                risk_blocks += 1
            continue

        qty = decision.approved_qty
        if intent.action == "BUY":
            fill_p = exec_price_mkt * (1.0 + slippage_bps / 10000.0)
            notional = qty * fill_p
            fee = notional * (fee_bps / 10000.0)
            slip_cost = qty * abs(fill_p - exec_price_mkt)
            if notional + fee > cash:
                risk_blocks += 1
                continue
            new_total_qty = position_qty + qty
            avg_entry_price = (
                (position_qty * avg_entry_price + qty * fill_p) / new_total_qty if new_total_qty > 0 else fill_p
            )
            position_qty = new_total_qty
            cash -= notional + fee
            total_fees += fee
            total_slippage += slip_cost
            trades.append(
                PaperTrade(
                    timestamp=next_bar.timestamp,
                    symbol=bar.symbol,
                    side="BUY",
                    quantity=round(qty, 6),
                    market_price=round(exec_price_mkt, 4),
                    fill_price=round(fill_p, 4),
                    notional=round(notional, 2),
                    fee=round(fee, 4),
                    slippage_cost=round(slip_cost, 4),
                    realized_pnl=0.0,
                    strategy_id=strategy.strategy_id,
                    note_bn=intent.reason_bn,
                )
            )
        elif intent.action == "SELL":
            fill_p = exec_price_mkt * (1.0 - slippage_bps / 10000.0)
            qty = min(qty, position_qty)
            notional = qty * fill_p
            fee = notional * (fee_bps / 10000.0)
            slip_cost = qty * abs(exec_price_mkt - fill_p)
            realized = (fill_p - avg_entry_price) * qty - fee
            cash += notional - fee
            position_qty = max(0.0, position_qty - qty)
            if position_qty <= 1e-9:
                position_qty = 0.0
                avg_entry_price = 0.0
            total_fees += fee
            total_slippage += slip_cost
            closed_pnls.append(realized)
            trades.append(
                PaperTrade(
                    timestamp=next_bar.timestamp,
                    symbol=bar.symbol,
                    side="SELL",
                    quantity=round(qty, 6),
                    market_price=round(exec_price_mkt, 4),
                    fill_price=round(fill_p, 4),
                    notional=round(notional, 2),
                    fee=round(fee, 4),
                    slippage_cost=round(slip_cost, 4),
                    realized_pnl=round(realized, 2),
                    strategy_id=strategy.strategy_id,
                    note_bn=intent.reason_bn,
                )
            )

    final_equity = cash + position_qty * bars[-1].close
    equity_series.append(final_equity)
    max_dd = risk.compute_drawdown_pct(final_equity)
    # Track highest drawdown observed over the whole equity series
    peak = initial_capital
    for eq in equity_series:
        peak = max(peak, eq)
        if peak > 0:
            max_dd = max(max_dd, (peak - eq) / peak * 100.0)

    net_pnl = final_equity - initial_capital
    total_costs = total_fees + total_slippage
    gross_pnl = net_pnl + total_costs

    net_return_pct = (net_pnl / initial_capital) * 100.0
    gross_return_pct = (gross_pnl / initial_capital) * 100.0
    cost_drag_pct = (total_costs / initial_capital) * 100.0

    sharpe, sortino = _compute_sharpe_sortino(equity_series)

    wins = [p for p in closed_pnls if p > 0]
    losses = [-p for p in closed_pnls if p < 0]
    win_rate = (len(wins) / len(closed_pnls) * 100.0) if closed_pnls else 0.0
    if losses and sum(losses) > 0:
        profit_factor = sum(wins) / sum(losses)
    elif wins:
        profit_factor = 9.99
    else:
        profit_factor = 0.0

    metrics = BacktestMetrics(
        initial_capital=round(initial_capital, 2),
        final_equity=round(final_equity, 2),
        net_return_pct=round(net_return_pct, 2),
        gross_return_pct=round(gross_return_pct, 2),
        benchmark_buy_hold_pct=round(buy_hold_pct, 2),
        total_fees=round(total_fees, 2),
        total_slippage=round(total_slippage, 2),
        cost_drag_pct=round(cost_drag_pct, 3),
        max_drawdown_pct=round(max_dd, 2),
        sharpe_ratio=sharpe,
        sortino_ratio=sortino,
        win_rate_pct=round(win_rate, 1),
        profit_factor=round(min(99.9, profit_factor), 2),
        total_trades=len(trades),
        closed_trades=len(closed_pnls),
        risk_blocks_count=risk_blocks,
        kill_switch_triggered=kill_switch_triggered,
    )

    return BacktestResponse(
        symbol=bars[0].symbol,
        strategy_id=strategy.strategy_id,
        fee_bps=fee_bps,
        slippage_bps=slippage_bps,
        bars_tested=len(bars) - start_idx,
        metrics=metrics,
        equity_curve=equity_points,
        sample_trades=trades[-200:],
        disclaimer_bn=(
            "সতর্কতা: অতীত/সিমুলেটেড ব্যাকটেস্টের ফলাফল ভবিষ্যৎ লাভের কোনো নিশ্চয়তা দেয় না। "
            "ফি, স্লিপেজ ও ওভারফিটিং বাস্তব মার্কেটে রিটার্ন কমিয়ে দিতে পারে।"
        ),
    )


def compare_baseline_strategies(
    bars: list[Bar],
    initial_capital: float = 10000.0,
    fee_bps: float = 10.0,
    slippage_bps: float = 5.0,
    risk_limits: Optional[RiskLimits] = None,
) -> CompareStrategiesResponse:
    """Run all 4 transparent baseline strategies side-by-side on identical data and costs."""
    rows: list[CompareStrategyRow] = []
    benchmark_bh = 0.0
    bars_tested = 0

    for strat_id in BASELINE_STRATEGY_IDS:
        strat = create_strategy(strat_id)
        res = run_backtest(
            bars=bars,
            strategy=strat,
            initial_capital=initial_capital,
            fee_bps=fee_bps,
            slippage_bps=slippage_bps,
            risk_limits=risk_limits,
        )
        m = res.metrics
        benchmark_bh = m.benchmark_buy_hold_pct
        bars_tested = res.bars_tested
        rows.append(
            CompareStrategyRow(
                strategy_id=strat_id,
                name_bn=strat.name_bn,
                net_return_pct=m.net_return_pct,
                gross_return_pct=m.gross_return_pct,
                cost_drag_pct=m.cost_drag_pct,
                max_drawdown_pct=m.max_drawdown_pct,
                sharpe_ratio=m.sharpe_ratio,
                win_rate_pct=m.win_rate_pct,
                total_trades=m.total_trades,
                kill_switch_triggered=m.kill_switch_triggered,
            )
        )

    rows.sort(key=lambda r: r.sharpe_ratio, reverse=True)
    return CompareStrategiesResponse(
        symbol=bars[0].symbol,
        bars_tested=bars_tested,
        fee_bps=fee_bps,
        slippage_bps=slippage_bps,
        benchmark_buy_hold_pct=benchmark_bh,
        rows=rows,
        note_bn=(
            "একই ঐতিহাসিক ডেটা, কমিশন ফি, স্লিপেজ এবং স্বাধীন ঝুঁকি সীমায় ৪টি বেসলাইন "
            "স্ট্র্যাটেজির তুলনামূলক রিপোর্ট। অতীত ফলাফল ভবিষ্যৎ লাভের নিশ্চয়তা নয়।"
        ),
    )
