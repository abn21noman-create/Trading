"""
⏱️ Multi-Timeframe Real Data Feed
=================================
এক timeframe-কে resample করার বদলে **আসল আলাদা timeframe** আনে (যেমন M15
trade-TF + H1/H4 confirm-TF) — MT5 থেকে সবচেয়ে নির্ভুল, নাহলে yfinance।

higher-TF trend বের করে trade-TF-এর প্রতিটা সারিতে align করে (merge_asof),
যাতে backtest ও live দুটোতেই leak-free ভাবে ব্যবহার করা যায়।
"""
import time as _time
import pandas as pd
from settings import CONFIG
from utils.logger import get_logger

log = get_logger("mtf-feed")

# fetch cache (backtest/optimizer-এ বারবার fetch এড়াতে)
_tf_cache = {}
_CACHE_SEC = 1800


def _fetch_tf(symbol: str, timeframe: str, bars: int = 3000):
    """একটা নির্দিষ্ট timeframe-এর আসল data (MT5 -> yfinance), cache সহ।"""
    key = (symbol, timeframe)
    hit = _tf_cache.get(key)
    if hit is not None and (_time.time() - hit[0] < _CACHE_SEC):
        return hit[1]
    df = _fetch_tf_raw(symbol, timeframe, bars)
    _tf_cache[key] = (_time.time(), df)
    return df


def _fetch_tf_raw(symbol: str, timeframe: str, bars: int = 3000):
    # MT5
    try:
        import MetaTrader5 as mt5
        tf_map = {"M1": mt5.TIMEFRAME_M1, "M5": mt5.TIMEFRAME_M5,
                  "M15": mt5.TIMEFRAME_M15, "M30": mt5.TIMEFRAME_M30,
                  "H1": mt5.TIMEFRAME_H1, "H4": mt5.TIMEFRAME_H4,
                  "D1": mt5.TIMEFRAME_D1}
        if mt5.initialize(**({"path": CONFIG.mt5.path} if CONFIG.mt5.path else {})):
            mt5.symbol_select(symbol, True)
            rates = mt5.copy_rates_from_pos(symbol, tf_map.get(timeframe,
                                            mt5.TIMEFRAME_H1), 0, bars)
            if rates is not None and len(rates) > 0:
                df = pd.DataFrame(rates)
                df["time"] = pd.to_datetime(df["time"], unit="s", utc=True)
                return df[["time", "open", "high", "low", "close"]]
    except Exception:
        pass
    # yfinance
    try:
        import yfinance as yf
        ymap = {"M15": ("60d", "15m"), "M30": ("60d", "30m"),
                "H1": ("180d", "60m"), "H4": ("730d", "60m"),
                "D1": ("max", "1d")}
        period, interval = ymap.get(timeframe, ("180d", "60m"))
        tk = "GC=F"
        for s, t in CONFIG.data.yf_map:
            if s == symbol:
                tk = t
                break
        raw = yf.download(tk, period=period, interval=interval,
                          progress=False, auto_adjust=True)
        if raw is not None and len(raw) > 0:
            raw = raw.reset_index()
            raw.columns = [c[0] if isinstance(c, tuple) else c for c in raw.columns]
            raw.columns = [str(c).lower() for c in raw.columns]
            tcol = "datetime" if "datetime" in raw.columns else raw.columns[0]
            df = pd.DataFrame({
                "time": pd.to_datetime(raw[tcol], utc=True),
                "open": raw["open"], "high": raw["high"],
                "low": raw["low"], "close": raw["close"]})
            return df.dropna().reset_index(drop=True)
    except Exception as e:
        log.warning(f"{timeframe} আনতে ব্যর্থ: {e}")
    return None


def htf_trend_series(base_df: pd.DataFrame, symbol: str,
                     htf: str = "H4") -> pd.Series:
    """
    base_df (trade-TF)-এর প্রতিটা সারির জন্য higher-TF (htf) trend
    (+1/-1/0) align করে দেয়। আসল htf data না পেলে None।
    """
    htf_df = _fetch_tf(symbol, htf)
    if htf_df is None or len(htf_df) < 60:
        return None
    a = CONFIG.alpha
    htf_df = htf_df.sort_values("time").reset_index(drop=True)
    fast = htf_df["close"].ewm(span=a.ema_fast, adjust=False).mean()
    slow = htf_df["close"].ewm(span=a.ema_slow, adjust=False).mean()
    gap = (fast - slow) / htf_df["close"]
    htf_df["trend"] = (gap > 0.0005).astype(int) - (gap < -0.0005).astype(int)

    base = base_df[["time"]].copy()
    base["time"] = pd.to_datetime(base["time"], utc=True)
    merged = pd.merge_asof(base.sort_values("time"),
                           htf_df[["time", "trend"]].sort_values("time"),
                           on="time", direction="backward")
    log.info(f"⏱️ MTF: {htf} trend align হলো ({len(htf_df)} {htf} bars)।")
    return merged["trend"].fillna(0).astype(int).values
