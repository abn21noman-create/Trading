"""
লাইভ সিগন্যাল — শুধু সেই একটা নিয়ম যেটা স্বাধীন যাচাইয়ে টিকেছে (research/replicate_gold.py):

  rsi_bb_rev:  শেষ *বন্ধ* M1 ক্যান্ডেলের close Bollinger(20, 2)-এর নিচে আর RSI(14) < 30  → CALL
               close Bollinger-এর উপরে আর RSI(14) > 70                                → PUT
  এক্সপায়ারি: 3 মিনিট (গবেষণায় সেরা; 2–5 মিনিটও প্রায় একই)

গবেষণায় win-rate ≈ 53–54% (gold 2021–25, ১০ মার্কেট 2023)। এটা payout ≥ ~0.88 হলেই কেবল
সামান্য লাভজনক; payout 0.85 বা কম হলে লোকসান। তাই প্রতিটা সিগন্যাল payout-গেট দিয়ে যায়।
"""
from dataclasses import dataclass
from typing import Optional

import numpy as np
import pandas as pd

from .payoff import breakeven, ev_per_dollar

RESEARCH_WINRATE = 0.535   # রক্ষণশীল (gold src2 pooled 53.58%, ১০-মার্কেট OOS 53.15%)
DEFAULT_EXPIRY_MIN = 3


def rsi(close: np.ndarray, n: int = 14) -> np.ndarray:
    d = np.diff(close, prepend=close[0])
    up = pd.Series(np.where(d > 0, d, 0.0)).ewm(alpha=1 / n, adjust=False).mean().values
    dn = pd.Series(np.where(d < 0, -d, 0.0)).ewm(alpha=1 / n, adjust=False).mean().values
    with np.errstate(divide="ignore", invalid="ignore"):
        out = 100 - 100 / (1 + up / np.where(dn == 0, np.nan, dn))
    return np.where(dn == 0, 100.0, out)


def bbands(close: np.ndarray, n: int = 20, k: float = 2.0):
    s = pd.Series(close)
    m = s.rolling(n).mean().values
    sd = s.rolling(n).std(ddof=0).values
    return m - k * sd, m, m + k * sd


def rsi_bb_rev(close: np.ndarray) -> np.ndarray:
    """প্রতিটা ক্যান্ডেলের জন্য +1 (CALL) / −1 (PUT) / 0।"""
    close = np.asarray(close, dtype=float)
    lb, _, ub = bbands(close)
    r = rsi(close, 14)
    sig = np.where((close < lb) & (r < 30), 1, np.where((close > ub) & (r > 70), -1, 0)).astype(float)
    sig[:30] = 0
    return sig


@dataclass
class Signal:
    symbol: str
    direction: str          # "CALL" / "PUT"
    candle_time: pd.Timestamp
    price: float
    expiry_min: int
    payout: Optional[float]
    ev: Optional[float]
    note: str = ""


def latest_signal(symbol: str, candles: pd.DataFrame, payout: Optional[float],
                  min_payout: float = 0.90, expiry_min: int = DEFAULT_EXPIRY_MIN) -> Optional[Signal]:
    """`candles` = শুধু বন্ধ ক্যান্ডেল (time, close …), পুরোনো → নতুন। কমপক্ষে 40টা লাগবে।

    payout অজানা (None) হলে বা min_payout-এর নিচে হলে সিগন্যাল দেয় না — কারণ তখন EV নেগেটিভ হতে পারে।
    """
    if candles is None or len(candles) < 40:
        return None
    s = rsi_bb_rev(candles["close"].values)[-1]
    if s == 0:
        return None
    if payout is None or payout < min_payout:
        return None
    ev = ev_per_dollar(RESEARCH_WINRATE, payout)
    if ev <= 0:
        return None
    return Signal(symbol=symbol, direction="CALL" if s > 0 else "PUT",
                  candle_time=pd.Timestamp(candles["time"].iloc[-1]),
                  price=float(candles["close"].iloc[-1]), expiry_min=expiry_min,
                  payout=payout, ev=ev,
                  note=f"BE {breakeven(payout):.1%} vs গবেষণা {RESEARCH_WINRATE:.1%}")
