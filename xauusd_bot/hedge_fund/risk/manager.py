"""
Risk Model
==========
হেজ ফান্ডের প্রাণভোমরা। কাজ:
  - প্রতি ট্রেডে কত ঝুঁকি (% of equity) তা বাঁধা
  - drawdown বাড়লে position ছোট করা (de-risking ladder)
  - daily loss limit ও max drawdown stop — সীমা ছাড়ালে সব বন্ধ
  - একসাথে সর্বোচ্চ কয়টা trade

সব সিদ্ধান্ত একটা পরিষ্কার dataclass-এ ফেরত দেয়।
"""
from dataclasses import dataclass
from settings import CONFIG


@dataclass
class RiskDecision:
    allow_trade: bool
    size_multiplier: float   # de-risking factor (1.0 = full, 0 = none)
    reason: str


class RiskManager:
    def __init__(self, starting_equity: float):
        self.start_equity = starting_equity
        self.peak_equity = starting_equity
        self.day_start_equity = starting_equity
        self.halted = False

    def update_equity(self, equity: float):
        self.peak_equity = max(self.peak_equity, equity)

    def start_new_day(self, equity: float):
        self.day_start_equity = equity

    def current_drawdown(self, equity: float) -> float:
        if self.peak_equity <= 0:
            return 0.0
        return (self.peak_equity - equity) / self.peak_equity

    def daily_loss(self, equity: float) -> float:
        if self.day_start_equity <= 0:
            return 0.0
        return (self.day_start_equity - equity) / self.day_start_equity

    def _auto_roll_day(self, equity: float):
        """আগে start_new_day কখনো ডাকা হতো না => daily loss limit কাজই করত না।"""
        from datetime import datetime, timezone
        today = datetime.now(timezone.utc).date()
        if getattr(self, "_day", None) != today:
            self._day = today
            self.start_new_day(equity)

    def evaluate(self, equity: float, open_trades: int, auto_day: bool = True) -> RiskDecision:
        r = CONFIG.risk
        if auto_day:
            self._auto_roll_day(equity)

        # --- হার্ড স্টপ: max drawdown ---
        dd = self.current_drawdown(equity)
        if dd >= r.max_drawdown_stop:
            self.halted = True
            return RiskDecision(False, 0.0,
                f"🛑 Max drawdown ({dd:.1%}) ছাড়িয়েছে — সব বন্ধ।")

        # --- হার্ড স্টপ: daily loss ---
        dl = self.daily_loss(equity)
        if dl >= r.daily_loss_limit:
            return RiskDecision(False, 0.0,
                f"🛑 দৈনিক লস লিমিট ({dl:.1%}) — আজকের মতো বন্ধ।")

        # --- open trade সীমা ---
        if open_trades >= r.max_open_trades:
            return RiskDecision(False, 0.0,
                f"ইতিমধ্যে {open_trades} trade খোলা (সীমা {r.max_open_trades})।")

        # --- drawdown-based de-risking ladder (FinAgent paper) ---
        size_mult = 1.0
        for level, mult in r.derisk_levels:
            if dd >= level:
                size_mult = mult
        return RiskDecision(True, size_mult,
            f"OK | dd={dd:.1%} dailyloss={dl:.1%} size×{size_mult}")
