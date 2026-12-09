"""
পেপার-ট্রেড বুক — ভার্চুয়াল টাকা, ফিক্সড স্টেক (মার্টিংগেল নেই), দৈনিক সীমা, CSV journal।

সময়ের নিয়ম (binary_lab-এর সাথে হুবহু এক):
  সিগন্যাল ক্যান্ডেলের শুরু = T  → এন্ট্রি দাম = (T + 1) ক্যান্ডেলের open
                                   (সিগন্যাল দেখার পরের প্রথম দাম — বাস্তবসম্মত; binary_lab --entry next_open)
  এক্সপায়ারি E মিনিট           → রেজাল্ট দাম = (T + E) ক্যান্ডেলের close
"""
import csv
import math
import os
from dataclasses import asdict, dataclass, field
from typing import List, Optional

import pandas as pd

from .payoff import breakeven

FIELDS = ["symbol", "direction", "candle_time", "entry", "expiry_min", "payout", "stake",
          "status", "exit", "pnl", "resolved_at"]


@dataclass
class PaperTrade:
    symbol: str
    direction: str
    candle_time: pd.Timestamp
    entry: Optional[float]
    expiry_min: int
    payout: float
    stake: float
    status: str = "OPEN"          # OPEN / WIN / LOSS / DRAW / VOID
    exit: Optional[float] = None
    pnl: float = 0.0
    resolved_at: Optional[pd.Timestamp] = None


@dataclass
class Limits:
    stake: float = 1.0                 # প্রতি ট্রেডে ফিক্সড (ব্যালান্সের ≤1% রাখো)
    max_trades_per_day: int = 20
    max_daily_loss: float = 5.0        # এত টাকা হারালে আজ বন্ধ
    max_consec_losses: int = 4         # পরপর এতগুলো হারলে আজ বন্ধ (মার্টিংগেলের উল্টো!)


@dataclass
class PaperBook:
    balance: float = 100.0
    limits: Limits = field(default_factory=Limits)
    journal_path: Optional[str] = None
    trades: List[PaperTrade] = field(default_factory=list)

    # ------------------------------------------------------------ guards
    def _today(self, now: pd.Timestamp):
        d = now.normalize()
        return [t for t in self.trades if pd.Timestamp(t.candle_time).normalize() == d]

    def can_trade(self, now: pd.Timestamp, symbol: str):
        today = self._today(now)
        if any(t.status == "OPEN" and t.symbol == symbol for t in self.trades):
            return False, "এই symbol-এ একটা ট্রেড চলছে"
        if len(today) >= self.limits.max_trades_per_day:
            return False, "দৈনিক ট্রেড-সীমা শেষ"
        if -sum(t.pnl for t in today) >= self.limits.max_daily_loss:
            return False, "দৈনিক লস-সীমা ছুঁয়েছে — আজ বন্ধ"
        streak = 0
        for t in reversed([t for t in today if t.status in ("WIN", "LOSS")]):
            if t.status == "LOSS":
                streak += 1
            else:
                break
        if streak >= self.limits.max_consec_losses:
            return False, f"পরপর {streak}টা লস — আজ বন্ধ (মার্টিংগেল করবে না!)"
        if self.balance < self.limits.stake:
            return False, "ব্যালান্স কম"
        return True, ""

    # ------------------------------------------------------------ actions
    def open(self, sig, now: pd.Timestamp) -> Optional[PaperTrade]:
        ok, why = self.can_trade(now, sig.symbol)
        if not ok:
            return None
        # entry=None: পরের ক্যান্ডেলের open এলে resolve() বসাবে
        t = PaperTrade(sig.symbol, sig.direction, pd.Timestamp(sig.candle_time), None,
                       sig.expiry_min, float(sig.payout), self.limits.stake)
        self.trades.append(t)
        return t

    def resolve(self, symbol: str, candles: pd.DataFrame, now: pd.Timestamp) -> List[PaperTrade]:
        done = []
        if candles is None or len(candles) == 0:
            return done
        by_time = dict(zip(candles["time"], candles["close"]))
        open_by_time = dict(zip(candles["time"], candles["open"]))
        for t in self.trades:
            if t.status != "OPEN" or t.symbol != symbol:
                continue
            if t.entry is None:
                nxt = t.candle_time + pd.Timedelta(minutes=1)
                if nxt in open_by_time:
                    t.entry = float(open_by_time[nxt])
            exp_t = t.candle_time + pd.Timedelta(minutes=t.expiry_min)
            if t.entry is not None and exp_t in by_time:
                px = float(by_time[exp_t])
                move = px - t.entry
                if move == 0:
                    t.status, t.pnl = "DRAW", 0.0
                elif (move > 0) == (t.direction == "CALL"):
                    t.status, t.pnl = "WIN", t.stake * t.payout
                else:
                    t.status, t.pnl = "LOSS", -t.stake
                t.exit, t.resolved_at = px, now
            elif now > exp_t + pd.Timedelta(minutes=6):
                t.status, t.resolved_at = "VOID", now      # ডাটা-গ্যাপ: গোনা হবে না
            else:
                continue
            self.balance += t.pnl
            done.append(t)
            self._log(t)
        return done

    def _log(self, t: PaperTrade):
        if not self.journal_path:
            return
        new = not os.path.exists(self.journal_path)
        with open(self.journal_path, "a", newline="", encoding="utf-8") as f:
            w = csv.DictWriter(f, fieldnames=FIELDS)
            if new:
                w.writeheader()
            w.writerow({k: v for k, v in asdict(t).items() if k in FIELDS})

    # ------------------------------------------------------------ stats
    def stats(self) -> dict:
        res = [t for t in self.trades if t.status in ("WIN", "LOSS")]
        n = len(res)
        w = sum(t.status == "WIN" for t in res)
        out = dict(n=n, wins=w, draws=sum(t.status == "DRAW" for t in self.trades),
                   pnl=round(sum(t.pnl for t in self.trades), 2), balance=round(self.balance, 2))
        if n:
            p = w / n
            avg_be = sum(breakeven(t.payout) for t in res) / n
            # Wilson 95% interval
            z = 1.96
            den = 1 + z * z / n
            c = (p + z * z / (2 * n)) / den
            h = z * math.sqrt(p * (1 - p) / n + z * z / (4 * n * n)) / den
            out.update(winrate=round(p, 4), breakeven=round(avg_be, 4),
                       wilson_lo=round(c - h, 4), wilson_hi=round(c + h, 4),
                       verdict=("প্রমাণিত লাভজনক" if c - h > avg_be else
                                "প্রমাণিত লোকসান" if c + h < avg_be else
                                "এখনো অনিশ্চিত — আরো ট্রেড লাগবে"))
        return out
