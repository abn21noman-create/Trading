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
