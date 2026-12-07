"""
Data Layer  --  ১০০% LIVE / REAL DATA (কোনো synthetic/mock নেই)
=============================================================
হেজ ফান্ডে এটাই "lifeline"। অগ্রাধিকার ক্রম (সব আসল data):

  1) MT5 (date-range)  -> আপনার Exness broker, বছরের পর বছর accurate data
                          (XAUUSDm-এ ৬০ লাখ+ bar পর্যন্ত, কোনো key লাগে না)
  2) MT5 (pos)         -> সাম্প্রতিক N bar (দ্রুত)
  3) cached real CSV   -> আগে download করা আসল data
  4) yfinance          -> ফ্রি আসল Gold (GC=F), internet থাকলে

❗ কোনো synthetic/mock নেই। আসল data না পেলে পরিষ্কার error দেয় ও কী করতে
   হবে বলে দেয়। সব function পরিষ্কার DataFrame দেয়:
   [time, open, high, low, close, volume]
"""
import os
import time as _time
from datetime import datetime, timedelta, timezone
import pandas as pd

from settings import CONFIG
from utils.logger import get_logger

log = get_logger("data")

_HERE = os.path.dirname(os.path.abspath(__file__))
_REAL_CACHE = os.path.join(_HERE, "XAUUSD_real.csv")
_HISTORY = os.path.join(_HERE, "XAUUSD_history.csv")
_CACHE_MAX_AGE_SEC = 3600

_YF_INTERVAL = {"M1": "1m", "M5": "5m", "M15": "15m", "M30": "30m",
                "H1": "60m", "H4": "60m", "D1": "1d"}


def _mt5_tf(mt5):
    return {"M1": mt5.TIMEFRAME_M1, "M5": mt5.TIMEFRAME_M5,
            "M15": mt5.TIMEFRAME_M15, "M30": mt5.TIMEFRAME_M30,
            "H1": mt5.TIMEFRAME_H1, "H4": mt5.TIMEFRAME_H4,
            "D1": mt5.TIMEFRAME_D1}.get(CONFIG.data.timeframe, mt5.TIMEFRAME_M15)


def _mt5_init(mt5):
    kwargs = {}
    if CONFIG.mt5.path:
        kwargs["path"] = CONFIG.mt5.path
    if not mt5.initialize(**kwargs):
        return False
    if CONFIG.mt5.login and CONFIG.mt5.password and CONFIG.mt5.server:
        mt5.login(CONFIG.mt5.login, password=CONFIG.mt5.password,
                  server=CONFIG.mt5.server)
    mt5.symbol_select(CONFIG.data.symbol, True)
    return True


def _from_mt5_range(years: int = 10) -> pd.DataFrame | None:
    """MT5 থেকে বহু বছরের accurate data (date-range) — training-এর জন্য সেরা।"""
    try:
        import MetaTrader5 as mt5
    except ImportError:
        return None
    if not _mt5_init(mt5):
        log.warning(f"MT5 initialize ব্যর্থ: {mt5.last_error()}")
        return None
    utc_to = datetime.now(timezone.utc)
    utc_from = utc_to - timedelta(days=365 * years)
    rates = mt5.copy_rates_range(CONFIG.data.symbol, _mt5_tf(mt5),
                                 utc_from, utc_to)
    if rates is None or len(rates) == 0:
        # date-range না পেলে pos দিয়ে চেষ্টা
        rates = mt5.copy_rates_from_pos(CONFIG.data.symbol, _mt5_tf(mt5), 0,
                                        CONFIG.data.history_bars)
    if rates is None or len(rates) == 0:
        log.warning("MT5 থেকে candle পাওয়া যায়নি।")
        return None
    df = pd.DataFrame(rates)
    df["time"] = pd.to_datetime(df["time"], unit="s", utc=True)
    df = df.rename(columns={"tick_volume": "volume"})
    log.info(f"✅ MT5 (LIVE আসল) {CONFIG.data.symbol}: {len(df)} bars "
             f"({df['time'].iloc[0].date()} → {df['time'].iloc[-1].date()})")
    return df[["time", "open", "high", "low", "close", "volume"]]


def _from_mt5_recent() -> pd.DataFrame | None:
    """সাম্প্রতিক N bar (live loop-এ দ্রুত আপডেটের জন্য)।"""
    try:
        import MetaTrader5 as mt5
    except ImportError:
        return None
    if not _mt5_init(mt5):
        return None
    rates = mt5.copy_rates_from_pos(CONFIG.data.symbol, _mt5_tf(mt5), 0,
                                    CONFIG.data.history_bars)
    if rates is None or len(rates) == 0:
        return None
    df = pd.DataFrame(rates)
    df["time"] = pd.to_datetime(df["time"], unit="s", utc=True)
    df = df.rename(columns={"tick_volume": "volume"})
    return df[["time", "open", "high", "low", "close", "volume"]]


def _from_csv(path: str, label: str = "CSV") -> pd.DataFrame | None:
    if not path or not os.path.exists(path):
        return None
    try:
        df = pd.read_csv(path)
    except Exception:
        return None
    df.columns = [c.lower() for c in df.columns]
    if "time" in df.columns:
        df["time"] = pd.to_datetime(df["time"], utc=True, errors="coerce")
    if not {"open", "high", "low", "close"}.issubset(df.columns):
        return None
    if "volume" not in df.columns:
        df["volume"] = 0
    df = df.dropna(subset=["open", "high", "low", "close"])
    log.info(f"✅ {label}: {len(df)} bars ({os.path.basename(path)})")
    return df[["time", "open", "high", "low", "close", "volume"]]


def _from_yfinance() -> pd.DataFrame | None:
    try:
        import yfinance as yf
    except ImportError:
        return None
    interval = _YF_INTERVAL.get(CONFIG.data.timeframe, "15m")
    period = "60d" if interval.endswith("m") else "max"
    try:
        log.info(f"🌐 yfinance থেকে আসল Gold (GC=F, {interval}) নামছে...")
        raw = yf.download("GC=F", period=period, interval=interval,
                          progress=False, auto_adjust=True)
    except Exception as e:
        log.warning(f"yfinance ব্যর্থ: {e}")
        return None
    if raw is None or len(raw) == 0:
        return None
    raw = raw.reset_index()
    raw.columns = [c[0] if isinstance(c, tuple) else c for c in raw.columns]
    raw.columns = [str(c).lower() for c in raw.columns]
    tcol = "datetime" if "datetime" in raw.columns else raw.columns[0]
    df = pd.DataFrame({
        "time": pd.to_datetime(raw[tcol], utc=True),
        "open": raw["open"], "high": raw["high"], "low": raw["low"],
        "close": raw["close"], "volume": raw.get("volume", 0),
    }).dropna().reset_index(drop=True)
    if len(df) == 0:
        return None
    try:
        df.to_csv(_REAL_CACHE, index=False)
    except Exception:
        pass
    log.info(f"✅ yfinance (LIVE আসল): {len(df)} bars | cache সেভ।")
    return df


def _fresh_cache() -> pd.DataFrame | None:
    if not os.path.exists(_REAL_CACHE):
        return None
    age = _time.time() - os.path.getmtime(_REAL_CACHE)
    if age <= _CACHE_MAX_AGE_SEC:
        return _from_csv(_REAL_CACHE, label="cached real (fresh)")
    return None


_NO_DATA_MSG = (
    "❌ কোনো আসল (live) data পাওয়া যায়নি!\n"
    "   এই সিস্টেম শুধু আসল data-তে চলে (কোনো নকল data নেই)।\n"
    "   সমাধান (যেকোনো একটা):\n"
    "   1) MT5 terminal খুলে Exness Demo-তে login করুন (সবচেয়ে ভালো)\n"
    "   2) অথবা: pip install yfinance  (internet দিয়ে ফ্রি Gold data)\n"
    "   তারপর আবার চালান।"
)


def get_bars(for_backtest: bool = False, **_) -> pd.DataFrame:
    """
    ১০০% live/real data। ক্রম:
      backtest: MT5(years) -> history CSV -> yfinance -> fresh cache
      live:     MT5(recent) -> fresh cache -> yfinance -> history CSV
    আসল data না পেলে RuntimeError (পরিষ্কার নির্দেশনাসহ)।
    """
    df = None
    if for_backtest:
        df = _from_mt5_range(CONFIG.data.history_years)
        if df is None:
            df = _from_csv(_HISTORY, label="history CSV")
        if df is None:
            df = _from_yfinance()
        if df is None:
            df = _fresh_cache()
    else:
        df = _from_mt5_recent()
        if df is None:
            df = _fresh_cache()
        if df is None:
            df = _from_yfinance()
        if df is None:
            df = _from_csv(_HISTORY, label="history CSV")

    if df is None:
        raise RuntimeError(_NO_DATA_MSG)
    return df.reset_index(drop=True)


def _yf_ticker_for(symbol: str) -> str | None:
    for s, t in CONFIG.data.yf_map:
        if s == symbol:
            return t
    return None


def get_bars_for_symbol(symbol: str, **_) -> pd.DataFrame:
    """নির্দিষ্ট symbol-এর আসল data (multi-symbol mode)। MT5 -> cache -> yfinance।"""
    # MT5
    try:
        import MetaTrader5 as mt5
        if _mt5_init(mt5):
            mt5.symbol_select(symbol, True)
            rates = mt5.copy_rates_from_pos(symbol, _mt5_tf(mt5), 0,
                                            CONFIG.data.history_bars)
            if rates is not None and len(rates) > 0:
                df = pd.DataFrame(rates)
                df["time"] = pd.to_datetime(df["time"], unit="s", utc=True)
                df = df.rename(columns={"tick_volume": "volume"})
                log.info(f"✅ MT5 (LIVE) {symbol}: {len(df)} bars")
                return df[["time", "open", "high", "low", "close", "volume"]]
    except ImportError:
        pass
    except Exception:
        pass

    # cache
    cache = os.path.join(_HERE, f"{symbol}_real.csv")
    if os.path.exists(cache) and (_time.time() - os.path.getmtime(cache)) <= _CACHE_MAX_AGE_SEC:
        df = _from_csv(cache, label=f"cached {symbol}")
        if df is not None:
            return df

    # yfinance
    ticker = _yf_ticker_for(symbol)
    if ticker:
        try:
            import yfinance as yf
            interval = _YF_INTERVAL.get(CONFIG.data.timeframe, "15m")
            period = "60d" if interval.endswith("m") else "max"
            raw = yf.download(ticker, period=period, interval=interval,
                              progress=False, auto_adjust=True)
            if raw is not None and len(raw) > 0:
                raw = raw.reset_index()
                raw.columns = [c[0] if isinstance(c, tuple) else c for c in raw.columns]
                raw.columns = [str(c).lower() for c in raw.columns]
                tcol = "datetime" if "datetime" in raw.columns else raw.columns[0]
                df = pd.DataFrame({
                    "time": pd.to_datetime(raw[tcol], utc=True),
                    "open": raw["open"], "high": raw["high"], "low": raw["low"],
                    "close": raw["close"], "volume": raw.get("volume", 0),
                }).dropna().reset_index(drop=True)
                if len(df) > 0:
                    df.to_csv(cache, index=False)
                    log.info(f"✅ yfinance {symbol}: {len(df)} bars | cache।")
                    return df
        except Exception as e:
            log.warning(f"{symbol} yfinance ব্যর্থ: {e}")

    if os.path.exists(cache):
        df = _from_csv(cache, label=f"old cached {symbol}")
        if df is not None:
            return df
    raise RuntimeError(f"{symbol}: " + _NO_DATA_MSG)


def data_source_status() -> str:
    bits = []
    try:
        import MetaTrader5  # noqa
        bits.append("MT5 library: আছে")
    except ImportError:
        bits.append("MT5: নেই")
    try:
        import yfinance  # noqa
        bits.append("yfinance: আছে")
    except ImportError:
        bits.append("yfinance: নেই")
    bits.append(f"cache: {'আছে' if os.path.exists(_REAL_CACHE) else 'নেই'}")
    bits.append(f"history: {'আছে' if os.path.exists(_HISTORY) else 'নেই'}")
    return " | ".join(bits)
