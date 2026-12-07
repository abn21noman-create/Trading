"""
Feature Engineering Layer
=========================
কাঁচা OHLCV থেকে অর্থপূর্ণ feature বানায় — যা alpha ও ML মডেল ব্যবহার করে।
হেজ ফান্ডে এটাকে "feature store" বলে; training ও live-এ একই হিসাব হওয়া
জরুরি (training-serving skew এড়াতে — Quant 2.0 আর্কিটেকচার)।

সব ইন্ডিকেটর শুধু numpy/pandas দিয়ে — কোনো বাইরের TA library লাগে না।
"""
import numpy as np
import pandas as pd
from settings import CONFIG


def ema(s: pd.Series, period: int) -> pd.Series:
    return s.ewm(span=period, adjust=False).mean()


def rsi(s: pd.Series, period: int) -> pd.Series:
    delta = s.diff()
    gain = delta.clip(lower=0)
    loss = -delta.clip(upper=0)
    avg_gain = gain.ewm(alpha=1/period, adjust=False).mean()
    avg_loss = loss.ewm(alpha=1/period, adjust=False).mean()
    rs = avg_gain / avg_loss.replace(0, np.nan)
    return (100 - 100 / (1 + rs)).fillna(50)


def atr(df: pd.DataFrame, period: int) -> pd.Series:
    h, l, c = df["high"], df["low"], df["close"]
    prev_c = c.shift(1)
    tr = pd.concat([h - l, (h - prev_c).abs(), (l - prev_c).abs()], axis=1).max(axis=1)
    return tr.ewm(alpha=1/period, adjust=False).mean()


def macd(s: pd.Series, fast: int, slow: int, signal: int):
    macd_line = ema(s, fast) - ema(s, slow)
    signal_line = ema(macd_line, signal)
    hist = macd_line - signal_line
    return macd_line, signal_line, hist


def bollinger(s: pd.Series, period: int, n_std: float):
    mid = s.rolling(period).mean()
    std = s.rolling(period).std()
    upper = mid + n_std * std
    lower = mid - n_std * std
    pctb = (s - lower) / (upper - lower).replace(0, np.nan)
    return upper, mid, lower, pctb


def stochastic(df, k=14, d=3):
    """Stochastic oscillator (%K, %D)।"""
    low_k = df["low"].rolling(k).min()
    high_k = df["high"].rolling(k).max()
    pk = 100 * (df["close"] - low_k) / (high_k - low_k).replace(0, np.nan)
    return pk.fillna(50), pk.rolling(d).mean().fillna(50)


def adx(df, period=14):
    """Average Directional Index — trend শক্তি (0-100)।"""
    h, l, c = df["high"], df["low"], df["close"]
    up = h.diff(); dn = -l.diff()
    plus_dm = np.where((up > dn) & (up > 0), up, 0.0)
    minus_dm = np.where((dn > up) & (dn > 0), dn, 0.0)
    tr = pd.concat([h - l, (h - c.shift()).abs(), (l - c.shift()).abs()],
                   axis=1).max(axis=1)
    atr_ = tr.ewm(alpha=1/period, adjust=False).mean().replace(0, np.nan)
    plus_di = 100 * pd.Series(plus_dm, index=df.index).ewm(
        alpha=1/period, adjust=False).mean() / atr_
    minus_di = 100 * pd.Series(minus_dm, index=df.index).ewm(
        alpha=1/period, adjust=False).mean() / atr_
    dx = 100 * (plus_di - minus_di).abs() / (plus_di + minus_di).replace(0, np.nan)
    return dx.ewm(alpha=1/period, adjust=False).mean().fillna(0)


def cci(df, period=20):
    """Commodity Channel Index।"""
    tp = (df["high"] + df["low"] + df["close"]) / 3
    sma = tp.rolling(period).mean()
    mad = tp.rolling(period).apply(lambda x: np.abs(x - x.mean()).mean(), raw=True)
    return ((tp - sma) / (0.015 * mad.replace(0, np.nan))).fillna(0)


def williams_r(df, period=14):
    """Williams %R — momentum।"""
    hh = df["high"].rolling(period).max()
    ll = df["low"].rolling(period).min()
    return (-100 * (hh - df["close"]) / (hh - ll).replace(0, np.nan)).fillna(-50)


def obv(df):
    """On-Balance Volume।"""
    sign = np.sign(df["close"].diff().fillna(0))
    return (sign * df["volume"]).cumsum()


def mfi(df, period=14):
    """Money Flow Index — volume-weighted RSI।"""
    tp = (df["high"] + df["low"] + df["close"]) / 3
    mf = tp * df["volume"]
    pos = mf.where(tp > tp.shift(), 0).rolling(period).sum()
    neg = mf.where(tp < tp.shift(), 0).rolling(period).sum()
    mr = pos / neg.replace(0, np.nan)
    return (100 - 100 / (1 + mr)).fillna(50)


def vwap_dist(df, period=20):
    """rolling VWAP থেকে দূরত্ব (%)।"""
    tp = (df["high"] + df["low"] + df["close"]) / 3
    pv = (tp * df["volume"]).rolling(period).sum()
    vv = df["volume"].rolling(period).sum().replace(0, np.nan)
    return ((df["close"] - pv / vv) / df["close"]).fillna(0)


def roc(s, period=10):
    """Rate of Change।"""
    return s.pct_change(period).fillna(0)


def build_features(df: pd.DataFrame) -> pd.DataFrame:
    """মূল function: DataFrame-এ সব feature কলাম যোগ করে ফেরত দেয়।"""
    a = CONFIG.alpha
    out = df.copy()
    c = out["close"]

    # ---- trend ----
    out["ema_fast"] = ema(c, a.ema_fast)
    out["ema_slow"] = ema(c, a.ema_slow)
    macd_line, macd_sig, macd_hist = macd(c, a.ema_fast, a.ema_slow, a.macd_signal)
    out["macd"] = macd_line
    out["macd_signal"] = macd_sig
    out["macd_hist"] = macd_hist

    # ---- momentum / reversion ----
    out["rsi"] = rsi(c, a.rsi_period)
    up, mid, low, pctb = bollinger(c, a.bb_period, a.bb_std)
    out["bb_pctb"] = pctb
    out["bb_width"] = (up - low) / mid

    # ---- volatility ----
    out["atr"] = atr(out, a.atr_period)
    out["ret_1"] = c.pct_change()
    out["vol_20"] = out["ret_1"].rolling(20).std()

    # ---- ML-এর জন্য lagged returns ও normalized features ----
    for lag in (1, 2, 3, 5, 10):
        out[f"ret_lag{lag}"] = out["ret_1"].shift(lag)
    out["mom_10"] = c.pct_change(10)
    out["mom_20"] = c.pct_change(20)
    out["ema_gap"] = (out["ema_fast"] - out["ema_slow"]) / c
    out["dist_high20"] = (c - out["high"].rolling(20).max()) / c
    out["dist_low20"] = (c - out["low"].rolling(20).min()) / c

    # ---- উন্নত ইন্ডিকেটর (অনেক বেশি signal) ----
    stoch_k, stoch_d = stochastic(out, 14, 3)
    out["stoch_k"] = stoch_k
    out["stoch_d"] = stoch_d
    out["adx"] = adx(out, 14)
    out["cci"] = cci(out, 20)
    out["williams_r"] = williams_r(out, 14)
    out["mfi"] = mfi(out, 14)
    out["vwap_dist"] = vwap_dist(out, 20)
    out["roc_10"] = roc(c, 10)
    out["obv"] = obv(out)
    out["obv_chg"] = out["obv"].pct_change(10).replace([np.inf, -np.inf], 0).fillna(0)
    # normalized variants (ML-এর জন্য 0-কেন্দ্রিক)
    out["stoch_norm"] = (out["stoch_k"] - 50) / 50
    out["cci_norm"] = (out["cci"] / 200).clip(-1, 1)
    out["wr_norm"] = (out["williams_r"] + 50) / 50
    out["mfi_norm"] = (out["mfi"] - 50) / 50
    out["adx_norm"] = (out["adx"] / 50).clip(0, 2)

    return out


def feature_columns() -> list[str]:
    """ML model যে কলামগুলো input হিসেবে ব্যবহার করবে।"""
    return [
        "rsi", "macd_hist", "bb_pctb", "bb_width", "vol_20",
        "ret_lag1", "ret_lag2", "ret_lag3", "ret_lag5", "ret_lag10",
        "mom_10", "mom_20", "ema_gap", "dist_high20", "dist_low20",
        # উন্নত ইন্ডিকেটর
        "stoch_norm", "stoch_d", "adx_norm", "cci_norm", "wr_norm",
        "mfi_norm", "vwap_dist", "roc_10", "obv_chg",
    ]
