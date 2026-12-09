"""
ক্যান্ডেল প্যাটার্ন + ইন্ডিকেটর ফিচার — "পরের ক্যান্ডেল" গবেষণা আর extension (core.js) দুটোতেই হুবহু এক।

প্রতিটা ফিচার ক্যান্ডেল t-র close-এ জানা তথ্য দিয়ে হিসাব (ভবিষ্যৎ দেখা নেই)।
প্যাটার্ন: +1 = বুলিশ (পাঠ্যবই অনুযায়ী উপরে যাওয়ার ইঙ্গিত), −1 = বেয়ারিশ, 0 = নেই।
"""
import numpy as np
import pandas as pd

PATTERNS = ["engulfing", "hammer_star", "marubozu", "harami", "three_soldiers_crows",
            "morning_evening_star", "doji_reversal", "piercing_darkcloud", "tweezer", "inside_break"]

NUMERIC = ["rsi14", "rsi3", "bb_pctb", "ema_trend", "ema50_dist", "stoch", "macd_hist",
           "streak", "ret1", "ret3", "body", "upper_wick", "lower_wick", "range_atr"]

FEATURES = PATTERNS + NUMERIC


def _ewm(x, alpha):
    return pd.Series(x).ewm(alpha=alpha, adjust=False).mean().values


def _ema(x, n):
    return _ewm(x, 2.0 / (n + 1))


def _rsi(c, n):
    d = np.diff(c, prepend=c[0])
    up = _ewm(np.where(d > 0, d, 0.0), 1.0 / n)
    dn = _ewm(np.where(d < 0, -d, 0.0), 1.0 / n)
    with np.errstate(divide="ignore", invalid="ignore"):
        r = 100 - 100 / (1 + up / np.where(dn == 0, np.nan, dn))
    return np.where(dn == 0, 100.0, r)


def _roll(x, k):
    """x[t-k] (শুরুর দিকে প্রথম মান দিয়ে ভরা)।"""
    out = np.empty_like(x)
    out[:k] = x[0]
    out[k:] = x[:-k]
    return out


def _rolling(x, n, fn):
    s = pd.Series(x).rolling(n, min_periods=1)
    return getattr(s, fn)().values


def compute(df):
    """dict: নাম → np.ndarray (len = len(df))। প্রথম 50টা ক্যান্ডেল warm-up (সব 0)।"""
    o, h, l, c = (df[k].values.astype(float) for k in ("open", "high", "low", "close"))
    rng = np.maximum(h - l, 1e-12)
    body = c - o
    absb = np.abs(body)
    up_w = h - np.maximum(o, c)
    lo_w = np.minimum(o, c) - l
    tr = np.maximum(h - l, np.maximum(np.abs(h - _roll(c, 1)), np.abs(l - _roll(c, 1))))
    atr = np.maximum(_ewm(tr, 1.0 / 14), 1e-12)
    col = np.sign(body)
    o1, c1, h1, l1 = _roll(o, 1), _roll(c, 1), _roll(h, 1), _roll(l, 1)
    o2, c2 = _roll(o, 2), _roll(c, 2)
    col1, col2 = np.sign(c1 - o1), np.sign(c2 - o2)
    absb1 = np.abs(c1 - o1)
    absb2 = np.abs(c2 - o2)
    ema9, ema21, ema50 = _ema(c, 9), _ema(c, 21), _ema(c, 50)
    down_ctx = c1 < _ema(c, 10)   # আগের দিকে নিম্নমুখী প্রেক্ষাপট
    up_ctx = c1 > _ema(c, 10)

    F = {}
    F["engulfing"] = np.where((col1 < 0) & (col > 0) & (c >= o1) & (o <= c1), 1,
                              np.where((col1 > 0) & (col < 0) & (c <= o1) & (o >= c1), -1, 0))
    small = absb <= 0.35 * rng
    F["hammer_star"] = np.where(small & (lo_w >= 2 * np.maximum(absb, 1e-12)) & (up_w <= 0.25 * rng) & down_ctx, 1,
                                np.where(small & (up_w >= 2 * np.maximum(absb, 1e-12)) & (lo_w <= 0.25 * rng) & up_ctx, -1, 0))
    F["marubozu"] = np.where(absb >= 0.9 * rng, col, 0)
    F["harami"] = np.where((absb1 > 0) & (np.maximum(o, c) <= np.maximum(o1, c1)) & (np.minimum(o, c) >= np.minimum(o1, c1))
                           & (absb < 0.5 * absb1) & (col != 0), -col1, 0)
    F["three_soldiers_crows"] = np.where((col > 0) & (col1 > 0) & (col2 > 0) & (c > c1) & (c1 > c2), 1,
                                         np.where((col < 0) & (col1 < 0) & (col2 < 0) & (c < c1) & (c1 < c2), -1, 0))
    mid2 = (o2 + c2) / 2
    star_small = absb1 <= 0.3 * np.maximum(absb2, 1e-12)
    F["morning_evening_star"] = np.where((col2 < 0) & star_small & (col > 0) & (c > mid2), 1,
                                         np.where((col2 > 0) & star_small & (col < 0) & (c < mid2), -1, 0))
    doji1 = absb1 <= 0.1 * np.maximum(h1 - l1, 1e-12)
    F["doji_reversal"] = np.where(doji1 & (col > 0) & down_ctx, 1, np.where(doji1 & (col < 0) & up_ctx, -1, 0))
    mid1 = (o1 + c1) / 2
    F["piercing_darkcloud"] = np.where((col1 < 0) & (col > 0) & (o <= c1) & (c > mid1) & (c < o1), 1,
                                       np.where((col1 > 0) & (col < 0) & (o >= c1) & (c < mid1) & (c > o1), -1, 0))
    tol = 0.1 * atr
    F["tweezer"] = np.where((np.abs(l - l1) <= tol) & (col1 < 0) & (col > 0), 1,
                            np.where((np.abs(h - h1) <= tol) & (col1 > 0) & (col < 0), -1, 0))
    h2, l2 = _roll(h, 2), _roll(l, 2)
    inside1 = (h1 <= h2) & (l1 >= l2)
    F["inside_break"] = np.where(inside1 & (c > h1), 1, np.where(inside1 & (c < l1), -1, 0))

    F["rsi14"] = (_rsi(c, 14) - 50) / 50
    F["rsi3"] = (_rsi(c, 3) - 50) / 50
    m = _rolling(c, 20, "mean")
    sd = pd.Series(c).rolling(20, min_periods=1).std(ddof=0).values
    F["bb_pctb"] = np.clip((c - m) / np.maximum(2 * sd, 1e-12), -3, 3)
    F["ema_trend"] = np.clip((ema9 - ema21) / atr, -5, 5)
    F["ema50_dist"] = np.clip((c - ema50) / atr, -10, 10)
    hh, ll = _rolling(h, 14, "max"), _rolling(l, 14, "min")
    F["stoch"] = (c - ll) / np.maximum(hh - ll, 1e-12) * 2 - 1
    macd = _ema(c, 12) - _ema(c, 26)
    F["macd_hist"] = np.clip((macd - _ema(macd, 9)) / atr, -5, 5)
    st = np.zeros(len(c))
    for i in range(1, len(c)):
        if col[i] != 0 and np.sign(st[i - 1]) == col[i]:
            st[i] = st[i - 1] + col[i]
        else:
            st[i] = col[i]
    F["streak"] = np.clip(st, -6, 6) / 6
    F["ret1"] = np.clip((c - c1) / atr, -5, 5)
    F["ret3"] = np.clip((c - _roll(c, 3)) / atr, -8, 8)
    F["body"] = body / rng
    F["upper_wick"] = up_w / rng
    F["lower_wick"] = lo_w / rng
    F["range_atr"] = np.clip(rng / atr, 0, 6)
    for k in F:
        F[k] = np.asarray(F[k], dtype=float)
        F[k][:50] = 0.0
    return F


def matrix(df):
    F = compute(df)
    return np.column_stack([F[k] for k in FEATURES])


def next_candle_labels(df):
    """y[t] = পরের ক্যান্ডেলের রঙ (+1/−1, সমান = 0) — এন্ট্রি পরের open, এক্সপায়ারি ১ মিনিট।
    ok[t] = t+1 ক্যান্ডেল ঠিক এক মিনিট পরে আছে (গ্যাপ নেই)।"""
    t = df["time"].values.astype("datetime64[m]").astype(np.int64)
    o, c = df["open"].values, df["close"].values
    y = np.zeros(len(df))
    y[:-1] = np.sign(c[1:] - o[1:])
    ok = np.zeros(len(df), bool)
    ok[:-1] = (t[1:] - t[:-1]) == 1
    return y, ok


# ------------------------------------------------------------------ logistic regression (numpy)
class Logit:
    """L2-regularized logistic regression, ফিচার standardize করে। JS-এ export করা যায়।"""

    def __init__(self, l2=1.0, iters=300, lr=0.5):
        self.l2, self.iters, self.lr = l2, iters, lr

    def fit(self, X, y01):
        self.mu = X.mean(0)
        self.sd = np.where(X.std(0) < 1e-9, 1.0, X.std(0))
        Z = (X - self.mu) / self.sd
        n, k = Z.shape
        w = np.zeros(k); b = 0.0
        for _ in range(self.iters):
            p = 1 / (1 + np.exp(-(Z @ w + b)))
            g = p - y01
            w -= self.lr * (Z.T @ g / n + self.l2 * w / n)
            b -= self.lr * g.mean()
        self.w, self.b = w, b
        return self

    def prob_up(self, X):
        Z = (X - self.mu) / self.sd
        return 1 / (1 + np.exp(-(Z @ self.w + self.b)))

    def export(self):
        return dict(features=FEATURES, mu=self.mu.tolist(), sd=self.sd.tolist(), w=self.w.tolist(), b=float(self.b))
