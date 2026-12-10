"""v3.3 গবেষণার জন্য আরো ৫টা ফিচার (v2-এর উপরে)। সবই সহজ, JS-এ বানানো যায়।"""
import numpy as np
import pandas as pd

from qx.features import _ema, _ewm, _roll, _rsi
from qx.features2 import FEATURES2, TIME, WARM, compute as compute2

EXTRA3 = ["rsi14_slope", "bb_width", "hl_pos5", "rsi28", "trend_slow"]
FEATURES3 = FEATURES2 + EXTRA3


def compute(df, with_time=False):
    F = compute2(df, with_time=with_time)
    o, h, l, c = (df[k].values.astype(float) for k in ("open", "high", "low", "close"))
    c1 = _roll(c, 1)
    tr = np.maximum(h - l, np.maximum(np.abs(h - c1), np.abs(l - c1)))
    atr = np.maximum(_ewm(tr, 1.0 / 14), 1e-12)
    r14 = (_rsi(c, 14) - 50) / 50
    F["rsi14_slope"] = r14 - _roll(r14, 3)
    sd = pd.Series(c).rolling(20, min_periods=1).std(ddof=0).values
    F["bb_width"] = np.clip(4 * sd / atr, 0, 20)
    hh = pd.Series(h).rolling(5, min_periods=1).max().values
    ll = pd.Series(l).rolling(5, min_periods=1).min().values
    F["hl_pos5"] = (c - ll) / np.maximum(hh - ll, 1e-12) * 2 - 1
    F["rsi28"] = (_rsi(c, 28) - 50) / 50
    F["trend_slow"] = np.clip((_ema(c, 21) - _ema(c, 100)) / atr, -20, 20)
    for k in EXTRA3:
        F[k] = np.asarray(F[k], dtype=float)
        F[k][:WARM] = 0.0
    return F
