"""Base read-only strategy interface and transparent technical indicators.

Design rule: Strategies receive read-only bar history and account snapshot, and
ONLY return a TradeIntent. They have zero access to broker execution or risk limits.
"""

from __future__ import annotations

import math
from abc import ABC, abstractmethod

from app.models import Bar, StrategyId, TradeIntent


def compute_sma(values: list[float], period: int) -> float | None:
    if len(values) < period or period <= 0:
        return None
    return sum(values[-period:]) / period


def compute_ema_series(values: list[float], period: int) -> list[float]:
    if not values or period <= 0:
        return []
    k = 2.0 / (period + 1.0)
    ema: list[float] = [values[0]]
    for v in values[1:]:
        ema.append(v * k + ema[-1] * (1.0 - k))
    return ema


def compute_macd(
    closes: list[float],
    fast: int = 12,
    slow: int = 26,
    signal: int = 9,
) -> tuple[float, float, float, float] | None:
    """Returns (macd_now, signal_now, hist_now, hist_prev) or None if insufficient bars."""
    if len(closes) < slow + signal + 2:
        return None
    ema_fast = compute_ema_series(closes, fast)
    ema_slow = compute_ema_series(closes, slow)
    macd_line = [f - s for f, s in zip(ema_fast, ema_slow)]
    signal_line = compute_ema_series(macd_line, signal)
    hist_now = macd_line[-1] - signal_line[-1]
    hist_prev = macd_line[-2] - signal_line[-2]
    return macd_line[-1], signal_line[-1], hist_now, hist_prev


def compute_bollinger(
    closes: list[float],
    period: int = 20,
    num_std: float = 2.0,
) -> tuple[float, float, float, float] | None:
    """Returns (lower, middle, upper, std) or None."""
    if len(closes) < period:
        return None
    window = closes[-period:]
    mid = sum(window) / period
    var = sum((x - mid) ** 2 for x in window) / period
    std = math.sqrt(max(0.0, var))
    return mid - num_std * std, mid, mid + num_std * std, std


def compute_atr(bars: list[Bar], period: int = 14) -> float | None:
    """Average True Range (ATR) for volatility-adjusted position sizing."""
    if len(bars) < period + 1:
        return None
    trs: list[float] = []
    window = bars[-(period + 1) :]
    for i in range(1, len(window)):
        cur = window[i]
        prev_close = window[i - 1].close
        tr = max(
            cur.high - cur.low,
            abs(cur.high - prev_close),
            abs(cur.low - prev_close),
        )
        trs.append(tr)
    return sum(trs) / len(trs)


def compute_rsi(closes: list[float], period: int = 14) -> float | None:
    if len(closes) < period + 1:
        return None
    gains = 0.0
    losses = 0.0
    window = closes[-(period + 1) :]
    for i in range(1, len(window)):
        delta = window[i] - window[i - 1]
        if delta > 0:
            gains += delta
        else:
            losses += -delta
    avg_gain = gains / period
    avg_loss = losses / period
    if avg_loss == 0:
        return 100.0
    rs = avg_gain / avg_loss
    return 100.0 - (100.0 / (1.0 + rs))


def compute_volatility(closes: list[float], period: int = 20) -> float:
    if len(closes) < period + 1:
        return 0.0
    rets: list[float] = []
    window = closes[-(period + 1) :]
    for i in range(1, len(window)):
        if window[i - 1] > 0:
            rets.append((window[i] - window[i - 1]) / window[i - 1])
    if len(rets) < 2:
        return 0.0
    mean = sum(rets) / len(rets)
    var = sum((r - mean) ** 2 for r in rets) / (len(rets) - 1)
    return math.sqrt(max(0.0, var))


class BaseStrategy(ABC):
    strategy_id: StrategyId
    name_bn: str
    kind: str  # "baseline" or "rl_experiment"
    description_bn: str
    warmup_bars: int = 35

    @abstractmethod
    def decide(
        self,
        bars: list[Bar],
        position_qty: float,
        cash: float,
        equity: float,
    ) -> TradeIntent:
        """Compute a proposed TradeIntent using strictly historical bars up to now."""
        raise NotImplementedError
