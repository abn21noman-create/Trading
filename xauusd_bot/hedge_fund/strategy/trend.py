"""
Strategy v2 — সহজ, গবেষণা-ভিত্তিক Trend/Momentum (closed-bar only)
====================================================================
কেন এই strategy (বিস্তারিত: docs/RESEARCH_AND_FIX_বাংলা.md):
  - Time-series momentum / trend following-এর পক্ষে দীর্ঘ ও বহু-market প্রমাণ
    আছে (Moskowitz-Ooi-Pedersen 2012; Hurst-Ooi-Pedersen 2017)। একক market-এ
    Sharpe ছোট (~0.4), তাই "সহজ নিয়ম + কম parameter + কঠোর risk" — এটাই লক্ষ্য।
  - পুরোনো ৭-স্তরের ML/RL ensemble walk-forward-এ লস করেছে (−2%, PF 0.96) এবং
    ৭২টা config চেষ্টা করে overfit হয়েছিল। কম parameter = কম overfit।

দুটো family (দুটোই মাত্র ২-৩টা parameter):
  1. "donchian": N-bar breakout + EMA trend filter, exit = opposite N/2 channel
     বা ATR trailing stop।
  2. "ema": fast/slow EMA trend (fast = slow/4), crossover-এ entry,
     exit = উল্টো crossover বা ATR trailing stop।

সব signal **বন্ধ হওয়া bar**-এর close দিয়ে হিসাব হয়; order যায় পরের bar-এর
open-এ। এতে look-ahead নেই, live ও backtest একই আচরণ করে।
"""
from __future__ import annotations

from dataclasses import dataclass, asdict

import numpy as np
import pandas as pd


@dataclass(frozen=True)
class StrategyParams:
    kind: str = "donchian"        # "donchian" / "ema"
    lookback_h: float = 24        # donchian channel / slow EMA — ঘণ্টায় (24 = ১ দিন)
    trend_h: float = 96           # donchian-এর EMA trend filter (৪ দিন); ema-তে অব্যবহৃত
    atr_h: float = 12             # ATR window (ঘণ্টা)
    stop_atr: float = 3.0         # initial + trailing stop = stop_atr × ATR
    use_session: bool = True      # শুধু liquid ঘণ্টায় নতুন entry

    def label(self) -> str:
        return f"{self.kind}-L{self.lookback_h:g}h-S{self.stop_atr:g}"

    def to_dict(self) -> dict:
        return asdict(self)


# ── গবেষণা অনুযায়ী আগেই ঠিক করা ছোট grid (মোট trial = 12; সব report-এ গণনা হয়) ──
PARAM_GRID: tuple[StrategyParams, ...] = tuple(
    StrategyParams(kind=k, lookback_h=lb, stop_atr=s)
    for k in ("donchian", "ema")
    for lb in (12, 24, 48)
    for s in (2.0, 3.0)
)

# Live-এর ডিফল্ট: grid-এর "মাঝামাঝি" config — backtest-এ সেরাটা বেছে নয়
# (সেরাটা বাছাই করলেই overfit)। validated config থাকলে strategy_config.json থেকে আসে।
DEFAULT_PARAMS = StrategyParams(kind="donchian", lookback_h=24, stop_atr=3.0)


def bar_minutes(df: pd.DataFrame) -> float:
    """data-র timeframe (মিনিট) — time কলামের median ব্যবধান থেকে।"""
    if "time" not in df.columns or len(df) < 3:
        return 15.0
    d = pd.to_datetime(df["time"], utc=True).diff().dropna().dt.total_seconds() / 60
    return float(d.median()) if len(d) else 15.0


def _bars(hours: float, minutes: float) -> int:
    return max(2, int(round(hours * 60 / minutes)))


def atr(df: pd.DataFrame, n: int) -> pd.Series:
    h, l, c = df["high"], df["low"], df["close"]
    prev = c.shift(1)
    tr = pd.concat([h - l, (h - prev).abs(), (l - prev).abs()], axis=1).max(axis=1)
    return tr.ewm(alpha=1.0 / n, adjust=False, min_periods=n).mean()


def compute_signals(df: pd.DataFrame, p: StrategyParams,
                    session_hours: tuple | None = None) -> pd.DataFrame:
    """
    df: time, open, high, low, close (শুধু বন্ধ হওয়া bar!)
    return: atr, long_entry, short_entry, long_exit, short_exit (bool)
    """
    c = df["close"]
    out = pd.DataFrame(index=df.index)
    mins = bar_minutes(df)
    lb, tl = _bars(p.lookback_h, mins), _bars(p.trend_h, mins)
    out["atr"] = atr(df, _bars(p.atr_h, mins))

    if p.kind == "donchian":
        hh = df["high"].rolling(lb).max().shift(1)
        ll = df["low"].rolling(lb).min().shift(1)
        ex = max(2, lb // 2)
        hh_x = df["high"].rolling(ex).max().shift(1)
        ll_x = df["low"].rolling(ex).min().shift(1)
        trend = c.ewm(span=tl, adjust=False, min_periods=tl).mean()
        out["long_entry"] = (c > hh) & (c > trend)
        out["short_entry"] = (c < ll) & (c < trend)
        out["long_exit"] = c < ll_x
        out["short_exit"] = c > hh_x
    elif p.kind == "ema":
        slow = c.ewm(span=lb, adjust=False, min_periods=lb).mean()
        fast = c.ewm(span=max(2, lb // 4), adjust=False, min_periods=lb).mean()
        up = fast > slow
        prev_up = up.shift(1, fill_value=False)
        valid = slow.notna() & fast.notna()
        out["long_entry"] = valid & up & ~prev_up
        out["short_entry"] = valid & ~up & prev_up
        out["long_exit"] = valid & ~up
        out["short_exit"] = valid & up
    else:
        raise ValueError(f"অজানা strategy kind: {p.kind}")

    if p.use_session and session_hours is not None and "time" in df.columns:
        hrs = pd.to_datetime(df["time"], utc=True).dt.hour
        ok = hrs.isin(session_hours)
        out["long_entry"] &= ok
        out["short_entry"] &= ok

    for col in ("long_entry", "short_entry", "long_exit", "short_exit"):
        out[col] = out[col].fillna(False).astype(bool)
    out.loc[out["atr"].isna(), ["long_entry", "short_entry"]] = False
    return out


def latest_decision(df_closed: pd.DataFrame, p: StrategyParams,
                    session_hours: tuple | None = None) -> dict:
    """live-এর জন্য: শেষ বন্ধ bar-এর সিদ্ধান্ত।"""
    sig = compute_signals(df_closed, p, session_hours)
    last = sig.iloc[-1]
    action = "HOLD"
    if last["long_entry"]:
        action = "BUY"
    elif last["short_entry"]:
        action = "SELL"
    return {
        "action": action,
        "atr": float(last["atr"]) if np.isfinite(last["atr"]) else 0.0,
        "long_exit": bool(last["long_exit"]),
        "short_exit": bool(last["short_exit"]),
        "bar_time": str(df_closed["time"].iloc[-1]) if "time" in df_closed else "",
        "close": float(df_closed["close"].iloc[-1]),
    }
