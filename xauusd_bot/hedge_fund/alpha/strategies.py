"""
অতিরিক্ত Alpha Strategies (plug-in)
===================================
প্রতিটা strategy একটা [-1..+1] score দেয় (alpha blend-এ যোগ হয়):

  1. Breakout         — Donchian channel ভাঙলে trend ধরা
  2. StatArb / Reversion — z-score mean-reversion (price গড় থেকে কত দূরে)
  3. Grid             — দাম একটা ব্যান্ডে ঘোরাফেরা করলে ছোট ছোট entry

সব strategy state-হীন (vectorized) — backtest ও live দুটোতেই একইভাবে চলে।
"""
import numpy as np
import pandas as pd


def _tanh(x):
    return np.tanh(x)


def breakout_signal(df: pd.DataFrame, lookback: int = 20) -> pd.Series:
    """
    Donchian breakout: দাম গত N-bar-এর সর্বোচ্চ ভাঙলে +ve (BUY),
    সর্বনিম্ন ভাঙলে -ve (SELL)। trend-following।
    """
    high_n = df["high"].rolling(lookback).max().shift(1)
    low_n = df["low"].rolling(lookback).min().shift(1)
    c = df["close"]
    rng = (high_n - low_n).replace(0, np.nan)

    up_break = (c - high_n) / rng        # >0 হলে breakout up
    dn_break = (low_n - c) / rng         # >0 হলে breakout down
    sig = np.where(c > high_n, _tanh(up_break * 5),
          np.where(c < low_n, -_tanh(dn_break * 5), 0.0))
    return pd.Series(sig, index=df.index).fillna(0)


def statarb_signal(df: pd.DataFrame, lookback: int = 30,
                   entry_z: float = 1.5) -> pd.Series:
    """
    Mean-reversion (single-asset stat-arb): দাম rolling গড় থেকে কত
    standard-deviation দূরে (z-score)। অনেক উপরে => SELL, অনেক নিচে => BUY।
    """
    mean = df["close"].rolling(lookback).mean()
    std = df["close"].rolling(lookback).std().replace(0, np.nan)
    z = (df["close"] - mean) / std
    # z বেশি +ve => দাম বেশি উঁচু => SELL (-ve signal)
    sig = -_tanh(z / entry_z)
    sig = sig.where(z.abs() >= entry_z, 0.0)   # শুধু extreme-এ trade
    return sig.fillna(0)


def grid_signal(df: pd.DataFrame, lookback: int = 50,
                levels: int = 5) -> pd.Series:
    """
    Grid: একটা ব্যান্ড (recent high-low)-কে কয়েকটা ধাপে ভাগ করে।
    দাম নিচের ধাপে => ছোট BUY ঝোঁক, উপরের ধাপে => ছোট SELL ঝোঁক।
    range-bound বাজারে ভালো (trend-এ ঝুঁকিপূর্ণ — তাই blend-এ ওজন কম)।
    """
    hi = df["high"].rolling(lookback).max()
    lo = df["low"].rolling(lookback).min()
    rng = (hi - lo).replace(0, np.nan)
    pos = (df["close"] - lo) / rng          # 0 (তলায়) .. 1 (চূড়ায়)
    # 0.5 কেন্দ্র; নিচে => +ve (buy), উপরে => -ve (sell)
    sig = -_tanh((pos - 0.5) * 2 * levels / 2)
    return sig.fillna(0)


def combined_extra_signal(df: pd.DataFrame, weights: dict | None = None) -> pd.DataFrame:
    """তিন strategy একসাথে — আলাদা কলাম + একটা weighted মিশ্রণ।"""
    w = weights or {"breakout": 0.4, "statarb": 0.4, "grid": 0.2}
    out = pd.DataFrame(index=df.index)
    out["sig_breakout"] = breakout_signal(df)
    out["sig_statarb"] = statarb_signal(df)
    out["sig_grid"] = grid_signal(df)
    out["sig_extra"] = (w["breakout"] * out["sig_breakout"] +
                        w["statarb"] * out["sig_statarb"] +
                        w["grid"] * out["sig_grid"]).clip(-1, 1)
    return out
