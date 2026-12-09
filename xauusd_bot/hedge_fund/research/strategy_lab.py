"""
🧪 Strategy Lab — অনেক রকম strategy, সৎভাবে পরীক্ষা
=====================================================
উদ্দেশ্য: trend-following ছাড়াও গবেষণায় পরিচিত অন্য পরিবারগুলো (mean reversion,
session breakout, intraday momentum, pullback, volatility squeeze …) একই নিয়মে
পরীক্ষা করা, এবং ভাগ্যকে edge ভেবে ভুল না করা।

পদ্ধতি (ফল দেখার আগে লিখে রাখা — "pre-registered"):
  1. ১০টা পরিবার, মোট ৩১টা config (নিচের GRID)। সব config গোনা হয় (N = 31)।
  2. ডেটা: ১২টা market × H1, ২০১২–২০২২ (research/fetch_history.py)।
       - IS  (শেখার অংশ):     ২০১২-০৫ … ২০১৮-১২
       - OOS (যাচাই অংশ):      ২০১৯-০১ … ২০২২-০৩
       - FRESH (একদম নতুন):   Exness/অন্য উৎসের ২০২৫–২০২৬ data (repo-র data/)
  3. প্রতিটা trade R-এ মাপা (1R = entry-র সময় stop দূরত্ব), Exness Standard খরচ
     (spread + দুই দিকের slippage) বাদ দিয়ে।
  4. পাস-নিয়ম:  IS-এ দৈনিক-পোর্টফোলিও t-stat Holm-সংশোধিত (N=31, α=5%)
                → OOS-এ গড় > 0 এবং t ≥ 1.65 → FRESH-এ গড় > 0।
     তিন ধাপেই পাস না করলে "প্রমাণিত নয়"।

নিয়ম bot/shadow-এর মতো: bar i-এর close-এ সিদ্ধান্ত, bar i+1-এর open-এ fill,
একই bar-এ stop ও target দুটো ছুঁলে আগে stop (worst case), gap হলে open দামে।

চালানো:
    python research/fetch_history.py          # একবার (~45 MB)
    python research/strategy_lab.py           # সব পরিবার, সব market (~১-২ মিনিট)
"""
from __future__ import annotations

import json
import math
import os
import sys
from dataclasses import dataclass, field

import numpy as np
import pandas as pd

HERE = os.path.dirname(os.path.abspath(__file__))
ROOT = os.path.dirname(HERE)
sys.path.insert(0, ROOT)

try:
    from numba import njit
except Exception:                       # numba না থাকলে ধীর কিন্তু একই ফল
    def njit(*a, **k):
        def deco(f):
            return f
        return deco(a[0]) if a and callable(a[0]) else deco

IS_END = pd.Timestamp("2019-01-01", tz="UTC")

# ═════════════════════════════ খরচ (Exness Standard) ═════════════════════════════
# price এককে এক round-trip: spread + 2 × slippage (slippage = spread-এর ২০%)
_SPREAD = {"XAUUSD": 0.25, "XAGUSD": 0.035, "EURUSD": 0.00010, "GBPUSD": 0.00015,
           "AUDUSD": 0.00012, "USDJPY": 0.015, "USDCAD": 0.00016, "USDCHF": 0.00015,
           "EURJPY": 0.018, "GBPJPY": 0.025, "AUDJPY": 0.018, "EURGBP": 0.00014,
           "EURCHF": 0.00018, "BTCUSD": 20.0, "ETHUSD": 1.6, "US30": 3.0, "USTEC": 2.0}


def cost_px(sym: str, mult: float = 1.0) -> float:
    s = _SPREAD[sym.rstrip("m")] if sym.rstrip("m") in _SPREAD else _SPREAD[sym]
    return (s + 2 * 0.2 * s) * mult


# ═════════════════════════════ indicator ═════════════════════════════
def ema(x: pd.Series, n: int) -> pd.Series:
    return x.ewm(span=n, adjust=False, min_periods=n).mean()


def atr(df: pd.DataFrame, n: int) -> pd.Series:
    pc = df["close"].shift(1)
    tr = pd.concat([df["high"] - df["low"], (df["high"] - pc).abs(),
                    (df["low"] - pc).abs()], axis=1).max(axis=1)
    return tr.ewm(alpha=1 / n, adjust=False, min_periods=n).mean()


def rsi(x: pd.Series, n: int) -> pd.Series:
    d = x.diff()
    up = d.clip(lower=0).ewm(alpha=1 / n, adjust=False, min_periods=n).mean()
    dn = (-d.clip(upper=0)).ewm(alpha=1 / n, adjust=False, min_periods=n).mean()
    return 100 - 100 / (1 + up / dn.replace(0, np.nan))


# ═════════════════════════════ simulator (R এককে) ═════════════════════════════
@njit(cache=True)
def _sim(o, h, l, c, ent, stopd, xl, xs, atr_a, trail, target_r, max_hold, day, max_day):
    n = len(o)
    out_e = np.empty(n, np.int64); out_x = np.empty(n, np.int64)
    out_d = np.empty(n, np.int8); out_r = np.empty(n); out_risk = np.empty(n)
    k = 0
    pos = 0; entry = 0.0; stop = 0.0; tgt = 0.0; risk = 0.0; e_i = 0
    pend = 0            # 0 কিছু না, 2 = close, ±1 = entry
    pend_d = 0.0
    cur_day = -1; day_n = 0
    for i in range(n):
        if day[i] != cur_day:
            cur_day = day[i]; day_n = 0
        # 1) আগের সিদ্ধান্ত এই bar-এর open-এ
        if pend == 2 and pos != 0:
            out_e[k] = e_i; out_x[k] = i; out_d[k] = pos
            out_r[k] = pos * (o[i] - entry) / risk; out_risk[k] = risk; k += 1
            pos = 0
        elif (pend == 1 or pend == -1) and pos == 0:
            pos = pend; entry = o[i]; risk = pend_d; e_i = i
            stop = entry - pos * risk
            tgt = entry + pos * target_r * risk if target_r > 0 else 0.0
            day_n += 1
        pend = 0
        # 2) bar চলাকালীন: আগে stop, তারপর target
        if pos == 1:
            if l[i] <= stop:
                px = min(o[i], stop)
                out_e[k] = e_i; out_x[k] = i; out_d[k] = 1
                out_r[k] = (px - entry) / risk; out_risk[k] = risk; k += 1; pos = 0
            elif target_r > 0 and h[i] >= tgt:
                px = max(o[i], tgt)
                out_e[k] = e_i; out_x[k] = i; out_d[k] = 1
                out_r[k] = (px - entry) / risk; out_risk[k] = risk; k += 1; pos = 0
        elif pos == -1:
            if h[i] >= stop:
                px = max(o[i], stop)
                out_e[k] = e_i; out_x[k] = i; out_d[k] = -1
                out_r[k] = (entry - px) / risk; out_risk[k] = risk; k += 1; pos = 0
            elif target_r > 0 and l[i] <= tgt:
                px = min(o[i], tgt)
                out_e[k] = e_i; out_x[k] = i; out_d[k] = -1
                out_r[k] = (entry - px) / risk; out_risk[k] = risk; k += 1; pos = 0
        # 3) close-এ পরের সিদ্ধান্ত
        if pos == 1:
            if trail > 0 and atr_a[i] > 0:
                stop = max(stop, c[i] - trail * atr_a[i])
            if xl[i] or ent[i] == -1 or (max_hold > 0 and i - e_i + 1 >= max_hold):
                pend = 2
        elif pos == -1:
            if trail > 0 and atr_a[i] > 0:
                stop = min(stop, c[i] + trail * atr_a[i])
            if xs[i] or ent[i] == 1 or (max_hold > 0 and i - e_i + 1 >= max_hold):
                pend = 2
        elif ent[i] != 0 and day_n < max_day and stopd[i] > 0 and i + 1 < n:
            pend = ent[i]; pend_d = stopd[i]
    if pos != 0:                       # data শেষ: শেষ close-এ বন্ধ
        out_e[k] = e_i; out_x[k] = n - 1; out_d[k] = pos
        out_r[k] = pos * (c[n - 1] - entry) / risk; out_risk[k] = risk; k += 1
    return out_e[:k], out_x[:k], out_d[:k], out_r[:k], out_risk[:k]


@dataclass
class Signals:
    ent: np.ndarray                    # +1 / -1 / 0  (bar close-এ)
    stopd: np.ndarray                  # stop দূরত্ব (price)
    xl: np.ndarray                     # long বন্ধের signal
    xs: np.ndarray
    atr: np.ndarray
    trail: float = 0.0                 # ATR গুণ (0 = trailing নেই)
    target_r: float = 0.0              # 0 = target নেই
    max_hold: int = 0                  # bar (0 = সীমা নেই)
    max_day: int = 3


def simulate(df: pd.DataFrame, sig: Signals, cost: float, cost_frac: float = 0.0) -> pd.DataFrame:
    """cost = price এককে নির্দিষ্ট খরচ; cost_frac = entry দামের ভগ্নাংশ (crypto/index-এর জন্য,
    যেখানে দাম বছরে বছরে অনেক বদলায়)।"""
    t = df["time"]
    # দিন-নম্বর (resolution-নিরপেক্ষ: pandas 3-এ datetime "us" হতে পারে)
    day = (t.dt.tz_convert("UTC") - pd.Timestamp("1970-01-01", tz="UTC")).dt.days.to_numpy()
    e, x, d, r, risk = _sim(df["open"].to_numpy(float), df["high"].to_numpy(float),
                            df["low"].to_numpy(float), df["close"].to_numpy(float),
                            sig.ent.astype(np.int8), np.nan_to_num(sig.stopd.astype(float)),
                            sig.xl.astype(np.bool_), sig.xs.astype(np.bool_),
                            np.nan_to_num(sig.atr.astype(float)), float(sig.trail),
                            float(sig.target_r), int(sig.max_hold), day.astype(np.int64),
                            int(sig.max_day))
    c_px = cost + cost_frac * df["open"].to_numpy(float)[e]
    tr = pd.DataFrame({"entry_time": t.iloc[e].to_numpy(), "exit_time": t.iloc[x].to_numpy(),
                       "dir": d, "r_gross": r, "r_cost": c_px / risk})
    tr["r_net"] = tr["r_gross"] - tr["r_cost"]
    return tr


# ═════════════════════════════ strategy পরিবার ═════════════════════════════
def _base(df, atr_n=14):
    a = atr(df, atr_n).to_numpy()
    z = np.zeros(len(df), bool)
    return a, z


def s_donchian(df, lb=48, stop=3.0):
    """Trend: N-ঘণ্টা channel breakout + EMA(2N) filter, exit = N/2 channel, ATR trail।"""
    c = df["close"]
    hh = df["high"].rolling(lb).max().shift(1); ll = df["low"].rolling(lb).min().shift(1)
    hx = df["high"].rolling(lb // 2).max().shift(1); lx = df["low"].rolling(lb // 2).min().shift(1)
    tr = ema(c, 2 * lb)
    a = atr(df, 12).to_numpy()
    ent = np.where((c > hh) & (c > tr), 1, np.where((c < ll) & (c < tr), -1, 0))
    return Signals(ent, stop * a, (c < lx).to_numpy(), (c > hx).to_numpy(), a, trail=stop)


def s_ema(df, slow=48, stop=3.0):
    """Trend: EMA(slow/4) × EMA(slow) crossover, ATR trail।"""
    c = df["close"]
    f, s = ema(c, max(2, slow // 4)), ema(c, slow)
    up = (f > s); prev = up.shift(1, fill_value=False); ok = s.notna()
    ent = np.where(ok & up & ~prev, 1, np.where(ok & ~up & prev, -1, 0))
    a = atr(df, 12).to_numpy()
    return Signals(ent, stop * a, (ok & ~up).to_numpy(), (ok & up).to_numpy(), a, trail=stop)


def s_tsmom(df, days=20, stop=4.0):
    """Time-series momentum (Moskowitz-Ooi-Pedersen): দিনে একবার (21 UTC) গত N দিনের
    return-এর চিহ্ন দেখে long/short; চিহ্ন বদলালে উল্টায়। বড় ATR stop (tail রক্ষা)।"""
    c = df["close"]
    ret = c / c.shift(24 * days) - 1
    hr = df["time"].dt.hour
    chk = (hr == 21).to_numpy()
    sgn = np.sign(ret.to_numpy())
    ent = np.where(chk & (sgn > 0), 1, np.where(chk & (sgn < 0), -1, 0))
    a = atr(df, 24 * 5).to_numpy()
    return Signals(ent, stop * a, chk & (sgn < 0), chk & (sgn > 0), a, trail=0.0, max_day=1)


def s_rsi2(df, th=10):
    """Mean reversion (Connors RSI-2): EMA200-এর উপরে RSI(2) < th হলে কেনা (নিচে
    > 100-th হলে বেচা); exit = close SMA5 পার হলে বা ১০ bar; stop 2 ATR।"""
    c = df["close"]
    r2 = rsi(c, 2); e200 = ema(c, 200); s5 = c.rolling(5).mean()
    ent = np.where((r2 < th) & (c > e200), 1, np.where((r2 > 100 - th) & (c < e200), -1, 0))
    a = atr(df, 14).to_numpy()
    return Signals(ent, 2.0 * a, (c > s5).to_numpy(), (c < s5).to_numpy(), a, max_hold=10)


def s_bbfade(df, k=2.0):
    """Mean reversion: Bollinger(20, k) band-এর বাইরে close → উল্টো দিকে entry,
    exit = মাঝের line, stop 1.5 ATR, সর্বোচ্চ ২৪ bar।"""
    c = df["close"]
    m = c.rolling(20).mean(); sd = c.rolling(20).std()
    ent = np.where(c < m - k * sd, 1, np.where(c > m + k * sd, -1, 0))
    a = atr(df, 14).to_numpy()
    return Signals(ent, 1.5 * a, (c >= m).to_numpy(), (c <= m).to_numpy(), a, max_hold=24)


def s_asia_break(df, stop_k=1.0, target=0.0):
    """Session breakout: এশিয়া range (00–07 UTC)-এর বাইরে London-এ (07–11 UTC) close
    → সেই দিকে; stop = range × stop_k; দিনে ১টা; 20 UTC-তে বন্ধ।"""
    t = df["time"]; hr = t.dt.hour; d = t.dt.normalize()
    asia = hr < 7
    rh = df["high"].where(asia).groupby(d).transform("max")
    rl = df["low"].where(asia).groupby(d).transform("min")
    win = (hr >= 7) & (hr < 11)
    c = df["close"]; rng = (rh - rl)
    ent = np.where(win & (c > rh), 1, np.where(win & (c < rl), -1, 0))
    eod = (hr >= 20).to_numpy()
    a, _ = _base(df)
    return Signals(ent, (rng * stop_k).to_numpy(), eod, eod, a, target_r=target, max_day=1)


def s_ny_mom(df, entry_h=13):
    """Intraday momentum (Gao-Han-Li-Zhou ধারণা): দিনের শুরু (00 UTC) থেকে entry_h পর্যন্ত
    return-এর দিকে trade, 20 UTC-তে বন্ধ; stop 1.5 ATR।"""
    t = df["time"]; hr = t.dt.hour; d = t.dt.normalize()
    day_open = df["open"].where(hr == 0).groupby(d).transform("first")
    c = df["close"]
    r = (c / day_open - 1).to_numpy()
    at = (hr == entry_h).to_numpy()
    ent = np.where(at & (r > 0), 1, np.where(at & (r < 0), -1, 0))
    eod = (hr >= 20).to_numpy()
    a, _ = _base(df)
    return Signals(ent, 1.5 * a, eod, eod, a, max_day=1)


def s_pdhl(df, trail=0.0):
    """আগের দিনের high/low breakout; stop 2 ATR; exit = 20 UTC (trail=0) অথবা ATR trail।"""
    t = df["time"]; hr = t.dt.hour; d = t.dt.normalize()
    dh = df["high"].groupby(d).max(); dl = df["low"].groupby(d).min()
    pdh = d.map(dh.shift(1)); pdl = d.map(dl.shift(1))
    c = df["close"]
    ok = (hr >= 7) & (hr < 18)
    ent = np.where(ok & (c > pdh), 1, np.where(ok & (c < pdl), -1, 0))
    a, z = _base(df)
    eod = (hr >= 20).to_numpy() if trail == 0 else z
    return Signals(ent, 2.0 * a, eod, eod, a, trail=trail, max_day=1)


def s_pullback(df, th=35):
    """Trend pullback: EMA50 > EMA200 ও RSI14 < th → কেনা (উল্টোটা বেচা);
    exit = RSI14 > 55 (short-এ < 45) বা ৪৮ bar; stop 2 ATR।"""
    c = df["close"]
    e50, e200, r = ema(c, 50), ema(c, 200), rsi(c, 14)
    ent = np.where((e50 > e200) & (r < th), 1, np.where((e50 < e200) & (r > 100 - th), -1, 0))
    a = atr(df, 14).to_numpy()
    return Signals(ent, 2.0 * a, (r > 55).to_numpy(), (r < 45).to_numpy(), a, max_hold=48)


def s_squeeze(df, pct=0.10):
    """Volatility squeeze: Bollinger width গত ৫০০ bar-এর নিচের pct-এ থাকা অবস্থায়
    band breakout → সেই দিকে; stop 2 ATR trailing।"""
    c = df["close"]
    m = c.rolling(20).mean(); sd = c.rolling(20).std()
    w = (4 * sd / m)
    q = w.rolling(500, min_periods=200).quantile(pct).shift(1)
    sq = (w.shift(1) <= q)
    ent = np.where(sq & (c > m + 2 * sd), 1, np.where(sq & (c < m - 2 * sd), -1, 0))
    a = atr(df, 14).to_numpy()
    return Signals(ent, 2.0 * a, (c < m).to_numpy(), (c > m).to_numpy(), a, trail=2.0)


def s_bot(df, params=None, session_hours=None):
    """bot-এর আসল signal (strategy/trend.compute_signals) — live-এর সাথে হুবহু এক।"""
    from strategy.trend import compute_signals, DEFAULT_PARAMS
    p = params or DEFAULT_PARAMS
    sg = compute_signals(df, p, session_hours)
    a = sg["atr"].to_numpy()
    ent = np.where(sg["long_entry"], 1, np.where(sg["short_entry"], -1, 0))
    return Signals(ent, p.stop_atr * a, sg["long_exit"].to_numpy(), sg["short_exit"].to_numpy(),
                   a, trail=p.stop_atr)


FAMILIES = {
    "donchian": s_donchian, "ema": s_ema, "tsmom": s_tsmom, "rsi2": s_rsi2,
    "bbfade": s_bbfade, "asia_break": s_asia_break, "ny_mom": s_ny_mom,
    "pdhl": s_pdhl, "pullback": s_pullback, "squeeze": s_squeeze,
}

# ── pre-registered grid: মোট 31 config (ফল দেখার আগে ঠিক করা, পরে বদলানো হয়নি) ──
GRID: list[tuple[str, dict]] = (
    [("donchian", {"lb": lb, "stop": s}) for lb in (24, 48, 96, 192) for s in (2.0, 3.0)]
    + [("ema", {"slow": s}) for s in (24, 48, 96, 192)]
    + [("tsmom", {"days": d}) for d in (5, 20, 60)]
    + [("rsi2", {"th": t}) for t in (5, 10)]
    + [("bbfade", {"k": k}) for k in (2.0, 2.5)]
    + [("asia_break", {"stop_k": s, "target": t}) for s in (0.5, 1.0) for t in (0.0, 2.0)]
    + [("ny_mom", {"entry_h": h}) for h in (13, 16)]
    + [("pdhl", {"trail": t}) for t in (0.0, 3.0)]
    + [("pullback", {"th": t}) for t in (30, 40)]
    + [("squeeze", {"pct": p}) for p in (0.10, 0.20)]
)


def label(fam: str, kw: dict) -> str:
    return fam + "(" + ",".join(f"{k}={v:g}" for k, v in kw.items()) + ")"


# ═════════════════════════════ মূল্যায়ন ═════════════════════════════
def _ncdf(x):
    return 0.5 * (1 + math.erf(x / math.sqrt(2)))


def daily_series(tr: pd.DataFrame, start, end) -> pd.Series:
    """প্রতি কর্মদিবসে সব market-এর মোট R (খালি দিন = 0) — correlated trade-এর জন্য সৎ t।"""
    days = pd.bdate_range(start.normalize(), end.normalize(), tz="UTC")
    s = tr.groupby(tr["exit_time"].dt.normalize())["r_net"].sum()
    return s.reindex(days, fill_value=0.0)


def summarize(tr: pd.DataFrame, start, end) -> dict:
    if tr.empty:
        return {"n": 0, "mean_R": 0.0, "pf": 0.0, "t_daily": 0.0, "sharpe": 0.0,
                "per_year": 0.0, "cost_R": 0.0, "win": 0.0, "breadth": 0.0}
    r = tr["r_net"].to_numpy()
    ds = daily_series(tr, start, end)
    sd = ds.std(ddof=1)
    t = ds.mean() / sd * math.sqrt(len(ds)) if sd > 0 else 0.0
    g, lo = r[r > 0].sum(), -r[r < 0].sum()
    yrs = max((end - start).days / 365.25, 1e-9)
    ps = tr.groupby("symbol")["r_net"].mean() if "symbol" in tr else pd.Series(dtype=float)
    return {"n": int(len(r)), "mean_R": float(r.mean()), "pf": float(g / lo) if lo > 0 else 9.99,
            "t_daily": float(t), "sharpe": float(ds.mean() / sd * math.sqrt(252)) if sd > 0 else 0.0,
            "per_year": float(len(r) / yrs), "cost_R": float(tr["r_cost"].mean()),
            "win": float((r > 0).mean()), "breadth": float((ps > 0).mean()) if len(ps) else 0.0}


def holm(pvals: list[float], alpha=0.05) -> list[bool]:
    m = len(pvals); order = np.argsort(pvals); rej = [False] * m
    for k, i in enumerate(order):
        if pvals[i] <= alpha / (m - k):
            rej[i] = True
        else:
            break
    return rej


def run_all(data: dict[str, pd.DataFrame], grid=GRID, cost_mult=1.0) -> pd.DataFrame:
    """সব config × সব market-এর trade (symbol ও config কলাম সহ)।"""
    rows = []
    for sym, df in data.items():
        c = cost_px(sym, cost_mult)
        for fam, kw in grid:
            sig = FAMILIES[fam](df, **kw)
            tr = simulate(df, sig, c)
            tr["symbol"] = sym; tr["config"] = label(fam, kw); tr["family"] = fam
            rows.append(tr)
    return pd.concat(rows, ignore_index=True)


def evaluate(trades: pd.DataFrame, periods: dict) -> pd.DataFrame:
    out = []
    for cfg, g in trades.groupby("config", sort=False):
        row = {"config": cfg, "family": g["family"].iloc[0]}
        for name, (a, b) in periods.items():
            sub = g[(g["exit_time"] >= a) & (g["exit_time"] < b)]
            for k, v in summarize(sub, a, b).items():
                row[f"{name}_{k}"] = v
        out.append(row)
    return pd.DataFrame(out)


def load_long_all() -> dict[str, pd.DataFrame]:
    from research.fetch_history import SYMBOLS, load_long, OUT
    data = {}
    for s in SYMBOLS:
        if os.path.exists(os.path.join(OUT, f"{s}h1.csv")):
            data[s] = load_long(s)
    return data


def load_fresh() -> dict[str, pd.DataFrame]:
    """repo-র ২০২৬ Exness M15 data → H1 (UTC)। gold-এর জন্য ২০২৫-এর H1 থাকলে যোগ।"""
    out = {}
    dd = os.path.join(ROOT, "data")
    for s in ("XAUUSD", "EURUSD", "GBPUSD", "USDJPY", "AUDUSD"):
        p = os.path.join(dd, f"{s}m_real.csv")
        if not os.path.exists(p):
            continue
        d = pd.read_csv(p)
        d["time"] = pd.to_datetime(d["time"], utc=True)
        h1 = d.set_index("time").resample("1h").agg(
            {"open": "first", "high": "max", "low": "min", "close": "last"}).dropna()
        out[s] = h1.reset_index()
    for name in ("XAUUSD_2025_h1.csv", "XAUUSD_2026b_h1.csv"):   # ঐচ্ছিক বাইরের gold
        p = os.path.join(dd, "long", name)
        if os.path.exists(p):
            d = pd.read_csv(p); d["time"] = pd.to_datetime(d["time"], utc=True)
            out[name.split(".")[0]] = d
    return out


def main():
    import time
    t0 = time.time()
    data = load_long_all()
    if not data:
        print("⚠️ data/long খালি — আগে চালান: python research/fetch_history.py"); return
    start = max(df["time"].iloc[0] for df in data.values())
    end = min(df["time"].iloc[-1] for df in data.values())
    print(f"📚 {len(data)} market, {start.date()} → {end.date()}, {len(GRID)} config")
    tr = run_all(data)
    periods = {"IS": (start, IS_END), "OOS": (IS_END, end)}
    ev = evaluate(tr, periods)
    p_is = [1 - _ncdf(t) for t in ev["IS_t_daily"]]
    ev["IS_holm"] = holm(p_is)
    ev["OOS_ok"] = (ev["OOS_mean_R"] > 0) & (ev["OOS_t_daily"] >= 1.65)

    # gold একা (bot-এর মূল market)
    gold = tr[tr["symbol"] == "XAUUSD"]
    evg = evaluate(gold, periods).set_index("config")
    ev["XAU_IS_R"] = ev["config"].map(evg["IS_mean_R"])
    ev["XAU_OOS_R"] = ev["config"].map(evg["OOS_mean_R"])

    # FRESH: ২০২৫–২০২৬
    fresh = load_fresh()
    if fresh:
        ftr = []
        for sym, df in fresh.items():
            base = "XAUUSD" if sym.startswith("XAUUSD") else sym
            for fam, kw in GRID:
                x = simulate(df, FAMILIES[fam](df, **kw), cost_px(base))
                x["symbol"] = sym; x["config"] = label(fam, kw); x["family"] = fam
                ftr.append(x)
        ftr = pd.concat(ftr, ignore_index=True)
        fs = ftr.groupby("config")["r_net"].agg(["count", "mean"])
        ev["FRESH_n"] = ev["config"].map(fs["count"]).fillna(0).astype(int)
        ev["FRESH_R"] = ev["config"].map(fs["mean"])
        fg = ftr[ftr["symbol"].str.startswith("XAUUSD")].groupby("config")["r_net"].mean()
        ev["XAU_FRESH_R"] = ev["config"].map(fg)
    ev["PASS"] = ev["IS_holm"] & ev["OOS_ok"] & (ev.get("FRESH_R", 0) > 0)

    # cost ×2 stress (শুধু IS+OOS গড়)
    ev = ev.sort_values("IS_t_daily", ascending=False).reset_index(drop=True)
    cols = ["config", "IS_n", "IS_mean_R", "IS_t_daily", "IS_holm", "OOS_n", "OOS_mean_R",
            "OOS_t_daily", "OOS_sharpe", "IS_cost_R", "XAU_IS_R", "XAU_OOS_R"]
    if "FRESH_R" in ev:
        cols += ["FRESH_n", "FRESH_R", "XAU_FRESH_R"]
    cols += ["PASS"]
    pd.set_option("display.width", 250)
    print(ev[cols].to_string(index=False, float_format=lambda x: f"{x:.3f}"))
    fam = tr.assign(period=np.where(tr["exit_time"] < IS_END, "IS", "OOS")).groupby(
        ["family", "period"])["r_net"].mean().unstack()
    print("\n── পরিবার অনুযায়ী গড় R (সব config) ──")
    print(fam.round(3).to_string())
    out = os.path.join(HERE, "lab_results.json")
    ev.to_json(out, orient="records", indent=1)
    tr.to_csv(os.path.join(HERE, "lab_trades.csv"), index=False)
    print(f"\nPASS: {int(ev['PASS'].sum())}/{len(ev)}   ({time.time()-t0:.0f}s)  → {out}")
    return ev, tr


if __name__ == "__main__":
    main()
