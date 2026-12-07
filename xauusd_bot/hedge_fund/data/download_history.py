"""
📈 বহু-বছরের আসল Gold Data ডাউনলোডার
====================================
model ভালো শেখার জন্য যত বেশি (ও বৈচিত্র্যময়) ইতিহাস তত ভালো — বিভিন্ন
market regime (bull/bear/crisis) দেখলে strategy শক্তিশালী হয়।

উৎস (যত পারে তত আনে, একসাথে জোড়া দেয়):
  1. MT5            -> আপনার broker, সর্বোচ্চ bar (intraday, সবচেয়ে নির্ভুল)
  2. Stooq          -> বহু বছরের Gold (XAUUSD) দৈনিক/ঘণ্টা, ফ্রি, key লাগে না
  3. yfinance       -> GC=F দৈনিক (বহু বছর) + সাম্প্রতিক intraday

ফলাফল data/XAUUSD_history.csv-তে সেভ হয়; 
সেট করলে backtest/optimize অনেক বেশি data পায়।

চালাতে:  python data/download_history.py
         python data/download_history.py D1     (timeframe override)
"""
import os
import sys
import io
import urllib.request
from datetime import datetime, timezone

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
import pandas as pd
from settings import CONFIG
from utils.logger import get_logger

log = get_logger("hist-dl")

OUT = os.path.join(os.path.dirname(os.path.abspath(__file__)), "XAUUSD_history.csv")


def _norm(df):
    """কলাম পরিষ্কার করে standard format-এ আনে।"""
    df.columns = [str(c).lower() for c in df.columns]
    need = {"open", "high", "low", "close"}
    if not need.issubset(df.columns):
        return None
    if "time" not in df.columns:
        for c in ("date", "datetime", "timestamp"):
            if c in df.columns:
                df = df.rename(columns={c: "time"})
                break
    if "time" not in df.columns:
        return None
    if "volume" not in df.columns:
        df["volume"] = 0
    df["time"] = pd.to_datetime(df["time"], utc=True, errors="coerce")
    df = df.dropna(subset=["time", "open", "high", "low", "close"])
    return df[["time", "open", "high", "low", "close", "volume"]]


# ----------------------------------------------------------------------
#  1) MT5
# ----------------------------------------------------------------------
def from_mt5(bars=100000):
    try:
        import MetaTrader5 as mt5
    except ImportError:
        return None
    tf_map = {"M1": mt5.TIMEFRAME_M1, "M5": mt5.TIMEFRAME_M5,
              "M15": mt5.TIMEFRAME_M15, "M30": mt5.TIMEFRAME_M30,
              "H1": mt5.TIMEFRAME_H1, "H4": mt5.TIMEFRAME_H4, "D1": mt5.TIMEFRAME_D1}
    if not mt5.initialize(**({"path": CONFIG.mt5.path} if CONFIG.mt5.path else {})):
        return None
    mt5.symbol_select(CONFIG.data.symbol, True)
    tf = tf_map.get(CONFIG.data.timeframe, mt5.TIMEFRAME_H1)
    rates = mt5.copy_rates_from_pos(CONFIG.data.symbol, tf, 0, bars)
    mt5.shutdown()
    if rates is None or len(rates) == 0:
        return None
    df = pd.DataFrame(rates)
    df["time"] = pd.to_datetime(df["time"], unit="s", utc=True)
    df = df.rename(columns={"tick_volume": "volume"})
    log.info(f"MT5: {len(df)} bars")
    return _norm(df)


# ----------------------------------------------------------------------
#  2) Stooq (ফ্রি, বহু বছর, key লাগে না)
# ----------------------------------------------------------------------
def from_stooq(timeframe):
    """
    Stooq XAUUSD: দৈনিক বহু বছর (d) বা ঘণ্টা (h)।
    intraday হলে hourly, নাহলে daily।
    """
    interval = "h" if timeframe in ("M1", "M5", "M15", "M30", "H1", "H4") else "d"
    url = f"https://stooq.com/q/d/l/?s=xauusd&i={interval}"
    try:
        req = urllib.request.Request(url, headers={"User-Agent": "Mozilla/5.0"})
        with urllib.request.urlopen(req, timeout=20) as r:
            raw = r.read().decode("utf-8", "ignore")
        if "Date" not in raw and "date" not in raw.lower():
            return None
        df = pd.read_csv(io.StringIO(raw))
        df = _norm(df)
        if df is not None and len(df) > 50:
            log.info(f"Stooq ({interval}): {len(df)} bars")
            return df
    except Exception as e:
        log.warning(f"Stooq ব্যর্থ: {e}")
    return None


# ----------------------------------------------------------------------
#  3) yfinance (daily বহু বছর + recent intraday)
# ----------------------------------------------------------------------
def from_yfinance(timeframe):
    try:
        import yfinance as yf
    except ImportError:
        return None
    frames = []
    # বহু বছরের daily
    try:
        d = yf.download("GC=F", period="max", interval="1d",
                        progress=False, auto_adjust=True)
        if d is not None and len(d) > 0:
            d = d.reset_index()
            d.columns = [c[0] if isinstance(c, tuple) else c for c in d.columns]
            frames.append(_norm(d))
            log.info(f"yfinance daily: {len(d)} bars")
    except Exception as e:
        log.warning(f"yfinance daily ব্যর্থ: {e}")
    # সাম্প্রতিক intraday (যদি timeframe intraday হয়)
    if timeframe in ("M15", "M30", "H1"):
        try:
            iv = {"M15": "15m", "M30": "30m", "H1": "60m"}[timeframe]
            d2 = yf.download("GC=F", period="60d", interval=iv,
                             progress=False, auto_adjust=True)
            if d2 is not None and len(d2) > 0:
                d2 = d2.reset_index()
                d2.columns = [c[0] if isinstance(c, tuple) else c for c in d2.columns]
                frames.append(_norm(d2))
                log.info(f"yfinance {iv}: {len(d2)} bars")
        except Exception:
            pass
    frames = [f for f in frames if f is not None]
    if not frames:
        return None
    return pd.concat(frames, ignore_index=True)


def main():
    timeframe = sys.argv[1] if len(sys.argv) > 1 else CONFIG.data.timeframe
    intraday = timeframe in ("M1", "M5", "M15", "M30", "H1", "H4")
    log.info(f"📈 বহু-বছরের Gold data ডাউনলোড | timeframe={timeframe} "
             f"({'intraday' if intraday else 'daily'})")

    parts = []

    # 1) MT5 — সবচেয়ে ভালো (years of intraday থাকে)
    try:
        df = from_mt5()
        if df is not None and len(df) > 0:
            parts.append(df)
    except Exception as e:
        log.warning(f"MT5 skip: {e}")

    # 2) Stooq — intraday হলে hourly, daily হলে daily (consistent)
    try:
        df = from_stooq(timeframe)
        if df is not None and len(df) > 0:
            parts.append(df)
    except Exception as e:
        log.warning(f"Stooq skip: {e}")

    # 3) yfinance — ⚠️ timeframe-consistent রাখি (daily আর intraday মেশাই না)
    try:
        import yfinance as yf
        if intraday:
            # শুধু recent intraday (daily মেশালে indicator ভেঙে যায়)
            iv = {"M15": "15m", "M30": "30m", "H1": "60m",
                  "M5": "5m", "M1": "1m", "H4": "60m"}.get(timeframe, "60m")
            d = yf.download("GC=F", period="60d", interval=iv,
                            progress=False, auto_adjust=True)
            src_label = f"yfinance {iv}"
        else:
            d = yf.download("GC=F", period="max", interval="1d",
                            progress=False, auto_adjust=True)
            src_label = "yfinance daily(max)"
        if d is not None and len(d) > 0:
            d = d.reset_index()
            d.columns = [c[0] if isinstance(c, tuple) else c for c in d.columns]
            nd = _norm(d)
            if nd is not None:
                parts.append(nd)
                log.info(f"{src_label}: {len(nd)} bars")
    except ImportError:
        pass
    except Exception as e:
        log.warning(f"yfinance skip: {e}")

    if not parts:
        log.error("কোনো উৎস থেকে data পাওয়া গেল না (internet/MT5 দেখুন)।")
        return

    # সব জোড়া দিয়ে, duplicate সময় বাদ, sort
    alldf = pd.concat(parts, ignore_index=True)
    alldf = alldf.drop_duplicates(subset=["time"]).sort_values("time")
    alldf = alldf.reset_index(drop=True)

    alldf.to_csv(OUT, index=False)
    span = f"{alldf['time'].iloc[0].date()} → {alldf['time'].iloc[-1].date()}"
    years = (alldf['time'].iloc[-1] - alldf['time'].iloc[0]).days / 365.25
    log.info(f"✅ সেভ: {OUT} | {len(alldf)} bars | {span} (≈{years:.1f} বছর)")
    if intraday and len(alldf) < 8000:
        log.warning("⚠️ intraday history সীমিত (ফ্রি উৎসে ~60 দিন)। বেশি intraday "
                    "history পেতে MT5 ব্যবহার করুন (years of M15 থাকে), অথবা "
                    "timeframe H1/D1 দিন: python data/download_history.py D1")
    log.info("👉 ফাইলটা feed.py নিজে থেকেই ব্যবহার করবে (backtest-এ)।")


if __name__ == "__main__":
    main()
