"""
OTC ল্যাব — Chrome extension (QX Recorder) দিয়ে জমানো Quotex ক্যান্ডেলে একই সৎ পরীক্ষা।

OTC দামের কোনো পাবলিক ইতিহাস নেই, তাই একমাত্র উপায়: নিজে রেকর্ড করা, তারপর যাচাই।
  ১) Quotex (ডেমো) পেজ খোলা রাখো, extension ক্যান্ডেল জমাবে (যে অ্যাসেটের চার্ট/ট্যাব খোলা)
  ২) প্যানেলে "ক্যান্ডেল CSV" চাপো → qx_candles.csv
  ৩) python research/otc_lab.py ~/Downloads/qx_candles.csv --payout 0.86

নিয়ম binary_lab-এর মতোই: এন্ট্রি = পরের ক্যান্ডেলের open, প্রথম 60% IS / শেষ 40% OOS,
Holm-সংশোধন (N = সব স্ট্র্যাটেজি × এক্সপায়ারি × অ্যাসেট)। প্রতি অ্যাসেটে অন্তত ~৩ দিনের
(≈৪,০০০+) ক্যান্ডেল না হলে ফল প্রায় নিশ্চিতভাবে "অনিশ্চিত" আসবে — সেটাই সৎ উত্তর।
"""
import argparse
import os
import sys

import numpy as np
import pandas as pd

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, HERE)
from binary_lab import binom_p_one_sided, breakeven, holm, simulate, stats, strategies  # noqa: E402

EXP = [1, 2, 3, 5]


def load_recorder_csv(paths):
    df = pd.concat([pd.read_csv(p) for p in paths], ignore_index=True)
    df["time"] = pd.to_datetime(df["time_utc"])
    df = df.drop_duplicates(["symbol", "time"]).sort_values(["symbol", "time"])
    return {s: g[["time", "open", "high", "low", "close"]].reset_index(drop=True)
            for s, g in df.groupby("symbol")}


def run(data, payout, min_bars=500):
    be = breakeven(payout)
    rows = []
    for sym, df in data.items():
        if len(df) < min_bars:
            print(f"  {sym}: মাত্র {len(df)} ক্যান্ডেল — বাদ (≥{min_bars} লাগবে)")
            continue
        cut = df["time"].iloc[int(len(df) * 0.6)]
        is_m = (df["time"] < cut).values
        for sname, sig in strategies(df).items():
            for E in EXP:
                ii, _, rr = simulate(df, sig, E, entry="next_open")
                ins = is_m[ii] if len(ii) else np.array([], bool)
                n_is, _, wr_is = stats(rr[ins])
                n_os, w_os, wr_os = stats(rr[~ins])
                rows.append(dict(symbol=sym, strat=sname, expiry=E, n_is=n_is, wr_is=wr_is,
                                 n_oos=n_os, wins_oos=w_os, wr_oos=wr_os))
    R = pd.DataFrame(rows)
    if R.empty:
        return R
    R["p_oos"] = [binom_p_one_sided(w, n, be) for w, n in zip(R.wins_oos, R.n_oos)]
    R["p_holm"] = holm(R.p_oos.values)
    R["pass"] = (R.wr_is > be) & (R.wr_oos > be) & (R.p_holm < 0.05)
    return R


if __name__ == "__main__":
    ap = argparse.ArgumentParser()
    ap.add_argument("csv", nargs="+")
    ap.add_argument("--payout", type=float, default=0.86)
    ap.add_argument("--min-bars", type=int, default=500)
    a = ap.parse_args()
    data = load_recorder_csv(a.csv)
    print(f"অ্যাসেট: { {k: len(v) for k, v in data.items()} }")
    R = run(data, a.payout, a.min_bars)
    if R.empty:
        print("যথেষ্ট ডাটা নেই। আরো কয়েক দিন রেকর্ড করো।")
        sys.exit(0)
    be = breakeven(a.payout)
    print(f"\nN = {len(R)} কনফিগ | payout {a.payout:.0%} → break-even {be:.1%}")
    print(f"PASS (IS>BE, OOS>BE, Holm p<0.05): {int(R['pass'].sum())}")
    tot = R.n_oos.sum()
    print(f"সব OOS ট্রেড একসাথে: n={tot:,} win-rate={R.wins_oos.sum() / max(tot, 1):.2%}")
    g = R.groupby("strat").apply(lambda x: pd.Series(dict(n=x.n_oos.sum(), wr=x.wins_oos.sum() / max(x.n_oos.sum(), 1))),
                                 include_groups=False).sort_values("wr", ascending=False)
    print(g.to_string(formatters={"wr": "{:.2%}".format, "n": "{:,.0f}".format}))
    if R["pass"].any():
        print("\nPASS:")
        print(R[R["pass"]].to_string(index=False))
    out = os.path.join(HERE, "otc_lab_results.csv")
    R.to_csv(out, index=False)
    print("\nসব ফল:", out)
