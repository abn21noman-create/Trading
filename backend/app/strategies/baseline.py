"""Transparent, deterministic Baseline strategies (always built and validated before RL)."""

from __future__ import annotations

from app.models import Bar, StrategyId, TradeIntent
from app.strategies.base import BaseStrategy, compute_rsi, compute_sma


class SMACrossoverStrategy(BaseStrategy):
    """Simple Moving Average Crossover baseline (Fast SMA 10 vs Slow SMA 30)."""

    strategy_id: StrategyId = "sma_crossover"
    name_bn: str = "বেসলাইন ১: SMA ক্রসওভার (10/30)"
    kind: str = "baseline"
    description_bn: str = (
        "স্বচ্ছ ও ব্যাখ্যাযোগ্য ট্রেন্ড-ফলোয়িং বেসলাইন। ফাস্ট SMA (10) স্লো SMA (30)-এর ওপরে "
        "উঠলে BUY এবং নিচে নামলে SELL সিগন্যাল দেয়। RL পরীক্ষার আগে বেঞ্চমার্ক হিসেবে ব্যবহৃত হয়।"
    )
    warmup_bars: int = 32

    def __init__(self, fast_period: int = 10, slow_period: int = 30) -> None:
        self.fast_period = fast_period
        self.slow_period = slow_period
        self.warmup_bars = slow_period + 2

    def decide(
        self,
        bars: list[Bar],
        position_qty: float,
        cash: float,
        equity: float,
    ) -> TradeIntent:
        closes = [b.close for b in bars]
        if len(closes) < self.slow_period + 1:
            return TradeIntent(
                strategy_id=self.strategy_id,
                action="HOLD",
                target_fraction=0.0,
                confidence=0.2,
                reason_bn="পর্যাপ্ত ঐতিহাসিক বার জমা না হওয়া পর্যন্ত অপেক্ষা করা হচ্ছে।",
            )

        fast_now = compute_sma(closes, self.fast_period)
        slow_now = compute_sma(closes, self.slow_period)
        fast_prev = compute_sma(closes[:-1], self.fast_period)
        slow_prev = compute_sma(closes[:-1], self.slow_period)
        assert fast_now and slow_now and fast_prev and slow_prev

        spread_pct = (fast_now - slow_now) / slow_now * 100.0
        indicators = {
            "sma_fast": round(fast_now, 4),
            "sma_slow": round(slow_now, 4),
            "spread_pct": round(spread_pct, 3),
        }

        bullish_cross = fast_prev <= slow_prev and fast_now > slow_now
        bearish_cross = fast_prev >= slow_prev and fast_now < slow_now

        if (bullish_cross or spread_pct > 0.35) and position_qty <= 1e-9:
            return TradeIntent(
                strategy_id=self.strategy_id,
                action="BUY",
                target_fraction=0.20,
                confidence=min(0.85, 0.55 + abs(spread_pct) * 0.1),
                reason_bn=f"ফাস্ট SMA ({fast_now:.2f}) স্লো SMA ({slow_now:.2f})-এর ওপরে — ঊর্ধ্বমুখী ট্রেন্ড সিগন্যাল।",
                indicators=indicators,
            )

        if (bearish_cross or spread_pct < -0.25) and position_qty > 1e-9:
            return TradeIntent(
                strategy_id=self.strategy_id,
                action="SELL",
                target_fraction=1.0,
                confidence=min(0.85, 0.55 + abs(spread_pct) * 0.1),
                reason_bn=f"ফাস্ট SMA ({fast_now:.2f}) স্লো SMA ({slow_now:.2f})-এর নিচে — পজিশন ক্লোজ সিগন্যাল।",
                indicators=indicators,
            )

        return TradeIntent(
            strategy_id=self.strategy_id,
            action="HOLD",
            target_fraction=0.0,
            confidence=0.4,
            reason_bn=f"নতুন ক্রসওভার নেই (SMA স্প্রেড {spread_pct:+.2f}%) — অপেক্ষা।",
            indicators=indicators,
        )


class RSIMeanReversionStrategy(BaseStrategy):
    """RSI(14) Mean-Reversion baseline strategy."""

    strategy_id: StrategyId = "rsi_mean_reversion"
    name_bn: str = "বেসলাইন ২: RSI মিন-রিভার্শন (14)"
    kind: str = "baseline"
    description_bn: str = (
        "রেঞ্জ-বাউন্ড মার্কেটের জন্য বেসলাইন স্ট্র্যাটেজি। RSI < 34 হলে ওভারসোল্ড BUY এবং "
        "RSI > 66 হলে ওভারবট SELL সিগন্যাল দেয়।"
    )
    warmup_bars: int = 20

    def __init__(self, period: int = 14, oversold: float = 34.0, overbought: float = 66.0) -> None:
        self.period = period
        self.oversold = oversold
        self.overbought = overbought
        self.warmup_bars = period + 5

    def decide(
        self,
        bars: list[Bar],
        position_qty: float,
        cash: float,
        equity: float,
    ) -> TradeIntent:
        closes = [b.close for b in bars]
        rsi = compute_rsi(closes, self.period)
        if rsi is None:
            return TradeIntent(
                strategy_id=self.strategy_id,
                action="HOLD",
                target_fraction=0.0,
                confidence=0.2,
                reason_bn="RSI হিসাবের জন্য পর্যাপ্ত ডেটা জমা হচ্ছে।",
            )

        indicators = {"rsi_14": round(rsi, 2)}

        if rsi <= self.oversold and position_qty <= 1e-9:
            return TradeIntent(
                strategy_id=self.strategy_id,
                action="BUY",
                target_fraction=0.20,
                confidence=min(0.85, 0.5 + (self.oversold - rsi) / 40.0),
                reason_bn=f"RSI {rsi:.1f} (≤ {self.oversold:.0f} ওভারসোল্ড) — মিন-রিভার্শন BUY সিগন্যাল।",
                indicators=indicators,
            )

        if rsi >= self.overbought and position_qty > 1e-9:
            return TradeIntent(
                strategy_id=self.strategy_id,
                action="SELL",
                target_fraction=1.0,
                confidence=min(0.85, 0.5 + (rsi - self.overbought) / 40.0),
                reason_bn=f"RSI {rsi:.1f} (≥ {self.overbought:.0f} ওভারবট) — পজিশন ক্লোজ SELL সিগন্যাল।",
                indicators=indicators,
            )

        return TradeIntent(
            strategy_id=self.strategy_id,
            action="HOLD",
            target_fraction=0.0,
            confidence=0.4,
            reason_bn=f"RSI {rsi:.1f} নিউট্রাল জোনে আছে — অপেক্ষা।",
            indicators=indicators,
        )
