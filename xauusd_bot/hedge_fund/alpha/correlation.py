"""
🔗 Intermarket Correlation Filter
=================================
গবেষণা (XAUUSD mastery 2026): gold আর US Dollar Index (DXY)-এর মধ্যে
শক্তিশালী **বিপরীত** সম্পর্ক। DXY উঠলে gold সাধারণত পড়ে, ও উল্টোটা।

এই filter: DXY-এর সাম্প্রতিক প্রবণতা দেখে gold trade নিশ্চিত করে—
  - DXY পড়ছে (gold-এর জন্য bullish) => BUY অনুকূল, SELL সতর্ক
  - DXY উঠছে (gold-এর জন্য bearish) => SELL অনুকূল, BUY সতর্ক
সম্পর্ক দুর্বল হলে (|corr| কম) filter নিরপেক্ষ থাকে।

DXY data: yfinance "DX-Y.NYB" (বা futures "DX=F")। না পেলে filter skip।
"""
import numpy as np
import pandas as pd
from settings import CONFIG
from utils.logger import get_logger

log = get_logger("corr")

_cache = {"dxy": None, "ts": 0}


def _get_dxy(n_bars: int):
    """DXY-এর সাম্প্রতিক close আনে (yfinance), হালকা cache সহ।"""
    import time as _t
    if _cache["dxy"] is not None and (_t.time() - _cache["ts"] < 1800):
        return _cache["dxy"]
    try:
        import yfinance as yf
    except ImportError:
        return None
    for ticker in ("DX-Y.NYB", "DX=F"):
        try:
            interval = "1d"
            raw = yf.download(ticker, period="1y", interval=interval,
                              progress=False, auto_adjust=True)
            if raw is not None and len(raw) > 20:
                raw = raw.reset_index()
                raw.columns = [c[0] if isinstance(c, tuple) else c for c in raw.columns]
                raw.columns = [str(c).lower() for c in raw.columns]
                s = pd.Series(raw["close"].values)
                _cache["dxy"] = s
                _cache["ts"] = _t.time()
                log.info(f"🔗 DXY ({ticker}) লোড: {len(s)} bars")
                return s
        except Exception:
            continue
    return None


def correlation_bias(gold_close: pd.Series) -> tuple[float, float]:
    """
    ফেরত: (bias, corr)
      bias: +ve => gold BUY অনুকূল, -ve => SELL অনুকূল, 0 => নিরপেক্ষ
      corr: gold ও DXY রিটার্নের সাম্প্রতিক correlation
    """
    if not CONFIG.corr.enabled:
        return 0.0, 0.0
    dxy = _get_dxy(len(gold_close))
    if dxy is None or len(dxy) < 30:
        return 0.0, 0.0

    # দৈনিক স্কেলে মেলাতে gold-কেও daily resample-ধাঁচে শেষ N নিই
    g = pd.Series(gold_close.values[-len(dxy):]) if len(gold_close) >= len(dxy) \
        else pd.Series(gold_close.values)
    m = min(len(g), len(dxy))
    g = g.iloc[-m:].reset_index(drop=True)
    d = dxy.iloc[-m:].reset_index(drop=True)
    gr = g.pct_change().dropna()
    dr = d.pct_change().dropna()
    k = min(len(gr), len(dr))
    if k < 20:
        return 0.0, 0.0
    corr = float(np.corrcoef(gr.iloc[-k:], dr.iloc[-k:])[0, 1])

    # DXY-এর সাম্প্রতিক প্রবণতা (শেষ 10 bar)
    dxy_trend = float(d.iloc[-1] - d.iloc[-10]) / d.iloc[-10]

    # সম্পর্ক যথেষ্ট শক্তিশালী (সাধারণত নেতিবাচক) হলেই কাজ করি
    if abs(corr) < CONFIG.corr.min_abs_corr:
        return 0.0, corr
    # DXY পড়লে (dxy_trend<0) gold bullish => bias +ve
    bias = -np.sign(dxy_trend) * min(1.0, abs(dxy_trend) * 50)
    return float(bias), corr


def correlation_ok(signal: str, gold_close: pd.Series) -> tuple[bool, str]:
    """signal DXY-implied bias-এর সাথে চরম বিরোধী হলে trade বাদ।"""
    if not CONFIG.corr.enabled:
        return True, ""
    bias, corr = correlation_bias(gold_close)
    if bias == 0:
        return True, ""
    th = CONFIG.corr.block_threshold
    if signal == "BUY" and bias < -th:
        return False, f"🔗 DXY উঠছে (corr={corr:.2f}) — BUY বাদ"
    if signal == "SELL" and bias > th:
        return False, f"🔗 DXY পড়ছে (corr={corr:.2f}) — SELL বাদ"
    return True, ""
