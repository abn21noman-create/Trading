"""Walk-Forward Validation & Model Promotion Gate (Paper-Only Verification).

Purpose:
- Prevents overfitting by evaluating strictly on unseen future Out-Of-Sample (OOS) folds.
- Compares every candidate strategy (especially RL experiments) directly against
  the deterministic SMA Crossover baseline on identical OOS windows.
- Gates RL promotion: RL cannot move from UNVERIFIED to PAPER_ELIGIBLE unless all
  risk, trade-activity, OOS performance, and overfitting-gap checks pass.
- NEVER promotes any model to Live Trading.
"""

from __future__ import annotations

from typing import Optional

from app.backtest import create_strategy, run_backtest
from app.models import (
    Bar,
    PromotionStatus,
    RiskLimits,
    StrategyId,
    WalkForwardFoldResult,
    WalkForwardResponse,
)
from app.strategies.baseline import SMACrossoverStrategy
from app.strategies.rl_agent import RLSandboxStrategy


def run_walk_forward_validation(
    bars: list[Bar],
    strategy_id: StrategyId,
    n_folds: int = 4,
    initial_capital: float = 10000.0,
    fee_bps: float = 10.0,
    slippage_bps: float = 5.0,
    risk_limits: Optional[RiskLimits] = None,
    rl_episodes: int = 25,
) -> tuple[WalkForwardResponse, Optional[RLSandboxStrategy]]:
    """Run expanding-window Walk-Forward validation and return verdict + trained RL (if applicable)."""
    limits = risk_limits or RiskLimits()
    total_bars = len(bars)
    if total_bars < 260:
        raise ValueError("Walk-Forward যাচাইকরণের জন্য কমপক্ষে ২৬০টি ঐতিহাসিক বার প্রয়োজন।")

    # Expanding train window: first 45% is initial train, remaining 55% split into n_folds OOS test slices
    initial_train_len = int(total_bars * 0.45)
    oos_total = total_bars - initial_train_len
    fold_test_len = max(55, oos_total // n_folds)

    folds: list[WalkForwardFoldResult] = []
    compounded_oos = 1.0
    compounded_base = 1.0
    in_sample_returns: list[float] = []
    oos_returns: list[float] = []
    oos_sharpes: list[float] = []
    worst_dd = 0.0
    total_oos_trades = 0

    for fold_idx in range(n_folds):
        train_end = initial_train_len + fold_idx * fold_test_len
        test_end = min(total_bars, train_end + fold_test_len)
        if test_end - train_end < 45:
            break

        train_slice = bars[:train_end]
        # Provide warmup lookback bars immediately preceding test slice (strictly historical, no future leakage)
        warmup = 36
        test_with_warmup = bars[max(0, train_end - warmup) : test_end]

        candidate = create_strategy(strategy_id)
        if isinstance(candidate, RLSandboxStrategy):
            candidate.train(
                train_bars=train_slice,
                episodes=rl_episodes,
                fee_bps=fee_bps,
                slippage_bps=slippage_bps,
                seed=42 + fold_idx * 17,
            )

        is_res = run_backtest(
            bars=train_slice,
            strategy=candidate,
            initial_capital=initial_capital,
            fee_bps=fee_bps,
            slippage_bps=slippage_bps,
            risk_limits=limits,
        )
        oos_res = run_backtest(
            bars=test_with_warmup,
            strategy=candidate,
            initial_capital=initial_capital,
            fee_bps=fee_bps,
            slippage_bps=slippage_bps,
            risk_limits=limits,
        )
        base_res = run_backtest(
            bars=test_with_warmup,
            strategy=SMACrossoverStrategy(),
            initial_capital=initial_capital,
            fee_bps=fee_bps,
            slippage_bps=slippage_bps,
            risk_limits=limits,
        )

        compounded_oos *= 1.0 + oos_res.metrics.net_return_pct / 100.0
        compounded_base *= 1.0 + base_res.metrics.net_return_pct / 100.0
        in_sample_returns.append(is_res.metrics.net_return_pct)
        oos_returns.append(oos_res.metrics.net_return_pct)
        oos_sharpes.append(oos_res.metrics.sharpe_ratio)
        worst_dd = max(worst_dd, oos_res.metrics.max_drawdown_pct)
        total_oos_trades += oos_res.metrics.total_trades

        folds.append(
            WalkForwardFoldResult(
                fold=fold_idx + 1,
                train_bars=len(train_slice),
                test_bars=test_end - train_end,
                in_sample_return_pct=is_res.metrics.net_return_pct,
                oos_return_pct=oos_res.metrics.net_return_pct,
                oos_sharpe=oos_res.metrics.sharpe_ratio,
                oos_max_drawdown_pct=oos_res.metrics.max_drawdown_pct,
                oos_trades=oos_res.metrics.total_trades,
                baseline_oos_return_pct=base_res.metrics.net_return_pct,
                baseline_oos_sharpe=base_res.metrics.sharpe_ratio,
            )
        )

    agg_oos_return_pct = round((compounded_oos - 1.0) * 100.0, 2)
    base_agg_oos_return_pct = round((compounded_base - 1.0) * 100.0, 2)
    avg_oos_sharpe = round(sum(oos_sharpes) / max(1, len(oos_sharpes)), 3)
    avg_is = sum(in_sample_returns) / max(1, len(in_sample_returns))
    avg_oos = sum(oos_returns) / max(1, len(oos_returns))
    overfitting_gap = round(avg_is - avg_oos, 2)

    # Strict Paper-Promotion Gate criteria
    check_trades = total_oos_trades >= 4
    check_dd = worst_dd <= limits.max_drawdown_limit_pct
    check_perf = agg_oos_return_pct > -2.0 and avg_oos_sharpe >= -0.25
    check_overfit = overfitting_gap <= 15.0

    gate_checks = [
        {
            "id": "min_oos_trades",
            "label_bn": "ন্যূনতম Out-of-Sample ট্রেড সংখ্যা (≥ 4)",
            "passed": check_trades,
            "detail": f"{total_oos_trades}টি OOS ট্রেড",
        },
        {
            "id": "max_drawdown",
            "label_bn": f"সর্বোচ্চ ফোল্ড ড্রডাউন সীমা (≤ {limits.max_drawdown_limit_pct:.1f}%)",
            "passed": check_dd,
            "detail": f"সর্বোচ্চ ফোল্ড DD: {worst_dd:.2f}%",
        },
        {
            "id": "oos_risk_return",
            "label_bn": "Out-of-Sample রিটার্ন (> -2%) ও Sharpe (≥ -0.25)",
            "passed": check_perf,
            "detail": f"OOS রিটার্ন {agg_oos_return_pct:+.2f}%, Sharpe {avg_oos_sharpe:+.2f}",
        },
        {
            "id": "overfitting_gap",
            "label_bn": "ওভারফিটিং গ্যাপ (In-Sample − OOS ≤ 15%)",
            "passed": check_overfit,
            "detail": f"গ্যাপ {overfitting_gap:+.2f}%",
        },
    ]

    gate_passed = all(c["passed"] for c in gate_checks)

    trained_rl: Optional[RLSandboxStrategy] = None
    if strategy_id == "rl_sandbox":
        resulting_status: PromotionStatus = "PAPER_ELIGIBLE" if gate_passed else "FAILED_GATE"
        if gate_passed:
            # Train final frozen RL policy on historical data for isolated paper forward-testing
            trained_rl = RLSandboxStrategy()
            trained_rl.train(
                train_bars=bars,
                episodes=rl_episodes,
                fee_bps=fee_bps,
                slippage_bps=slippage_bps,
                seed=777,
            )
            trained_rl.promotion_status = "PAPER_ELIGIBLE"
            trained_rl.last_validation_summary_bn = (
                f"Walk-Forward পাস ({len(folds)} ফোল্ড, OOS {agg_oos_return_pct:+.2f}%, "
                f"সর্বোচ্চ DD {worst_dd:.2f}%) — শুধুমাত্র পেপার-ট্রেডিংয়ের জন্য অনুমোদিত।"
            )
            verdict_bn = (
                "Walk-Forward গেট পাস করেছে! RL স্যান্ডবক্স এজেন্ট এখন শুধুমাত্র পেপার-ট্রেডিংয়ে "
                "পরীক্ষা করার জন্য সক্রিয় করা যাবে। এটি কখনোই স্বয়ংক্রিয়ভাবে লাইভ অ্যাকাউন্টে যাবে না।"
            )
        else:
            verdict_bn = (
                "Walk-Forward গেট ব্যর্থ! ওভারফিটিং, দুর্বল Out-of-Sample ফলাফল বা ঝুঁকি সীমার কারণে "
                "RL এজেন্টটিকে পেপার-প্রোমোশন থেকে ব্লক করা হয়েছে। আগে বেসলাইন স্ট্র্যাটেজি ও ডেটা পর্যালোচনা করুন।"
            )
    else:
        resulting_status = "BASELINE_READY"
        verdict_bn = (
            f"বেসলাইন স্ট্র্যাটেজি ({strategy_id}) Walk-Forward রিপোর্ট সম্পন্ন: "
            f"মোট OOS রিটার্ন {agg_oos_return_pct:+.2f}%, গড় OOS Sharpe {avg_oos_sharpe:+.2f}।"
        )

    response = WalkForwardResponse(
        symbol=bars[0].symbol,
        strategy_id=strategy_id,
        n_folds=len(folds),
        folds=folds,
        aggregate_oos_return_pct=agg_oos_return_pct,
        aggregate_oos_sharpe=avg_oos_sharpe,
        worst_fold_drawdown_pct=round(worst_dd, 2),
        total_oos_trades=total_oos_trades,
        baseline_aggregate_oos_return_pct=base_agg_oos_return_pct,
        overfitting_gap_pct=overfitting_gap,
        gate_passed=gate_passed,
        resulting_status=resulting_status,
        verdict_bn=verdict_bn,
        gate_checks=gate_checks,
        live_note_bn=(
            "গুরুত্বপূর্ণ: Walk-Forward পাস মানেই বাস্তব ট্রেডিংয়ে লাভের নিশ্চয়তা নয়। "
            "দীর্ঘ পেপার-ট্রেডিং পরীক্ষা, ঝুঁকি যাচাই, বাংলাদেশ রেগুলেশন ও আপনার স্পষ্ট অনুমোদন ছাড়া লাইভ মোড বন্ধ থাকবে।"
        ),
    )
    return response, trained_rl
