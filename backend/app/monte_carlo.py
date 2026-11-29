"""Deterministic Bootstrap Monte Carlo Stress Test Engine (Tail-Risk & Kill-Switch Analysis).

Purpose:
- Resamples closed-trade returns (after fees & slippage) across N random orderings
  to expose sequence-of-returns risk, worst-case drawdowns, and probability of
  breaching the RiskEngine's max-drawdown kill switch.
- Honest risk tool: shows downside tail scenarios (P5 worst-case), never profit promises.
"""

from __future__ import annotations

import math
import random
from typing import Any, Optional

from app.backtest import create_strategy, run_backtest
from app.models import Bar, MonteCarloResponse, RiskLimits, StrategyId
from app.strategies.rl_agent import RLSandboxStrategy


def _percentile(sorted_vals: list[float], pct: float) -> float:
    if not sorted_vals:
        return 0.0
    idx = (len(sorted_vals) - 1) * (pct / 100.0)
    lo = int(math.floor(idx))
    hi = int(math.ceil(idx))
    if lo == hi:
        return sorted_vals[lo]
    weight = idx - lo
    return sorted_vals[lo] * (1.0 - weight) + sorted_vals[hi] * weight


def run_monte_carlo_stress_test(
    bars: list[Bar],
    strategy_id: StrategyId,
    initial_capital: float = 10000.0,
    fee_bps: float = 10.0,
    slippage_bps: float = 5.0,
    simulations: int = 500,
    risk_limits: Optional[RiskLimits] = None,
    rl_episodes: int = 25,
    seed: int = 2026,
) -> MonteCarloResponse:
    """Run bootstrap Monte Carlo trade-sequence resampling on closed backtest trades."""
    limits = risk_limits or RiskLimits()
    strategy = create_strategy(strategy_id)

    if isinstance(strategy, RLSandboxStrategy):
        split_idx = int(len(bars) * 0.60)
        strategy.train(
            train_bars=bars[:split_idx],
            episodes=rl_episodes,
            fee_bps=fee_bps,
            slippage_bps=slippage_bps,
            seed=42,
        )
        eval_bars = bars[max(0, split_idx - 36) :]
    else:
        eval_bars = bars

    bt = run_backtest(
        bars=eval_bars,
        strategy=strategy,
        initial_capital=initial_capital,
        fee_bps=fee_bps,
        slippage_bps=slippage_bps,
        risk_limits=limits,
    )

    # Extract closed SELL trades (each carries realized P&L net of fee & slippage)
    closed_trades = [t for t in bt.sample_trades if t.side == "SELL"]
    if len(closed_trades) < 3:
        raise ValueError(
            f"Monte Carlo স্ট্রেস টেস্টের জন্য কমপক্ষে ৩টি ক্লোজড ট্রেড প্রয়োজন "
            f"(এই স্ট্র্যাটেজি/ডেটাসেটে {len(closed_trades)}টি ক্লোজড ট্রেড পাওয়া গেছে)।"
        )

    # Convert each closed trade P&L to fractional impact on initial capital
    trade_returns = [t.realized_pnl / initial_capital for t in closed_trades]
    horizon = max(12, len(trade_returns))
    rng = random.Random(seed)

    final_equities: list[float] = []
    final_returns: list[float] = []
    max_drawdowns: list[float] = []
    kill_switch_breaches = 0
    loss_runs = 0
    # Store equity step matrix across simulations to compute P5/P50/P95 fan paths
    step_buckets: list[list[float]] = [[] for _ in range(horizon + 1)]

    for _ in range(simulations):
        eq = float(initial_capital)
        peak = eq
        worst_dd = 0.0
        step_buckets[0].append(eq)

        for step_idx in range(1, horizon + 1):
            r = rng.choice(trade_returns)
            eq = max(1.0, eq * (1.0 + r))
            if eq > peak:
                peak = eq
            dd = ((peak - eq) / peak) * 100.0 if peak > 0 else 0.0
            if dd > worst_dd:
                worst_dd = dd
            step_buckets[step_idx].append(eq)

        final_equities.append(eq)
        final_returns.append(((eq - initial_capital) / initial_capital) * 100.0)
        max_drawdowns.append(worst_dd)
        if eq < initial_capital:
            loss_runs += 1
        if worst_dd >= limits.max_drawdown_limit_pct:
            kill_switch_breaches += 1

    sorted_eq = sorted(final_equities)
    sorted_ret = sorted(final_returns)
    sorted_dd = sorted(max_drawdowns)

    p5_eq = round(_percentile(sorted_eq, 5), 2)
    p50_eq = round(_percentile(sorted_eq, 50), 2)
    p95_eq = round(_percentile(sorted_eq, 95), 2)

    p5_ret = round(_percentile(sorted_ret, 5), 2)
    p50_ret = round(_percentile(sorted_ret, 50), 2)
    p95_ret = round(_percentile(sorted_ret, 95), 2)

    med_dd = round(_percentile(sorted_dd, 50), 2)
    p95_dd = round(_percentile(sorted_dd, 95), 2)

    prob_loss = round((loss_runs / simulations) * 100.0, 1)
    prob_ks = round((kill_switch_breaches / simulations) * 100.0, 1)

    percentile_paths: list[dict[str, Any]] = []
    for step_idx, vals in enumerate(step_buckets):
        s_vals = sorted(vals)
        percentile_paths.append(
            {
                "trade": step_idx,
                "p5": round(_percentile(s_vals, 5), 2),
                "p50": round(_percentile(s_vals, 50), 2),
                "p95": round(_percentile(s_vals, 95), 2),
            }
        )

    # 8-bin return histogram
    min_r = sorted_ret[0]
    max_r = sorted_ret[-1]
    span = max(0.5, max_r - min_r)
    bins = 8
    bin_w = span / bins
    hist_counts = [0] * bins
    for rv in sorted_ret:
        b = min(bins - 1, max(0, int((rv - min_r) / bin_w)))
        hist_counts[b] += 1
    histogram = [
        {
            "range": f"{min_r + i * bin_w:+.1f}%..{min_r + (i + 1) * bin_w:+.1f}%",
            "count": hist_counts[i],
        }
        for i in range(bins)
    ]

    if prob_ks >= 25.0 or p5_ret <= -limits.max_drawdown_limit_pct:
        interpretation = (
            f"উচ্চ টেইল-রিস্ক সতর্কতা: {simulations}টি সিমুলেশনের {prob_ks:.1f}% ক্ষেত্রে "
            f"ম্যাক্স ড্রডাউন কিল সুইচ ({limits.max_drawdown_limit_pct:.1f}%) ছুঁয়েছে এবং "
            f"সবচেয়ে খারাপ ৫% অবস্থায় রিটার্ন {p5_ret:+.2f}% পর্যন্ত নেমেছে। পজিশন সাইজ আরও ছোট করা উচিত।"
        )
    elif prob_loss > 45.0:
        interpretation = (
            f"মাঝারি ঝুঁকি: {prob_loss:.1f}% সিমুলেটেড পাথে লোকসান হয়েছে (মিডিয়ান {p50_ret:+.2f}%, "
            f"খারাপ ৫% কেস {p5_ret:+.2f}%)। আরও দীর্ঘ ডেটা ও Walk-Forward যাচাই প্রয়োজন।"
        )
    else:
        interpretation = (
            f"তুলনামূলক নিয়ন্ত্রিত ড্রডাউন: {simulations}টি রিশাফলড পাথে ৯৫তম পার্সেন্টাইল ড্রডাউন "
            f"{p95_dd:.2f}% এবং কিল-সুইচ ছোঁয়ার সম্ভাবনা {prob_ks:.1f}% (লোকসানের সম্ভাবনা {prob_loss:.1f}%)।"
        )

    return MonteCarloResponse(
        symbol=bars[0].symbol,
        strategy_id=strategy_id,
        simulations=simulations,
        closed_trades_sampled=len(closed_trades),
        initial_capital=round(initial_capital, 2),
        p5_final_equity=p5_eq,
        p50_final_equity=p50_eq,
        p95_final_equity=p95_eq,
        p5_return_pct=p5_ret,
        p50_return_pct=p50_ret,
        p95_return_pct=p95_ret,
        median_max_drawdown_pct=med_dd,
        p95_worst_drawdown_pct=p95_dd,
        prob_loss_pct=prob_loss,
        prob_kill_switch_breach_pct=prob_ks,
        kill_switch_limit_pct=limits.max_drawdown_limit_pct,
        percentile_paths=percentile_paths,
        return_histogram=histogram,
        interpretation_bn=interpretation,
        disclaimer_bn=(
            "সতর্কতা: Monte Carlo বুটস্ট্র্যাপ অতীত ট্রেডের বণ্টন পুনরায় সাজিয়ে ঝুঁকির ধারণা দেয়; "
            "এটি বাস্তব মার্কেটের অপ্রত্যাশিত ব্ল্যাক-সোয়ান ঝুঁকি পুরোপুরি ধরতে পারে না এবং লাভের নিশ্চয়তা দেয় না।"
        ),
    )
