"""
Binary/Digital option (Quotex-স্টাইল) স্ট্র্যাটেজি ল্যাব — সৎ পরিসংখ্যান সহ।

প্রশ্ন: Quotex/Telegram-এ জনপ্রিয় শর্ট-এক্সপায়ারি স্ট্র্যাটেজিগুলো (RSI, Bollinger,
ক্যান্ডেল-কালার, স্ট্রিক, EMA ক্রস, engulfing ...) কি break-even win-rate পার হয়?

  break-even win-rate = 1 / (1 + payout)
     payout 0.92 → 52.1%   payout 0.85 → 54.1%   payout 0.80 → 55.6%   payout 0.70 → 58.8%

নিয়ম (আগে থেকে ঠিক করা, ফলাফল দেখার আগে):
  * ডাটা: আসল-মার্কেট M1, ১০টা মার্কেট (research/fetch_m1.py)। সময়ের প্রথম 60% = IS, শেষ 40% = OOS।
  * এন্ট্রি = সিগন্যাল ক্যান্ডেলের close (শূন্য latency — বাস্তবের চেয়ে আমাদের পক্ষে সুবিধাজনক)।
    রোবাস্টনেস: এন্ট্রি = পরের ক্যান্ডেলের open (`--entry next_open`)।
  * রেজাল্ট = এক্সপায়ারিতে (E মিনিট পর) close। সমান হলে "draw" = টাকা ফেরত (গোনা হয় না)।
  * এক মার্কেটে একসাথে একটাই ট্রেড (overlap নেই), আর E মিনিটের ভেতরে ডাটা-গ্যাপ থাকলে ট্রেড বাদ।
  * PASS = IS ও OOS দুটোতেই win-rate > 54.1% (payout 0.85), আর OOS-এ binomial one-sided
    p-value Holm-সংশোধনের পর < 0.05 (N = সব কনফিগ × মার্কেট × এক্সপায়ারি)।

চালাও:  python research/binary_lab.py            (~1 মিনিট)
        python research/binary_lab.py --entry next_open
"""
import argparse
import json
import math
import os
import sys

import numpy as np
import pandas as pd

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, HERE)
from fetch_m1 import FILES, load_m1  # noqa: E402

EXPIRIES = [1, 2, 3, 5, 15]          # মিনিট
PAYOUT_REF = 0.85                    # PASS-এর জন্য রেফারেন্স payout
IS_FRAC = 0.60


def breakeven(payout):
    return 1.0 / (1.0 + payout)


def ev_per_trade(winrate, payout):
    """প্রতি $1 স্টেকে প্রত্যাশিত লাভ (draw বাদ দিয়ে)।"""
    return winrate * payout - (1 - winrate)


# ---------------------------------------------------------------- indicators
def rsi(close, n):
    d = np.diff(close, prepend=close[0])
    up = pd.Series(np.where(d > 0, d, 0.0)).ewm(alpha=1 / n, adjust=False).mean().values
    dn = pd.Series(np.where(d < 0, -d, 0.0)).ewm(alpha=1 / n, adjust=False).mean().values
    rs = up / np.where(dn == 0, np.nan, dn)
    out = 100 - 100 / (1 + rs)
    return np.where(dn == 0, 100.0, out)


def bbands(close, n=20, k=2.0):
    s = pd.Series(close)
    m = s.rolling(n).mean().values
    sd = s.rolling(n).std(ddof=0).values
    return m - k * sd, m, m + k * sd


def ema(close, n):
    return pd.Series(close).ewm(span=n, adjust=False).mean().values


def streak(o, c):
    """পরপর একই রঙের ক্যান্ডেল সংখ্যা (+ সবুজ, − লাল)।"""
    col = np.sign(c - o)
    out = np.zeros(len(c))
    for i in range(len(c)):
        if col[i] == 0:
            out[i] = 0
        elif i > 0 and np.sign(out[i - 1]) == col[i]:
            out[i] = out[i - 1] + col[i]
        else:
            out[i] = col[i]
    return out


# ---------------------------------------------------------------- strategies
# প্রতিটা ফাংশন: +1 = CALL (উপরে), −1 = PUT (নিচে), 0 = ট্রেড নেই — ক্যান্ডেল t-র close-এ জানা তথ্য দিয়ে।
def strategies(df):
    o, h, l, c = (df[k].values for k in ("open", "high", "low", "close"))
    col = np.sign(c - o)
    S = {}
    S["candle_follow"] = col
    S["candle_reverse"] = -col
    for n, lo, hi in ((14, 30, 70), (7, 20, 80), (3, 10, 90)):
        r = rsi(c, n)
        S[f"rsi{n}_{lo}_{hi}_rev"] = np.where(r < lo, 1, np.where(r > hi, -1, 0))
    lb, mid, ub = bbands(c)
    S["bb20_rev"] = np.where(c < lb, 1, np.where(c > ub, -1, 0))
    S["bb20_breakout"] = -S["bb20_rev"]
    r14 = rsi(c, 14)
    S["rsi_bb_rev"] = np.where((c < lb) & (r14 < 30), 1, np.where((c > ub) & (r14 > 70), -1, 0))
    st = streak(o, c)
    for k in (3, 4, 5):
        S[f"streak{k}_rev"] = np.where(st <= -k, 1, np.where(st >= k, -1, 0))
        S[f"streak{k}_follow"] = -S[f"streak{k}_rev"]
    e9, e21 = ema(c, 9), ema(c, 21)
    up = (e9 > e21) & (np.roll(e9, 1) <= np.roll(e21, 1))
    dn = (e9 < e21) & (np.roll(e9, 1) >= np.roll(e21, 1))
    S["ema9_21_cross"] = np.where(up, 1, np.where(dn, -1, 0))
    po, pc = np.roll(o, 1), np.roll(c, 1)
    bull = (pc < po) & (c > o) & (c >= po) & (o <= pc)
    bear = (pc > po) & (c < o) & (c <= po) & (o >= pc)
    S["engulfing"] = np.where(bull, 1, np.where(bear, -1, 0))
    m15 = c - np.roll(c, 15)
    S["mom15_follow"] = np.sign(m15)
    # পিনবার/লম্বা উইক রিজেকশন
    rng = np.maximum(h - l, 1e-12)
    lw, uw = np.minimum(o, c) - l, h - np.maximum(o, c)
    S["wick_reject"] = np.where(lw / rng > 0.6, 1, np.where(uw / rng > 0.6, -1, 0))
    for k in S:
        S[k] = np.asarray(S[k], dtype=float)
        S[k][:30] = 0  # warm-up
    return S


# ---------------------------------------------------------------- simulator
def simulate(df, sig, expiry, entry="close"):
    """ট্রেড-বাই-ট্রেড ফল: array of (index, dir, outcome) ; outcome +1 win, −1 loss, 0 draw."""
    t = df["time"].values.astype("datetime64[m]").astype(np.int64)
    c = df["close"].values
    eprice = c if entry == "close" else np.roll(df["open"].values, -1)
    n = len(c)
    # t+E-এর ইনডেক্স: সময়ের ভিত্তিতে খোঁজা (গ্যাপ থাকলে বাদ)
    tgt = np.searchsorted(t, t + expiry)
    tgt_ok = (tgt < n)
    tgt = np.minimum(tgt, n - 1)
    tgt_ok &= (t[tgt] == t + expiry)
    if entry != "close":
        nxt_ok = np.r_[t[1:] - t[:-1] == 1, False]
        tgt_ok &= nxt_ok
    idx = np.flatnonzero((sig != 0) & tgt_ok)
    out_i, out_d, out_r = [], [], []
    busy_until = -1
    for i in idx:
        if t[i] < busy_until:
            continue
        d = sig[i]
        move = c[tgt[i]] - eprice[i]
        r = 0 if move == 0 else (1 if np.sign(move) == d else -1)
        out_i.append(i); out_d.append(d); out_r.append(r)
        busy_until = t[i] + expiry
    return np.array(out_i, dtype=int), np.array(out_d), np.array(out_r)


def binom_p_one_sided(wins, n, p0):
    """P(X ≥ wins | n, p0) — normal approx (continuity corrected); n বড় তাই যথেষ্ট।"""
    if n == 0:
        return 1.0
    mu, sd = n * p0, math.sqrt(n * p0 * (1 - p0))
    z = (wins - 0.5 - mu) / sd
    return 0.5 * math.erfc(z / math.sqrt(2))


def holm(pvals):
    order = np.argsort(pvals)
    m = len(pvals)
    adj = np.empty(m)
    run = 0.0
    for k, j in enumerate(order):
        run = max(run, (m - k) * pvals[j])
        adj[j] = min(1.0, run)
    return adj


def stats(res):
    w = int((res == 1).sum()); lo = int((res == -1).sum())
    n = w + lo
    return n, w, (w / n if n else float("nan"))


def run(entry="close", markets=None, verbose=True):
    rows = []
    for name in (markets or FILES):
        df = load_m1(name)
        cut_t = df["time"].iloc[int(len(df) * IS_FRAC)]
        S = strategies(df)
        is_mask_time = df["time"].values < np.datetime64(cut_t)
        for sname, sig in S.items():
            for E in EXPIRIES:
                ii, dd, rr = simulate(df, sig, E, entry)
                ins = is_mask_time[ii] if len(ii) else np.array([], bool)
                n_is, w_is, wr_is = stats(rr[ins])
                n_os, w_os, wr_os = stats(rr[~ins])
                rows.append(dict(market=name, strat=sname, expiry=E,
                                 n_is=n_is, wr_is=wr_is, n_oos=n_os, wins_oos=w_os, wr_oos=wr_os,
                                 draws=int((rr == 0).sum())))
        if verbose:
            print("done", name, flush=True)
    R = pd.DataFrame(rows)
    be = breakeven(PAYOUT_REF)
    R["p_oos"] = [binom_p_one_sided(w, n, be) for w, n in zip(R.wins_oos, R.n_oos)]
    R["p_holm"] = holm(R["p_oos"].values)
    R["pass"] = (R.wr_is > be) & (R.wr_oos > be) & (R.p_holm < 0.05)
    R["p_vs50"] = [binom_p_one_sided(w, n, 0.5) for w, n in zip(R.wins_oos, R.n_oos)]
    return R


def summarize(R):
    be = breakeven(PAYOUT_REF)
    print(f"\nমোট কনফিগ N = {len(R)} | রেফারেন্স payout {PAYOUT_REF:.2f} → break-even {be:.1%}")
    print(f"PASS (IS>BE, OOS>BE, Holm p<0.05): {int(R['pass'].sum())}")
    tot_n = R.n_oos.sum()
    print(f"সব OOS ট্রেড একসাথে: n={tot_n:,}  win-rate={R.wins_oos.sum()/tot_n:.2%}")
    print(f"OOS win-rate > 52.1% (payout 0.92-এরও break-even) এমন কনফিগ (n≥200): "
          f"{int(((R.wr_oos > breakeven(0.92)) & (R.n_oos >= 200)).sum())}/{int((R.n_oos >= 200).sum())}")
    print(f"IS আর OOS দুটোতেই >54.1% (n≥200): "
          f"{int(((R.wr_is > be) & (R.wr_oos > be) & (R.n_oos >= 200)).sum())}")
    g = R.groupby("strat").apply(lambda x: pd.Series(dict(
        n=x.n_oos.sum(), wr=x.wins_oos.sum() / max(x.n_oos.sum(), 1))), include_groups=False)
    print("\nস্ট্র্যাটেজি অনুযায়ী (সব মার্কেট+এক্সপায়ারি, OOS):")
    print(g.sort_values("wr", ascending=False).to_string(formatters={"wr": "{:.2%}".format, "n": "{:,.0f}".format}))
    ge = R.groupby("expiry").apply(lambda x: x.wins_oos.sum() / x.n_oos.sum(), include_groups=False)
    print("\nএক্সপায়ারি অনুযায়ী OOS win-rate:", {int(k): f"{v:.2%}" for k, v in ge.items()})
    top = R[R.n_oos >= 200].sort_values("wr_oos", ascending=False).head(12)
    print("\nসেরা ১২টা (OOS win-rate, n≥200) — Holm-এর পরে কি টেকে?")
    print(top[["market", "strat", "expiry", "n_is", "wr_is", "n_oos", "wr_oos", "p_oos", "p_holm"]]
          .to_string(index=False, formatters={"wr_is": "{:.2%}".format, "wr_oos": "{:.2%}".format,
                                               "p_oos": "{:.1e}".format, "p_holm": "{:.2f}".format}))


if __name__ == "__main__":
    ap = argparse.ArgumentParser()
    ap.add_argument("--entry", default="close", choices=["close", "next_open"])
    a = ap.parse_args()
    R = run(a.entry)
    summarize(R)
    out = os.path.join(HERE, f"binary_lab_results_{a.entry}.csv")
    R.to_csv(out, index=False)
    print("\nসব ফল:", out)
