"""
"পরের ক্যান্ডেল" v2 ফিচার — v1 (qx/features.py-এর ২৪টা) + বহু-টাইমফ্রেম, ভোলাটিলিটি-রেজিম,
লোকাল autocorrelation আর আগের ক্যান্ডেলগুলোর আকার। (v3.2: EMA200→EMA100, warm-up 200→130) সবই ক্যান্ডেল t-র close-এ জানা তথ্য।
প্রতিটা হিসাব সহজ (EMA / rolling sum / max / min) যাতে extension-এর JS-এ হুবহু বানানো যায়।
"""
import numpy as np
import pandas as pd

from qx.features import FEATURES as V1, _ema, _ewm, _roll, compute as compute_v1

EXTRA = ["ret5", "ret15", "ret60", "pos30", "pos120", "vol_ratio", "ac30", "ac_x_ret1",
         "col_sum5", "body1", "body2", "ema100_dist", "wick_bal3", "rng_trend"]
WARM = 130   # এর আগের ক্যান্ডেলে ফিচার 0 — Quotex পেজ নিজেই ~২০০ ক্যান্ডেল ইতিহাস দেয়, তাই ২০০-র কম রাখা হয়েছে
TIME = ["hour_sin", "hour_cos"]
FEATURES2 = V1 + EXTRA


def _rsum(x, n):
    return pd.Series(x).rolling(n, min_periods=1).sum().values


def _rmax(x, n):
    return pd.Series(x).rolling(n, min_periods=1).max().values


def _rmin(x, n):
    return pd.Series(x).rolling(n, min_periods=1).min().values


def compute(df, with_time=False):
    F = compute_v1(df)
    o, h, l, c = (df[k].values.astype(float) for k in ("open", "high", "low", "close"))
    rng = np.maximum(h - l, 1e-12)
    c1 = _roll(c, 1)
    tr = np.maximum(h - l, np.maximum(np.abs(h - c1), np.abs(l - c1)))
    atr = np.maximum(_ewm(tr, 1.0 / 14), 1e-12)
    for k, lim in ((5, 10), (15, 15), (60, 25)):
        F[f"ret{k}"] = np.clip((c - _roll(c, k)) / atr, -lim, lim)
    for n in (30, 120):
        hh, ll = _rmax(h, n), _rmin(l, n)
        F[f"pos{n}"] = (c - ll) / np.maximum(hh - ll, 1e-12) * 2 - 1
    F["vol_ratio"] = np.clip(atr / np.maximum(_ewm(tr, 1.0 / 240), 1e-12), 0, 5)
    r = c - c1
    r1 = _roll(r, 1)
    num, den = _rsum(r * r1, 30), _rsum(r * r, 30)
    F["ac30"] = np.clip(num / np.maximum(den, 1e-18), -1, 1)
    F["ac_x_ret1"] = F["ac30"] * F["ret1"]
    col = np.sign(c - o)
    F["col_sum5"] = _rsum(col, 5) / 5
    body = (c - o) / rng
    F["body1"] = _roll(body, 1)
    F["body2"] = _roll(body, 2)
    F["ema100_dist"] = np.clip((c - _ema(c, 100)) / atr, -20, 20)
    up_w = (h - np.maximum(o, c)) / rng
    lo_w = (np.minimum(o, c) - l) / rng
    F["wick_bal3"] = _rsum(lo_w - up_w, 3) / 3
    F["rng_trend"] = np.clip(_ema(rng, 5) / np.maximum(_ema(rng, 30), 1e-12), 0, 5)
    if with_time:
        hr = (df["time"].dt.hour.values + df["time"].dt.minute.values / 60.0) * (2 * np.pi / 24)
        F["hour_sin"], F["hour_cos"] = np.sin(hr), np.cos(hr)
    for k in F:
        F[k] = np.asarray(F[k], dtype=float)
        F[k][:WARM] = 0.0
    return F
