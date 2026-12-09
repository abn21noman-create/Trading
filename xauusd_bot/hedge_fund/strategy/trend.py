"""
Strategy v2 — সহজ, গবেষণা-ভিত্তিক Trend/Momentum (closed-bar only)
====================================================================
কেন এই strategy (বিস্তারিত: docs/RESEARCH_AND_FIX_বাংলা.md):
  - Time-series momentum / trend following-এর পক্ষে দীর্ঘ ও বহু-market প্রমাণ
    আছে (Moskowitz-Ooi-Pedersen 2012; Hurst-Ooi-Pedersen 2017)। একক market-এ
    Sharpe ছোট (~0.4), তাই "সহজ নিয়ম + কম parameter + কঠোর risk" — এটাই লক্ষ্য।
  - পুরোনো ৭-স্তরের ML/RL ensemble walk-forward-এ লস করেছে (−2%, PF 0.96) এবং
    ৭২টা config চেষ্টা করে overfit হয়েছিল। কম parameter = কম overfit।
  - Research round 3 (research/strategy_lab.py): ১০টা পরিবার × ১২টা market × ১০ বছর।
    mean reversion, session breakout, intraday momentum ইত্যাদি সব খরচের পরে লস;
    শুধু Gold-এ ধীর trend (৪–৮ দিনের breakout, H1) তিনটা আলাদা সময়েই লাভে।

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


# ── গবেষণা অনুযায়ী আগেই ঠিক করা grid (সব report/learning-এ সবগুলো গণনা হয়) ──
# প্রথম ১২টা (v2) অপরিবর্তিত; research round 3-এ ধীর donchian (96h, 192h) যোগ => 16।
PARAM_GRID: tuple[StrategyParams, ...] = tuple(
    StrategyParams(kind=k, lookback_h=lb, stop_atr=s)
    for k in ("donchian", "ema")
    for lb in (12, 24, 48)
    for s in (2.0, 3.0)
) + tuple(
    StrategyParams(kind="donchian", lookback_h=lb, stop_atr=s)
    for lb in (96, 192)
    for s in (2.0, 3.0)
)

# Live-এর ডিফল্ট (research round 3, docs/RESEARCH_LOG_বাংলা.md):
# Gold H1, ২০১২–২০২২ (১০ বছর) — শেখার অংশে (২০১২–১৮) pre-registered gold donchian-এর
# মধ্যে সেরা ছিল L192h-S3; তারপর না-দেখা ২০১৯–২২ (+0.35R/trade) ও ২০২৫–২৬ data-তেও
# (+0.22R) লাভ, long ও short দুদিকেই, দ্বিগুণ খরচেও টেকে। মোট 478 trade, t ≈ 2.8।
# ⚠️ শুধু H1 bar-এ (ATR H1-এ মাপা হয়) — M15-এ একই নিয়ম অনেক দুর্বল (stop অর্ধেক হয়ে যায়)।
# Round 4 (research/validate_default.py): স্বাধীন ১৬.৬ বছরের gold data-য় গড় +0.12R (মসৃণ
# plateau), কিন্তু ২০২২–২৩-এ লস — gold-এ edge দুর্বল। একই নিয়ম BTC/ETH-এ শক্ত (t 3–4)।
DEFAULT_PARAMS = StrategyParams(kind="donchian", lookback_h=192, stop_atr=3.0)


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


_TF_MIN = {"M1": 1, "M5": 5, "M15": 15, "M30": 30, "H1": 60, "H4": 240, "D1": 1440}


def resample_closed(df, timeframe: str):
    """
    ছোট bar (যেমন cache-এর M15) থেকে strategy-র timeframe (যেমন H1) বানায়।
    শেষ bucket অসম্পূর্ণ হলে (forming bar) বাদ দেয় — look-ahead নেই।
    """
    import pandas as pd
    target = _TF_MIN.get(str(timeframe).upper())
    if df is None or len(df) < 3 or not target:
        return df
    src = bar_minutes(df)
    if src >= target - 1e-9:
        return df
    d = df.copy()
    d["time"] = pd.to_datetime(d["time"], utc=True)
    agg = {"open": "first", "high": "max", "low": "min", "close": "last"}
    if "volume" in d:
        agg["volume"] = "sum"
    g = d.set_index("time").resample(f"{target}min")
    out = g.agg(agg)
    out["_n"] = g["close"].count()
    out = out.dropna(subset=["open", "close"])
    need = max(1, int(round(target / src)))
    if len(out) and out["_n"].iloc[-1] < need:
        out = out.iloc[:-1]
    return out.drop(columns="_n").reset_index()
