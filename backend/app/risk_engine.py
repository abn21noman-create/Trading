"""Independent Risk Engine — completely isolated from trading strategies & RL agents.

Safety guarantees:
1. Strategies/RL agents NEVER call execution directly and NEVER mutate RiskLimits.
2. Live trading mode is hard-blocked in Paper-Only v1.
3. Leverage is strictly disabled (max_leverage = 1.0, no margin borrowing, no shorting).
4. Enforces position size limit, daily loss limit, max drawdown kill switch,
   stale-data auto-stop, consecutive API-error auto-stop, and manual emergency stop.
"""

from __future__ import annotations

import time
from typing import Optional

from app.config import PAPER_ONLY_BUILD
from app.models import (
    RiskCheckItem,
    RiskDecision,
    RiskLimits,
    RiskLimitsUpdate,
    RiskStatus,
    TradeIntent,
)


class RiskEngine:
    """Deterministic risk gatekeeper sitting strictly outside all trading agents."""

    def __init__(self, initial_equity: float, limits: Optional[RiskLimits] = None) -> None:
        self.limits: RiskLimits = self._sanitize_limits(limits or RiskLimits())
        self.peak_equity: float = initial_equity
        self.day_start_equity: float = initial_equity
        self.emergency_stop_active: bool = False
        self.auto_stopped: bool = False
        self.halt_code: Optional[str] = None
        self.halt_reason_bn: Optional[str] = None
        self.consecutive_errors: int = 0

    @staticmethod
    def _sanitize_limits(limits: RiskLimits) -> RiskLimits:
        """Hard-clamp leverage OFF regardless of external input."""
        return limits.model_copy(update={"leverage_allowed": False, "max_leverage": 1.0})

    def reset_equity_baseline(self, equity: float) -> None:
        self.peak_equity = equity
        self.day_start_equity = equity
        self.consecutive_errors = 0

    def update_limits(self, patch: RiskLimitsUpdate) -> tuple[bool, str]:
        """Update configurable limits while strictly refusing leverage enablement."""
        if patch.leverage_allowed is True or (patch.max_leverage is not None and patch.max_leverage > 1.0):
            return (
                False,
                "লিভারেজ কঠোরভাবে বন্ধ (সর্বোচ্চ 1.0x)। পেপার-ট্রেডিং v1-এ মার্জিন বা লিভারেজ অনুমোদিত নয়।",
            )

        data = self.limits.model_dump()
        for field_name in (
            "max_position_pct",
            "daily_loss_limit_pct",
            "max_drawdown_limit_pct",
            "max_data_stale_seconds",
            "max_consecutive_errors",
        ):
            val = getattr(patch, field_name)
            if val is not None:
                data[field_name] = val

        data["leverage_allowed"] = False
        data["max_leverage"] = 1.0
        self.limits = RiskLimits.model_validate(data)
        return True, "ঝুঁকির সীমা নিরাপদে আপডেট হয়েছে (লিভারেজ বন্ধ রাখা হয়েছে)।"

    def trigger_emergency_stop(self, reason_bn: str) -> None:
        self.emergency_stop_active = True
        self.auto_stopped = True
        self.halt_code = "MANUAL_EMERGENCY_STOP"
        self.halt_reason_bn = reason_bn

    def record_api_error(self) -> tuple[bool, Optional[str]]:
        """Track consecutive feed/API errors and trigger auto-stop once limit is reached."""
        self.consecutive_errors += 1
        if self.consecutive_errors >= self.limits.max_consecutive_errors:
            self.auto_stopped = True
            self.halt_code = "AUTO_STOP_API_ERROR"
            self.halt_reason_bn = (
                f"পরপর {self.consecutive_errors} বার API/ডেটা ত্রুটি হওয়ায় অটো-স্টপ চালু হয়েছে।"
            )
            return True, self.halt_reason_bn
        return False, None

    def record_api_success(self) -> None:
        self.consecutive_errors = 0

    def clear_halt(self) -> None:
        """Manual operator reset after reviewing risk halt."""
        self.emergency_stop_active = False
        self.auto_stopped = False
        self.halt_code = None
        self.halt_reason_bn = None
        self.consecutive_errors = 0

    def compute_drawdown_pct(self, equity: float) -> float:
        if equity > self.peak_equity:
            self.peak_equity = equity
        if self.peak_equity <= 0:
            return 0.0
        return max(0.0, (self.peak_equity - equity) / self.peak_equity * 100.0)

    def compute_daily_pnl_pct(self, equity: float) -> float:
        if self.day_start_equity <= 0:
            return 0.0
        return (equity - self.day_start_equity) / self.day_start_equity * 100.0

    def check_health(
        self,
        equity: float,
        last_tick_epoch: float,
        now_epoch: Optional[float] = None,
        check_staleness: bool = True,
    ) -> tuple[bool, Optional[str], Optional[str]]:
        """Evaluate global kill-switches and auto-stop conditions before every cycle."""
        now = now_epoch if now_epoch is not None else time.time()
        drawdown_pct = self.compute_drawdown_pct(equity)
        daily_pnl_pct = self.compute_daily_pnl_pct(equity)
        data_age = max(0.0, now - last_tick_epoch)

        if self.emergency_stop_active:
            return False, "MANUAL_EMERGENCY_STOP", self.halt_reason_bn or "জরুরি স্টপ সক্রিয় আছে।"

        if check_staleness and data_age > self.limits.max_data_stale_seconds:
            self.auto_stopped = True
            self.halt_code = "AUTO_STOP_STALE_DATA"
            self.halt_reason_bn = (
                f"মার্কেট ডেটা {data_age:.1f} সেকেন্ড পুরোনো (সীমা {self.limits.max_data_stale_seconds}s) — অটো-স্টপ সক্রিয়।"
            )
            return False, self.halt_code, self.halt_reason_bn

        if self.consecutive_errors >= self.limits.max_consecutive_errors:
            self.auto_stopped = True
            self.halt_code = "AUTO_STOP_API_ERROR"
            self.halt_reason_bn = (
                f"ধারাবাহিক API/ডেটা ত্রুটি ({self.consecutive_errors}/{self.limits.max_consecutive_errors}) — অটো-স্টপ সক্রিয়।"
            )
            return False, self.halt_code, self.halt_reason_bn

        if drawdown_pct >= self.limits.max_drawdown_limit_pct:
            self.auto_stopped = True
            self.halt_code = "KILL_SWITCH_MAX_DRAWDOWN"
            self.halt_reason_bn = (
                f"সর্বোচ্চ ড্রডাউন সীমা ({self.limits.max_drawdown_limit_pct:.1f}%) অতিক্রম করে {drawdown_pct:.2f}% হয়েছে — কিল সুইচ চালু!"
            )
            return False, self.halt_code, self.halt_reason_bn

        if daily_pnl_pct <= -self.limits.daily_loss_limit_pct:
            self.auto_stopped = True
            self.halt_code = "AUTO_STOP_DAILY_LOSS"
            self.halt_reason_bn = (
                f"দৈনিক ক্ষতি সীমা (-{self.limits.daily_loss_limit_pct:.1f}%) অতিক্রম করে {daily_pnl_pct:.2f}% হয়েছে — অটো-স্টপ চালু!"
            )
            return False, self.halt_code, self.halt_reason_bn

        if self.auto_stopped:
            return False, self.halt_code or "AUTO_STOPPED", self.halt_reason_bn or "সিস্টেম অটো-স্টপ অবস্থায় আছে।"

        return True, None, None

    def evaluate_intent(
        self,
        intent: TradeIntent,
        cash: float,
        position_qty: float,
        current_price: float,
        equity: float,
        trading_mode: str = "paper",
        fee_bps: float = 10.0,
        slippage_bps: float = 5.0,
    ) -> RiskDecision:
        """Gate and size a strategy TradeIntent. Returns approved quantity or hard rejection."""
        # 1. Hard Live-Mode Lock
        if PAPER_ONLY_BUILD and trading_mode != "paper":
            return RiskDecision(
                approved=False,
                reason_code="LIVE_MODE_LOCKED",
                reason_bn="প্রথম সংস্করণে লাইভ ট্রেডিং সম্পূর্ণ বন্ধ — শুধুমাত্র পেপার অর্ডার অনুমোদিত।",
            )

        if intent.action == "HOLD":
            return RiskDecision(
                approved=False,
                reason_code="NO_ACTION",
                reason_bn="স্ট্র্যাটেজি অপেক্ষা (HOLD) নির্দেশ দিয়েছে।",
            )

        if current_price <= 0 or equity <= 0:
            return RiskDecision(
                approved=False,
                reason_code="INVALID_PRICE_OR_EQUITY",
                reason_bn="অবৈধ মার্কেট মূল্য বা শূন্য ইকুইটি।",
            )

        # 2. Emergency stop / Auto-stop blocks all new entries
        if self.emergency_stop_active or self.auto_stopped:
            return RiskDecision(
                approved=False,
                reason_code=self.halt_code or "TRADING_HALTED",
                reason_bn=self.halt_reason_bn or "ঝুঁকি ইঞ্জিন ট্রেডিং বন্ধ রেখেছে।",
            )

        # 3. SELL validation (no short selling because leverage/margin is OFF)
        if intent.action == "SELL":
            if position_qty <= 1e-9:
                return RiskDecision(
                    approved=False,
                    reason_code="SHORT_SELLING_BLOCKED",
                    reason_bn="লিভারেজ/শর্ট-সেলিং বন্ধ থাকায় ওপেন পজিশন ছাড়া SELL ব্লক করা হয়েছে।",
                )
            sell_fraction = max(0.0, min(1.0, intent.target_fraction if intent.target_fraction > 0 else 1.0))
            qty = position_qty * sell_fraction
            return RiskDecision(
                approved=True,
                approved_qty=qty,
                capped=False,
                reason_code="SELL_APPROVED",
                reason_bn="ওপেন পজিশন ক্লোজ/কমানোর অর্ডার ঝুঁকি যাচাই পাস করেছে।",
            )

        # 4. BUY validation: enforce position limit AND strict no-leverage (cash-only) limit
        max_position_notional = equity * (self.limits.max_position_pct / 100.0)
        current_pos_notional = position_qty * current_price
        remaining_position_room = max(0.0, max_position_notional - current_pos_notional)

        if remaining_position_room < 10.0:
            return RiskDecision(
                approved=False,
                reason_code="POSITION_LIMIT_REACHED",
                reason_bn=(
                    f"পজিশন লিমিট ({self.limits.max_position_pct:.1f}% ইকুইটি) পূর্ণ হওয়ায় নতুন BUY ব্লক করা হয়েছে।"
                ),
            )

        # Cost buffer so fee + slippage never pushes cash negative (strictly 1.0x / zero leverage)
        cost_buffer = 1.0 + (fee_bps + slippage_bps) / 10000.0 + 0.001
        max_cash_notional = max(0.0, cash / cost_buffer)
        desired_notional = equity * max(0.0, min(1.0, intent.target_fraction))

        allowed_notional = min(desired_notional, remaining_position_room, max_cash_notional)
        capped = allowed_notional < desired_notional - 1e-6

        if allowed_notional < 10.0:
            return RiskDecision(
                approved=False,
                reason_code="NO_LEVERAGE_CASH_LIMIT",
                reason_bn="পর্যাপ্ত ক্যাশ নেই (লিভারেজ/মার্জিন বন্ধ থাকায় ধার করে কেনা ব্লক করা হয়েছে)।",
            )

        # Verify total exposure cannot exceed 1.0x equity (max_leverage = 1.0)
        projected_exposure = (current_pos_notional + allowed_notional) / equity
        if projected_exposure > self.limits.max_leverage + 1e-6:
            return RiskDecision(
                approved=False,
                reason_code="LEVERAGE_LIMIT_EXCEEDED",
                reason_bn="1.0x লিভারেজ সীমা অতিক্রম করায় অর্ডার বাতিল করা হয়েছে।",
            )

        qty = allowed_notional / current_price
        return RiskDecision(
            approved=True,
            approved_qty=qty,
            capped=capped,
            reason_code="BUY_CAPPED_BY_RISK" if capped else "BUY_APPROVED",
            reason_bn=(
                f"পজিশন/ক্যাশ সীমায় কমিয়ে (${allowed_notional:,.2f}) BUY অনুমোদিত হয়েছে।"
                if capped
                else "BUY অর্ডার সব ঝুঁকি যাচাই পাস করেছে।"
            ),
        )

    def build_status(
        self,
        equity: float,
        position_value: float,
        last_tick_epoch: float,
        now_epoch: Optional[float] = None,
    ) -> RiskStatus:
        now = now_epoch if now_epoch is not None else time.time()
        drawdown_pct = self.compute_drawdown_pct(equity)
        daily_pnl_pct = self.compute_daily_pnl_pct(equity)
        exposure_pct = (position_value / equity * 100.0) if equity > 0 else 0.0
        data_age = max(0.0, now - last_tick_epoch)
        trading_allowed = not (self.emergency_stop_active or self.auto_stopped)

        checks = [
            RiskCheckItem(
                id="position_limit",
                label_bn="সর্বোচ্চ পজিশন সীমা",
                status="BREACHED"
                if exposure_pct > self.limits.max_position_pct + 0.5
                else "WARN"
                if exposure_pct >= self.limits.max_position_pct * 0.85
                else "OK",
                current_value=f"{exposure_pct:.1f}%",
                limit_value=f"{self.limits.max_position_pct:.1f}%",
            ),
            RiskCheckItem(
                id="leverage_lock",
                label_bn="লিভারেজ ও শর্ট-সেলিং",
                status="LOCKED",
                current_value="বন্ধ (1.0x)",
                limit_value="সর্বোচ্চ 1.0x (হার্ড লক)",
            ),
            RiskCheckItem(
                id="daily_loss",
                label_bn="দৈনিক ক্ষতি সীমা",
                status="BREACHED"
                if daily_pnl_pct <= -self.limits.daily_loss_limit_pct
                else "WARN"
                if daily_pnl_pct <= -self.limits.daily_loss_limit_pct * 0.7
                else "OK",
                current_value=f"{daily_pnl_pct:+.2f}%",
                limit_value=f"-{self.limits.daily_loss_limit_pct:.1f}%",
            ),
            RiskCheckItem(
                id="max_drawdown",
                label_bn="ম্যাক্স ড্রডাউন কিল সুইচ",
                status="BREACHED"
                if drawdown_pct >= self.limits.max_drawdown_limit_pct
                else "WARN"
                if drawdown_pct >= self.limits.max_drawdown_limit_pct * 0.7
                else "OK",
                current_value=f"{drawdown_pct:.2f}%",
                limit_value=f"{self.limits.max_drawdown_limit_pct:.1f}%",
            ),
            RiskCheckItem(
                id="data_freshness",
                label_bn="মার্কেট ডেটা ফ্রেশনেস",
                status="BREACHED"
                if data_age > self.limits.max_data_stale_seconds
                else "WARN"
                if data_age > self.limits.max_data_stale_seconds * 0.7
                else "OK",
                current_value=f"{data_age:.1f}s",
                limit_value=f"≤ {self.limits.max_data_stale_seconds}s",
            ),
            RiskCheckItem(
                id="api_errors",
                label_bn="ধারাবাহিক API ত্রুটি",
                status="BREACHED"
                if self.consecutive_errors >= self.limits.max_consecutive_errors
                else "WARN"
                if self.consecutive_errors > 0
                else "OK",
                current_value=f"{self.consecutive_errors}",
                limit_value=f"< {self.limits.max_consecutive_errors}",
            ),
            RiskCheckItem(
                id="emergency_stop",
                label_bn="ম্যানুয়াল জরুরি স্টপ",
                status="BREACHED" if self.emergency_stop_active else "OK",
                current_value="সক্রিয় (বন্ধ)" if self.emergency_stop_active else "স্বাভাবিক",
                limit_value="যেকোনো সময় তাৎক্ষণিক বন্ধ",
            ),
        ]

        return RiskStatus(
            trading_allowed=trading_allowed,
            emergency_stop_active=self.emergency_stop_active,
            auto_stopped=self.auto_stopped,
            halt_code=self.halt_code,
            halt_reason_bn=self.halt_reason_bn,
            current_drawdown_pct=round(drawdown_pct, 3),
            daily_pnl_pct=round(daily_pnl_pct, 3),
            position_exposure_pct=round(exposure_pct, 2),
            data_age_seconds=round(data_age, 1),
            consecutive_errors=self.consecutive_errors,
            peak_equity=round(self.peak_equity, 2),
            day_start_equity=round(self.day_start_equity, 2),
            limits=self.limits,
            checks=checks,
        )
