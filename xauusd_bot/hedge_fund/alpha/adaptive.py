"""
🧠 Adaptive Auto-Weight (online performance-based)
==================================================
প্রতিটা alpha সোর্স (trend, ml, rl, ppo...) সাম্প্রতিক সময়ে কতটা সঠিক ছিল
তা মেপে, ভালো-পারফর্মকারী সোর্সকে বেশি ওজন দেয় — fixed ওজনের বদলে।

পদ্ধতি (leak-free): প্রতিটা সোর্সের signal ও পরের bar-এর আসল direction
মিলিয়ে rolling "hit-rate" বের করি। hit-rate > 0.5 হলে সেই সোর্স নির্ভরযোগ্য
=> বেশি ওজন। এটা ২০২৬ হেজ ফান্ডের "dynamic ensemble" ধারণার সরল রূপ।

সুবিধা: বাজার বদলালে (regime shift) system নিজে থেকে নির্ভরযোগ্য সোর্সে ঝোঁকে।
"""
import numpy as np
import pandas as pd
from settings import CONFIG

_SRC = ["alpha_trend", "alpha_rev", "alpha_ml", "alpha_deep",
        "alpha_extra", "alpha_rl", "alpha_ppo"]


def adaptive_score(df_signals: pd.DataFrame, lookback: int = 200) -> pd.Series:
    """
    df_signals: alpha_* কলামসহ DataFrame।
    প্রতিটা সারিতে performance-weighted blended score (-1..+1) দেয়।
    leak-free: ওজন শুধু অতীত hit-rate থেকে (shift প্রয়োগ করা)।
    """
    cols = [c for c in _SRC if c in df_signals.columns]
    if not cols:
        return df_signals.get("alpha_score", pd.Series(0.0, index=df_signals.index))

    close = df_signals["close"]
    fwd_dir = np.sign(close.shift(-1) - close)        # পরের bar-এর দিক

    weights = {}
    for c in cols:
        sig_dir = np.sign(df_signals[c])
        # সঠিক ভবিষ্যদ্বাণী = 1, ভুল = 0 (look-ahead এড়াতে পরে shift)
        hit = (sig_dir == fwd_dir).astype(float)
        # rolling hit-rate, তারপর 1 bar shift (শুধু অতীত তথ্য)
        hr = hit.rolling(lookback, min_periods=30).mean().shift(1).fillna(0.5)
        # hit-rate 0.5-এর উপরে হলে ধনাত্মক ওজন (0.5 = বাদ)
        weights[c] = (hr - 0.5).clip(lower=0) * 2      # 0..1
    wdf = pd.DataFrame(weights, index=df_signals.index)
    wsum = wdf.sum(axis=1).replace(0, np.nan)

    blended = sum(df_signals[c] * wdf[c] for c in cols)
    blended = (blended / wsum).fillna(0.0)
    return np.tanh(blended * 1.5).clip(-1, 1)
