"""Transparent, deterministic Baseline strategies (always built and validated before RL)."""

from __future__ import annotations

from app.models import Bar, StrategyId, TradeIntent
from app.strategies.base import (
    BaseStrategy,
    compute_atr,
    compute_bollinger,
    compute_macd,
    compute_rsi,
    compute_sma,
)


def _atr_scaled_fraction(bars: list[Bar], base_fraction: float = 0.20, target_vol_pct: float = 1.2) -> tuple[float, float]:
    """Scale proposed position fraction inversely with ATR% volatility (still capped by RiskEngine)."""
    atr = compute_atr(bars, 14)
    price = bars[-1].close
    if atr is None or price <= 0:
        return base_fraction, 0.0
    atr_pct = (atr / price) * 100.0
    if atr_pct <= 1e-6:
        return base_fraction, 0.0
    scale = min(1.0, max(0.35, target_vol_pct / atr_pct))
    return round(base_fraction * scale, 4), round(atr_pct, 3)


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


class MACDTrendATRStrategy(BaseStrategy):
    """MACD (12/26/9) momentum baseline with ATR(14) volatility-adjusted sizing."""

    strategy_id: StrategyId = "macd_trend"
    name_bn: str = "বেসলাইন ৩: MACD ট্রেন্ড + ATR সাইজিং"
    kind: str = "baseline"
    description_bn: str = (
        "MACD (12/26/9) হিস্টোগ্রাম মোমেন্টাম ও ATR(14) ভোলাটিলিটি-বেসড পজিশন সাইজিং। "
        "মার্কেটে অস্থিরতা (ATR%) বেশি হলে স্বয়ংক্রিয়ভাবে ছোট পজিশন প্রস্তাব করে।"
    )
    warmup_bars: int = 38

    def decide(
        self,
        bars: list[Bar],
        position_qty: float,
        cash: float,
        equity: float,
    ) -> TradeIntent:
        closes = [b.close for b in bars]
        macd_data = compute_macd(closes, fast=12, slow=26, signal=9)
        if macd_data is None:
            return TradeIntent(
                strategy_id=self.strategy_id,
                action="HOLD",
                target_fraction=0.0,
                confidence=0.2,
                reason_bn="MACD ও ATR হিসাবের জন্য পর্যাপ্ত ঐতিহাসিক বার জমা হচ্ছে।",
            )

        macd_val, sig_val, hist_now, hist_prev = macd_data
        sized_fraction, atr_pct = _atr_scaled_fraction(bars, base_fraction=0.20, target_vol_pct=1.1)
        indicators = {
            "macd": round(macd_val, 4),
            "signal": round(sig_val, 4),
            "histogram": round(hist_now, 4),
            "atr_pct": atr_pct,
            "sized_pct": round(sized_fraction * 100.0, 1),
        }

        if hist_prev <= 0.0 and hist_now > 0.0 and position_qty <= 1e-9:
            return TradeIntent(
                strategy_id=self.strategy_id,
                action="BUY",
                target_fraction=sized_fraction,
                confidence=0.70,
                reason_bn=(
                    f"MACD পজিটিভ ক্রসওভার (Hist {hist_now:+.3f}) · ATR {atr_pct:.2f}% অনুযায়ী "
                    f"{sized_fraction * 100:.1f}% পজিশন প্রস্তাব।"
                ),
                indicators=indicators,
            )

        if hist_prev >= 0.0 and hist_now < 0.0 and position_qty > 1e-9:
            return TradeIntent(
                strategy_id=self.strategy_id,
                action="SELL",
                target_fraction=1.0,
                confidence=0.72,
                reason_bn=f"MACD নেগেটিভ ক্রসওভার (Hist {hist_now:+.3f}) — পজিশন ক্লোজ SELL।",
                indicators=indicators,
            )

        return TradeIntent(
            strategy_id=self.strategy_id,
            action="HOLD",
            target_fraction=0.0,
            confidence=0.4,
            reason_bn=f"MACD হিস্টোগ্রাম {hist_now:+.3f} (ATR {atr_pct:.2f}%) — নতুন ক্রসওভার নেই।",
            indicators=indicators,
        )


class BollingerReversionStrategy(BaseStrategy):
    """Bollinger Bands (20, 2σ) Mean-Reversion baseline with ATR volatility sizing."""

    strategy_id: StrategyId = "bollinger_reversion"
    name_bn: str = "বেসলাইন ৪: বলিঞ্জার ব্যান্ড (20, 2σ)"
    kind: str = "baseline"
    description_bn: str = (
        "মূল্য লোয়ার বলিঞ্জার ব্যান্ডে নামলে ATR-সমন্বিত ছোট পজিশনে BUY এবং মিডল/আপার ব্যান্ডে "
        "পৌঁছালে প্রফিট/রিস্ক ক্লোজ SELL করে।"
    )
    warmup_bars: int = 24

    def decide(
        self,
        bars: list[Bar],
        position_qty: float,
        cash: float,
        equity: float,
    ) -> TradeIntent:
        closes = [b.close for b in bars]
        bb = compute_bollinger(closes, period=20, num_std=2.0)
        if bb is None:
            return TradeIntent(
                strategy_id=self.strategy_id,
                action="HOLD",
                target_fraction=0.0,
                confidence=0.2,
                reason_bn="বলিঞ্জার ব্যান্ড হিসাবের জন্য পর্যাপ্ত বার জমা হচ্ছে।",
            )

        lower, mid, upper, std = bb
        price = closes[-1]
        band_pos = (price - lower) / max(1e-6, upper - lower)
        sized_fraction, atr_pct = _atr_scaled_fraction(bars, base_fraction=0.20, target_vol_pct=1.1)
        indicators = {
            "bb_lower": round(lower, 4),
            "bb_mid": round(mid, 4),
            "bb_upper": round(upper, 4),
            "band_pos": round(band_pos, 3),
            "atr_pct": atr_pct,
        }

        if price <= lower * 1.003 and std > 0 and position_qty <= 1e-9:
            return TradeIntent(
                strategy_id=self.strategy_id,
                action="BUY",
                target_fraction=sized_fraction,
                confidence=0.72,
                reason_bn=(
                    f"দাম (${price:.2f}) লোয়ার বলিঞ্জার ব্যান্ড (${lower:.2f}) স্পর্শ করেছে — "
                    f"ATR-সমন্বিত ({sized_fraction * 100:.1f}%) BUY।"
                ),
                indicators=indicators,
            )

        if price >= mid * 1.005 and position_qty > 1e-9:
            return TradeIntent(
                strategy_id=self.strategy_id,
                action="SELL",
                target_fraction=1.0,
                confidence=0.70,
                reason_bn=f"দাম (${price:.2f}) মিডল বলিঞ্জার ব্যান্ড (${mid:.2f}) অতিক্রম করেছে — SELL।",
                indicators=indicators,
            )

        return TradeIntent(
            strategy_id=self.strategy_id,
            action="HOLD",
            target_fraction=0.0,
            confidence=0.4,
            reason_bn=f"বলিঞ্জার পজিশন {band_pos * 100:.0f}% (নিরপেক্ষ রেঞ্জ) — অপেক্ষা।",
            indicators=indicators,
        )
