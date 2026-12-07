"""
Market Regime Detection
=======================
বাজার এখন কোন অবস্থায় তা চেনে: BULL / BEAR / RANGE এবং HIGH/LOW volatility।
গবেষণায় দেখা গেছে regime filter ছাড়া trend/reversion কৌশল ভেঙে পড়ে
(arxiv 2601.19504)। তাই আমরা শুধু "অনুকূল" regime-এ trade করি।
"""
import numpy as np
import pandas as pd
from settings import CONFIG


def detect(df: pd.DataFrame) -> pd.DataFrame:
    r = CONFIG.regime
    out = df.copy()
    roll_ret = out["close"].pct_change().rolling(r.lookback).mean()

    # trend regime
    out["regime_trend"] = np.where(roll_ret > r.trend_threshold, 1,
                                   np.where(roll_ret < -r.trend_threshold, -1, 0))

    # volatility regime (rolling vol-এর historical percentile)
    vol = out["close"].pct_change().rolling(r.lookback).std()
    vol_thresh = vol.expanding(min_periods=r.lookback).quantile(r.vol_high_pct)
    out["regime_highvol"] = (vol > vol_thresh).astype(int)
    return out
