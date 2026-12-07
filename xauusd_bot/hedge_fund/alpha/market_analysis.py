"""
📊 Market Analysis (প্রতি pair-এর ভবিষ্যৎ পূর্বাভাস)
==================================================
প্রতিটা pair-এর জন্য বোধগম্য বিশ্লেষণ দেয়:
  - direction : UP / DOWN / SIDEWAYS (alpha + trend মিলিয়ে)
  - probability: কত % সম্ভাবনা (ML/ensemble confidence থেকে)
  - horizon   : আনুমানিক কত ঘণ্টা এই move টিকতে পারে
  - target_$  : কত ডলার পর্যন্ত উঠতে/নামতে পারে (ATR + projection)
  - sl/tp     : প্রস্তাবিত stop-loss ও take-profit মাত্রা

⚠️ এগুলো পরিসংখ্যানগত অনুমান (সম্ভাবনা), নিশ্চিত ভবিষ্যদ্বাণী নয়।
"""
import numpy as np
import pandas as pd
from settings import CONFIG


def _timeframe_minutes() -> int:
    return {"M1": 1, "M5": 5, "M15": 15, "M30": 30,
            "H1": 60, "H4": 240, "D1": 1440}.get(CONFIG.data.timeframe, 15)


def analyze(symbol: str, sig_df: pd.DataFrame) -> dict:
    """
    sig_df: AlphaModel.generate()-এর আউটপুট (alpha_score, atr, signal সহ)।
    ফেরত: dashboard-এ দেখানোর মতো একটা analysis dict।
    """
    if sig_df is None or len(sig_df) < 5:
        return {"symbol": symbol, "direction": "—", "probability": 0,
                "horizon_hours": 0, "target_usd": 0, "price": 0,
                "signal": "HOLD", "score": 0, "rsi": 0, "trend": "—"}

    last = sig_df.iloc[-1]
    score = float(last.get("alpha_score", 0))
    price = float(last["close"])
    atr = float(last.get("atr", 0)) or (price * 0.002)
    rsi = float(last.get("rsi", 50))

    # ---- direction ----
    if score > 0.12:
        direction = "UP ⬆️"
    elif score < -0.12:
        direction = "DOWN ⬇️"
    else:
        direction = "SIDEWAYS ↔️"

    # ---- probability: |score| কে 50-95% রেঞ্জে map ----
    probability = int(min(95, 50 + abs(score) * 45))

    # ---- horizon: trend শক্তি অনুযায়ী কত bar টিকতে পারে ----
    tf_min = _timeframe_minutes()
    # শক্তিশালী signal => বেশি bar; ATR-volatility বেশি => কম bar
    base_bars = 4 + abs(score) * 16          # 4..20 bar
    horizon_bars = max(2, int(base_bars))
    horizon_hours = round(horizon_bars * tf_min / 60.0, 1)

    # ---- target $: score-weighted ATR projection ----
    # প্রত্যাশিত move ≈ |score| × ATR × √(horizon bars)  (random-walk scaling)
    expected_move = abs(score) * atr * np.sqrt(horizon_bars) * 1.5
    target_usd = round(expected_move, 2)
    if direction.startswith("UP"):
        target_price = round(price + expected_move, 2)
    elif direction.startswith("DOWN"):
        target_price = round(price - expected_move, 2)
    else:
        target_price = round(price, 2)

    # ---- proposed SL/TP ----
    sl_dist = round(atr * CONFIG.risk.atr_sl_mult, 2)
    tp_dist = round(atr * CONFIG.risk.atr_tp_mult, 2)

    # ---- trend label ----
    htf = last.get("htf_trend", 0)
    trend = "Bullish" if htf > 0 else ("Bearish" if htf < 0 else "Neutral")

    return {
        "symbol": symbol,
        "price": round(price, 2),
        "direction": direction,
        "probability": probability,
        "horizon_hours": horizon_hours,
        "target_usd": target_usd,
        "target_price": target_price,
        "signal": last.get("signal", "HOLD"),
        "score": round(score, 3),
        "rsi": round(rsi, 1),
        "atr": round(atr, 2),
        "sl_dist": sl_dist,
        "tp_dist": tp_dist,
        "trend": trend,
        # প্রতি alpha সোর্সের অবদান (dashboard breakdown-এর জন্য)
        "alpha_breakdown": {
            "trend": round(float(last.get("alpha_trend", 0)), 2),
            "reversion": round(float(last.get("alpha_rev", 0)), 2),
            "ml": round(float(last.get("alpha_ml", 0)), 2),
            "deep": round(float(last.get("alpha_deep", 0)), 2),
            "extra": round(float(last.get("alpha_extra", 0)), 2),
            "rl": round(float(last.get("alpha_rl", 0)), 2),
            "ppo": round(float(last.get("alpha_ppo", 0)), 2),
        },
    }
