"""
📊 Multi-Timeframe (MTF) Confirmation
=====================================
গবেষণা-প্রমাণিত: ছোট timeframe-এর signal বড় timeframe-এর trend-এর সাথে
মিললে success rate অনেক বাড়ে (XAUUSD mastery guide, 2026)। যেমন M15-এ
BUY signal, কিন্তু H4 trend down => trade বাদ (counter-trend ঝুঁকি)।

কীভাবে কাজ করে:
  - বর্তমান (trade) timeframe-এর প্রতিটা bar-এ একটা higher-TF trend বের করি
  - higher-TF = EMA(fast) vs EMA(slow) দিয়ে +1(up)/-1(down)/0(flat)
  - higher-TF data: resample (একই candle থেকে) বা MT5/feed থেকে আলাদা TF

এখানে আমরা বর্তমান bar থেকে rolling EMA দিয়ে "ধীর প্রবণতা" বের করি — এটা
backtest ও live দুটোতেই vectorized ও leak-free ভাবে কাজ করে।
"""
import numpy as np
import pandas as pd
from settings import CONFIG


def htf_trend(df: pd.DataFrame, mult: int = 16) -> pd.Series:
    """
    higher-timeframe trend আনুমান: বর্তমান TF-এর EMA-কে `mult` গুণ লম্বা
    period দিয়ে হিসাব করি (যেমন M15×16 ≈ H4 অনুভূতি)।
    ফেরত: +1 (up), -1 (down), 0 (flat) প্রতিটা সারিতে।
    """
    a = CONFIG.alpha
    fast = df["close"].ewm(span=a.ema_fast * mult, adjust=False).mean()
    slow = df["close"].ewm(span=a.ema_slow * mult, adjust=False).mean()
    gap = (fast - slow) / df["close"]
    flat_band = 0.0005          # 0.05% এর কম পার্থক্য = flat
    trend = np.where(gap > flat_band, 1, np.where(gap < -flat_band, -1, 0))
    return pd.Series(trend, index=df.index)


def apply_mtf_filter(df_sig: pd.DataFrame) -> pd.DataFrame:
    """
    df_sig: alpha-generate করা DataFrame (signal কলাম সহ)।
    higher-TF trend-এর বিপরীত signal HOLD করে দেয় (যদি filter চালু থাকে)।
    """
    if not CONFIG.mtf.enabled:
        return df_sig
    out = df_sig.copy()

    # আসল higher-TF data চেষ্টা করি (use_real_htf), না পেলে resample-আনুমান
    trend = None
    if CONFIG.mtf.use_real_htf:
        try:
            from data.mtf_feed import htf_trend_series
            trend = htf_trend_series(out, CONFIG.data.symbol,
                                     CONFIG.mtf.htf_timeframe)
        except Exception:
            trend = None
    out["htf_trend"] = trend if trend is not None else \
        htf_trend(out, CONFIG.mtf.htf_multiplier)

    # bull HTF-এ SELL বাদ; bear HTF-এ BUY বাদ
    block_buy = (out["signal"] == "BUY") & (out["htf_trend"] < 0)
    block_sell = (out["signal"] == "SELL") & (out["htf_trend"] > 0)

    if CONFIG.mtf.strict:
        # strict: flat HTF-এও counter trade বাদ (শুধু trend-aligned trade)
        block_buy |= (out["signal"] == "BUY") & (out["htf_trend"] <= 0)
        block_sell |= (out["signal"] == "SELL") & (out["htf_trend"] >= 0)

    out.loc[block_buy | block_sell, "signal"] = "HOLD"
    return out
