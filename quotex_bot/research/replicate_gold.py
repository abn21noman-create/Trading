"""
স্বাধীন যাচাই (pre-registered) — binary_lab-এর "সেরা" ধারণা কি অন্য ফিড + অন্য বছরে টেকে?

binary_lab (২০২৩, ১০ মার্কেট, next_open এন্ট্রি) থেকে একমাত্র আশাজাগানো পরিবার:
  rsi_bb_rev  (Bollinger 20/2-এর বাইরে close + RSI14 <30/>70 → উল্টো দিকে ট্রেড)
  OOS pooled win-rate 53.15% (n≈88k) — payout ≥ ~0.89 হলে শুধু break-even-এর একটু উপরে।

এই ফাইল লেখার আগে নিয়ম ঠিক করা হয়েছে:
  ডাটা  = budimanlai/forex-tick XAUUSD M1 2021–2025 (ভিন্ন ব্রোকার ফিড; ২০২৩ বাদে সব বছর নতুন)
  এন্ট্রি = পরের ক্যান্ডেলের open, এক্সপায়ারি 1/2/3/5 মিনিট, overlap নেই
  PASS-১ (দুর্বল): pooled win-rate > 52.1% (payout 0.92-এর BE), one-sided p < 0.05
  PASS-২ (বাস্তব): pooled win-rate > 54.1% (payout 0.85-এর BE), one-sided p < 0.05
  আর প্রতিটা বছর আলাদাভাবে > 52.1% হতে হবে (স্থিতিশীলতা)।
সাথে বাকি সব পরিবারও দেখানো হয় (Holm, N = 18 পরিবার × 4 এক্সপায়ারি)।

চালাও: python research/replicate_gold.py
"""
import os
import sys

import numpy as np
import pandas as pd

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, HERE)
from binary_lab import binom_p_one_sided, breakeven, holm, simulate, strategies  # noqa: E402
from fetch_m1 import load_gold_long  # noqa: E402

EXP = [1, 2, 3, 5]


def main():
    df = load_gold_long()
    print(f"gold src2: {len(df):,} M1 bars {df.time.iloc[0]} → {df.time.iloc[-1]}")
    yr = df["time"].dt.year.values
    S = strategies(df)
    rows = []
    per_year = {}
    for sname, sig in S.items():
        for E in EXP:
            ii, dd, rr = simulate(df, sig, E, entry="next_open")
            keep = rr != 0
            w = int((rr[keep] == 1).sum()); n = int(keep.sum())
            rows.append(dict(strat=sname, expiry=E, n=n, wins=w, wr=w / max(n, 1)))
            if sname == "rsi_bb_rev":
                y = yr[ii][keep]
                for Y in np.unique(y):
                    m = y == Y
                    a = per_year.setdefault(int(Y), [0, 0])
                    a[0] += int((rr[keep][m] == 1).sum()); a[1] += int(m.sum())
    R = pd.DataFrame(rows)
    R["p_vs521"] = [binom_p_one_sided(w, n, breakeven(0.92)) for w, n in zip(R.wins, R.n)]
    R["holm_521"] = holm(R.p_vs521.values)

    x = R[R.strat == "rsi_bb_rev"]
    W, N = x.wins.sum(), x.n.sum()
    print("\n=== Pre-registered: rsi_bb_rev (expiry 1/2/3/5 pooled) ===")
    print(f"n={N:,}  win-rate={W/N:.2%}")
    p1 = binom_p_one_sided(W, N, breakeven(0.92)); p2 = binom_p_one_sided(W, N, breakeven(0.85))
    print(f"vs 52.1% (payout .92): p={p1:.2g} → {'PASS-১' if p1 < .05 else 'FAIL-১'}")
    print(f"vs 54.1% (payout .85): p={p2:.2g} → {'PASS-২' if p2 < .05 else 'FAIL-২'}")
    print("প্রতি বছর:", {Y: f"{a[0]/a[1]:.2%} (n={a[1]})" for Y, a in sorted(per_year.items())})
    ok_years = all(a[0] / a[1] > breakeven(0.92) for a in per_year.values())
    print("সব বছর > 52.1%?", "হ্যাঁ" if ok_years else "না")
    print("\nএক্সপায়ারি অনুযায়ী:")
    print(x[["expiry", "n", "wr", "p_vs521"]].to_string(index=False, formatters={"wr": "{:.2%}".format}))

    g = R.groupby("strat").apply(lambda z: pd.Series(dict(n=z.n.sum(), wr=z.wins.sum() / z.n.sum())),
                                 include_groups=False).sort_values("wr", ascending=False)
    print("\nসব পরিবার (gold 2021–25, next_open, এক্সপায়ারি 1–5 pooled):")
    print(g.to_string(formatters={"wr": "{:.2%}".format, "n": "{:,.0f}".format}))
    print(f"\nHolm (N={len(R)}) পরে 52.1%-এর উপরে টেকে: {int((R.holm_521 < .05).sum())} | "
          f"54.1%-এর উপরে কাঁচা win-rate: {int((R.wr > breakeven(0.85)).sum())}")
    R.to_csv(os.path.join(HERE, "replicate_gold_results.csv"), index=False)


if __name__ == "__main__":
    main()
