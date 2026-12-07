"""
👻 Shadow Learning — "বেশি বেশি trade করে নিজে শেখা", কিন্তু নিরাপদে
=====================================================================
সমস্যা: আসল (demo) account-এ বেশি trade = বেশি খরচ ও ঝুঁকি, আর অল্প trade থেকে
"শেখা" মানে প্রায়ই noise মুখস্থ করা (পুরোনো ML/RL bot ঠিক এটাই করেছিল)।

সমাধান: bot প্রতিটা নতুন বন্ধ bar-এ **সব strategy variant (১২টা) × সব symbol**
একসাথে **virtual** ভাবে trade করে। কোনো order যায় না, তাই:
  - দিনে অনেক trade-এর data জমে (account-এর ঝুঁকি শূন্য)
  - account size / min lot-এর বাধা নেই — ফল R-এ মাপা হয়
    (1R = entry-র সময়ের SL দূরত্ব; +2R মানে ঝুঁকির দ্বিগুণ লাভ)
  - খরচ (spread + slippage) প্রতিটা trade থেকে বাদ দেওয়া হয়

কোন variant আসলে কাজ করছে তা learning/learn.py পরিসংখ্যান দিয়ে বিচার করে,
এবং শুধু কঠোর পরীক্ষায় পাস করলে আসল demo trading-এ "promote" করে।

নিয়ম backtest/v2.py-এর সাথে হুবহু এক: bar i-এর close-এ সিদ্ধান্ত, bar i+1-এর
open-এ fill, bar চলাকালীন stop (gap হলে open দামে), ATR trailing stop।
"""
from __future__ import annotations

import csv
import json
import os

import numpy as np
import pandas as pd

from instruments import offline_spec
from strategy.trend import PARAM_GRID, StrategyParams, compute_signals

HERE = os.path.dirname(os.path.abspath(__file__))
TRADES_CSV = os.path.join(HERE, "shadow_trades.csv")
STATE_JSON = os.path.join(HERE, "shadow_state.json")
FIELDS = ["symbol", "config", "dir", "entry_time", "exit_time", "entry", "exit",
          "risk_dist", "r_gross", "r_cost", "r_net", "why", "source"]


class ShadowLearner:
    def __init__(self, grid=PARAM_GRID, trades_csv=TRADES_CSV, state_json=STATE_JSON,
                 max_trades_per_day: int = 3, source: str = "forward"):
        self.grid = tuple(grid)
        self.trades_csv = trades_csv
        self.state_json = state_json
        self.max_per_day = max_trades_per_day
        self.source = source
        self.state = self._load()

    # ---------- persistence ----------
    def _load(self) -> dict:
        try:
            with open(self.state_json, encoding="utf-8") as f:
                return json.load(f)
        except Exception:
            return {"last_time": {}, "sleeves": {}}

    def save(self):
        os.makedirs(os.path.dirname(self.state_json), exist_ok=True)
        tmp = self.state_json + ".tmp"
        with open(tmp, "w", encoding="utf-8") as f:
            json.dump(self.state, f)
        os.replace(tmp, self.state_json)

    def _log_trade(self, row: dict):
        os.makedirs(os.path.dirname(self.trades_csv), exist_ok=True)
        new = not os.path.exists(self.trades_csv)
        with open(self.trades_csv, "a", newline="", encoding="utf-8") as f:
            w = csv.DictWriter(f, fieldnames=FIELDS)
            if new:
                w.writeheader()
            w.writerow(row)

    # ---------- core ----------
    def update(self, symbol: str, df: pd.DataFrame) -> int:
        """
        df: বন্ধ bar-গুলো (time/open/high/low/close)। আগের বার যেখানে থেমেছিল তার
        পর থেকে প্রতিটা নতুন bar ক্রমানুসারে প্রক্রিয়া করে। return: নতুন বন্ধ trade।
        """
        if df is None or len(df) < 50:
            return 0
        spec = offline_spec(symbol)
        times = pd.to_datetime(df["time"], utc=True)
        last = self.state["last_time"].get(symbol)
        if last is None:
            # প্রথমবার: শুধু শেষ bar থেকে শুরু (অতীত "replay" করে নিজেকে ঠকাই না)
            self.state["last_time"][symbol] = str(times.iloc[-1])
            return 0
        last_t = pd.Timestamp(last)
        if last_t.tzinfo is None:
            last_t = last_t.tz_localize("UTC")
        new_idx = np.where((times > last_t).to_numpy())[0]
        if len(new_idx) == 0:
            return 0
        o = df["open"].to_numpy(float); h = df["high"].to_numpy(float)
        l = df["low"].to_numpy(float); c = df["close"].to_numpy(float)
        # খরচ price এককে: spread + দুই দিকের slippage + commission (lot প্রতি → unit প্রতি)
        cost_px = spec.spread + 2 * spec.slippage + \
            2 * spec.commission_per_lot_side / max(spec.contract_size, 1e-9) * \
            (1.0 if spec.quote_ccy == "USD" else float(df["close"].iloc[-1]))
        closed = 0
        for p in self.grid:
            sig = compute_signals(df, p, spec.session_hours_utc)
            a = sig["atr"].to_numpy(float)
            le = sig["long_entry"].to_numpy(); se = sig["short_entry"].to_numpy()
            lx = sig["long_exit"].to_numpy(); sx = sig["short_exit"].to_numpy()
            key = f"{symbol}|{p.label()}"
            sl = self.state["sleeves"].setdefault(key, {"pos": 0, "pending": None,
                                                       "day": "", "day_n": 0})
            for i in new_idx:
                t = str(times.iloc[i])
                day = t[:10]
                if sl["day"] != day:
                    sl["day"], sl["day_n"] = day, 0
                # 1) আগের bar-এর সিদ্ধান্ত এই bar-এর open-এ
                pend = sl.get("pending")
                if pend == "close" and sl["pos"]:
                    closed += self._close(sl, symbol, p, t, o[i], cost_px, "signal")
                elif isinstance(pend, list) and not sl["pos"]:
                    d, dist = pend
                    sl.update(pos=d, entry=float(o[i]), stop=float(o[i] - d * dist),
                              risk=float(dist), entry_time=t)
                    sl["day_n"] += 1
                sl["pending"] = None
                # 2) bar চলাকালীন stop
                if sl["pos"] == 1 and l[i] <= sl["stop"]:
                    closed += self._close(sl, symbol, p, t, min(o[i], sl["stop"]), cost_px, "stop")
                elif sl["pos"] == -1 and h[i] >= sl["stop"]:
                    closed += self._close(sl, symbol, p, t, max(o[i], sl["stop"]), cost_px, "stop")
                # 3) close-এ পরের সিদ্ধান্ত
                if not np.isfinite(a[i]) or a[i] <= 0:
                    continue
                if sl["pos"] == 1:
                    sl["stop"] = max(sl["stop"], float(c[i] - p.stop_atr * a[i]))
                    if lx[i] or se[i]:
                        sl["pending"] = "close"
                elif sl["pos"] == -1:
                    sl["stop"] = min(sl["stop"], float(c[i] + p.stop_atr * a[i]))
                    if sx[i] or le[i]:
                        sl["pending"] = "close"
                elif sl["day_n"] < self.max_per_day:
                    if le[i]:
                        sl["pending"] = [1, float(p.stop_atr * a[i])]
                    elif se[i]:
                        sl["pending"] = [-1, float(p.stop_atr * a[i])]
        self.state["last_time"][symbol] = str(times.iloc[new_idx[-1]])
        return closed

    def _close(self, sl, symbol, p: StrategyParams, t, px, cost_px, why) -> int:
        d, entry, risk = sl["pos"], sl["entry"], sl["risk"]
        r_gross = d * (px - entry) / risk if risk > 0 else 0.0
        r_cost = cost_px / risk if risk > 0 else 0.0
        self._log_trade({"symbol": symbol, "config": p.label(), "dir": d,
                         "entry_time": sl.get("entry_time", ""), "exit_time": t,
                         "entry": round(entry, 6), "exit": round(float(px), 6),
                         "risk_dist": round(risk, 6), "r_gross": round(r_gross, 4),
                         "r_cost": round(r_cost, 4), "r_net": round(r_gross - r_cost, 4),
                         "why": why, "source": self.source})
        sl["pos"] = 0
        return 1


def backfill(symbol: str, df: pd.DataFrame, learner: ShadowLearner, warmup: int = 400) -> int:
    """
    ঐতিহাসিক CSV দিয়ে pipeline পরীক্ষা (source="backfill")। এগুলো forward data নয় —
    learn.py promotion-এর সিদ্ধান্তে ডিফল্টভাবে এগুলো গোনে না।
    """
    learner.state["last_time"][symbol] = str(pd.to_datetime(df["time"], utc=True).iloc[warmup - 1])
    n = 0
    step = 96
    for end in range(warmup + step, len(df) + step, step):
        n += learner.update(symbol, df.iloc[:min(end, len(df))])
    return n
