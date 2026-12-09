"""
🔁 Research Round 4 — ডিফল্ট strategy-র স্বাধীন যাচাই
======================================================
Round 3-এ বাছা DEFAULT (donchian 192h, 3×ATR, H1) এখানে তিনভাবে পরীক্ষা হয়।
নিয়মগুলো ফল দেখার **আগে** লেখা (pre-registered):

T1. প্রতিলিপি (replication), gold, দ্বিতীয় স্বাধীন data উৎস (Dukascopy-ধাঁচ, UTC):
      A  ২০০৭-০২ … ২০১২-১১   ← কখনো দেখা হয়নি (উৎস-১ শুরুর আগে)
      B  ২০১২-১১ … ২০২২-০৩   ← উৎস-১-এর একই সময়, ভিন্ন data feed
      C  ২০২২-০৩ … ২০২৩-০৯   ← কখনো দেখা হয়নি
    পাস: A ও C দুটোতেই গড় R > 0।
T2. Plateau: lookback {96,144,192,240,288} × stop {2.5,3,3.5} — সেরা বিন্দু একা
    উঁচু চূড়া (overfit-এর লক্ষণ) নাকি চওড়া মালভূমি।
T3. অন্য market (একই DEFAULT, কোনো tuning নয়): XAG, Brent, US30, USTEC, US500, DAX,
    BTC, ETH। Holm (N=8, α=5%) — কোনগুলোতে "ধীর trend" নিয়ম সত্যিই কাজ করে।

সব trade-এ বর্তমান Exness Standard খরচ। crypto/index-এ খরচ দামের অনুপাতে
(২০২৬-এর spread ÷ ২০২৬-এর দাম), কারণ সেখানে দাম বছরে বছরে ১০ গুণ পর্যন্ত বদলায়।

চালানো:  python research/fetch_history.py && python research/validate_default.py
"""
from __future__ import annotations

import math
import os
import sys

import numpy as np
import pandas as pd

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, os.path.dirname(HERE))

from research.fetch_history import load_src2, OUT                    # noqa: E402
from research.strategy_lab import simulate, s_bot, cost_px, holm, _ncdf   # noqa: E402
from strategy.trend import StrategyParams, DEFAULT_PARAMS            # noqa: E402

# (absolute খরচ price এককে, অথবা দামের ভগ্নাংশ) — spread + 2×20% slippage
_REF = {  # ২০২৬ Exness Standard spread ÷ ২০২৬-এর মাঝামাঝি দাম (repo data)
    "BTCUSD": 20.0 / 76_700, "ETHUSD": 1.6 / 2_260, "US30": 3.0 / 49_200,
    "USTEC": 2.0 / 26_900, "US500": 0.6 / 6_800, "DE30": 1.8 / 24_000,
}
_ABS = {"XAUUSD": 0.25, "XAGUSD": 0.035, "UKOIL": 0.04}
SESSION = {  # bot-এর instruments.py-র সাথে মিল রেখে
    "XAUUSD": tuple(range(7, 21)), "XAGUSD": tuple(range(7, 21)), "UKOIL": tuple(range(7, 21)),
    "US30": tuple(range(13, 20)), "USTEC": tuple(range(13, 20)), "US500": tuple(range(13, 20)),
    "DE30": tuple(range(7, 16)), "BTCUSD": tuple(range(24)), "ETHUSD": tuple(range(24)),
}


def costs(sym):
    if sym in _ABS:
        return _ABS[sym] * 1.4, 0.0
    return 0.0, _REF[sym] * 1.4


def run(df, sym, p=DEFAULT_PARAMS, mult=1.0):
    c, f = costs(sym)
    return simulate(df, s_bot(df, p, SESSION[sym]), c * mult, f * mult)


def tstat(r):
    r = np.asarray(r, float)
    return float(r.mean() / r.std(ddof=1) * math.sqrt(len(r))) if len(r) > 2 and r.std() > 0 else 0.0


def stats(tr):
    r = tr["r_net"].to_numpy()
    if len(r) == 0:
        return {"n": 0, "mean_R": np.nan, "t": 0.0, "total_R": 0.0, "maxDD_R": 0.0}
    eq = np.cumsum(r)
    return {"n": len(r), "mean_R": r.mean(), "t": tstat(r), "total_R": r.sum(),
            "maxDD_R": float((np.maximum.accumulate(eq) - eq).max()),
            "long_R": tr.loc[tr["dir"] == 1, "r_net"].mean(),
            "short_R": tr.loc[tr["dir"] == -1, "r_net"].mean(),
            "cost_R": tr["r_cost"].mean()}


def t1_replication():
    g = load_src2("XAUUSD")
    tr = run(g, "XAUUSD")
    cuts = [("A ২০০৭–১২ (নতুন)", "2007-01-01", "2012-11-16"),
            ("B ২০১২–২২ (ভিন্ন feed)", "2012-11-16", "2022-03-05"),
            ("C ২০২২–২৩ (নতুন)", "2022-03-05", "2024-01-01")]
    rows = []
    for name, a, b in cuts:
        sub = tr[(tr["exit_time"] >= pd.Timestamp(a, tz="UTC")) &
                 (tr["exit_time"] < pd.Timestamp(b, tz="UTC"))]
        rows.append({"period": name, **stats(sub)})
    for mult in (2.0,):
        tr2 = run(g, "XAUUSD", mult=mult)
        rows.append({"period": f"সব, খরচ ×{mult:g}", **stats(tr2)})
    p25 = os.path.join(OUT, "XAUUSD_2025_h1.csv")
    if os.path.exists(p25):
        d = pd.read_csv(p25); d["time"] = pd.to_datetime(d["time"], utc=True)
        rows.append({"period": "D ২০২৫ (নতুন)", **stats(run(d, "XAUUSD"))})
    tr["y"] = tr["exit_time"].dt.year
    yearly = tr.groupby("y")["r_net"].agg(["count", "mean", "sum"])
    return pd.DataFrame(rows), yearly


def t2_plateau():
    g = load_src2("XAUUSD")
    out = {}
    for lb in (96, 144, 192, 240, 288):
        for st in (2.5, 3.0, 3.5):
            p = StrategyParams(kind="donchian", lookback_h=lb, stop_atr=st)
            out[(lb, st)] = run(g, "XAUUSD", p)["r_net"].mean()
    s = pd.Series(out)
    s.index.names = ["lookback_h", "stop_atr"]
    return s.unstack()


def t3_cross_asset():
    rows = []
    for sym in ("XAGUSD", "UKOIL", "US30", "USTEC", "US500", "DE30", "BTCUSD", "ETHUSD"):
        df = load_src2(sym)
        tr = run(df, sym)
        st = stats(tr)
        is_ = tr[tr["exit_time"] < pd.Timestamp("2019-01-01", tz="UTC")]
        oos = tr[tr["exit_time"] >= pd.Timestamp("2019-01-01", tz="UTC")]
        rows.append({"symbol": sym, "from": str(df["time"].iloc[0].date()), **st,
                     "pre2019_R": is_["r_net"].mean(), "post2019_R": oos["r_net"].mean(),
                     "x2cost_R": run(df, sym, mult=2.0)["r_net"].mean()})
    t = pd.DataFrame(rows)
    t["holm"] = holm([1 - _ncdf(x) for x in t["t"]])
    return t


def main():
    pd.set_option("display.width", 220)
    ff = lambda x: f"{x:.3f}"
    print(f"DEFAULT = {DEFAULT_PARAMS.label()} (session={DEFAULT_PARAMS.use_session})\n")
    rep, yearly = t1_replication()
    print("── T1: gold, স্বাধীন দ্বিতীয় উৎস ──")
    print(rep.to_string(index=False, float_format=ff))
    print("\nবছর অনুযায়ী (R):")
    print(yearly.T.round(2).to_string())
    print("\n── T2: plateau (গড় R/trade, gold ২০০৭–২০২৩) ──")
    print(t2_plateau().to_string(float_format=ff))
    print("\n── T3: অন্য market, একই DEFAULT (Holm N=8) ──")
    print(t3_cross_asset().to_string(index=False, float_format=ff))


if __name__ == "__main__":
    main()
