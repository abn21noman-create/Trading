"""Unit tests for the Independent Risk Engine safety invariants."""

import time

from app.models import RiskLimits, RiskLimitsUpdate, TradeIntent
from app.risk_engine import RiskEngine


def _buy_intent(fraction: float = 0.20) -> TradeIntent:
    return TradeIntent(
        strategy_id="sma_crossover",
        action="BUY",
        target_fraction=fraction,
        confidence=0.8,
        reason_bn="টেস্ট BUY",
    )


def _sell_intent() -> TradeIntent:
    return TradeIntent(
        strategy_id="sma_crossover",
        action="SELL",
        target_fraction=1.0,
        confidence=0.8,
        reason_bn="টেস্ট SELL",
    )


def test_live_mode_is_hard_blocked():
    risk = RiskEngine(initial_equity=10000.0)
    decision = risk.evaluate_intent(
        intent=_buy_intent(),
        cash=10000.0,
        position_qty=0.0,
        current_price=100.0,
        equity=10000.0,
        trading_mode="live",
    )
    assert decision.approved is False
    assert decision.reason_code == "LIVE_MODE_LOCKED"


def test_leverage_cannot_be_enabled():
    risk = RiskEngine(initial_equity=10000.0, limits=RiskLimits(leverage_allowed=True, max_leverage=5.0))
    # Constructor must force leverage OFF
    assert risk.limits.leverage_allowed is False
    assert risk.limits.max_leverage == 1.0

    ok1, _ = risk.update_limits(RiskLimitsUpdate(leverage_allowed=True))
    assert ok1 is False
    ok2, _ = risk.update_limits(RiskLimitsUpdate(max_leverage=2.0))
    assert ok2 is False
    assert risk.limits.leverage_allowed is False
    assert risk.limits.max_leverage == 1.0


def test_short_selling_blocked_without_position():
    risk = RiskEngine(initial_equity=10000.0)
    decision = risk.evaluate_intent(
        intent=_sell_intent(),
        cash=10000.0,
        position_qty=0.0,
        current_price=100.0,
        equity=10000.0,
    )
    assert decision.approved is False
    assert decision.reason_code == "SHORT_SELLING_BLOCKED"


def test_position_limit_caps_oversized_buy():
    risk = RiskEngine(initial_equity=10000.0, limits=RiskLimits(max_position_pct=20.0))
    # Agent asks for 80% of equity, RiskEngine must cap strictly at 20% ($2,000 -> 20 units @ $100)
    decision = risk.evaluate_intent(
        intent=_buy_intent(fraction=0.80),
        cash=10000.0,
        position_qty=0.0,
        current_price=100.0,
        equity=10000.0,
    )
    assert decision.approved is True
    assert decision.capped is True
    assert decision.approved_qty <= 20.0001


def test_no_margin_borrowing_when_cash_low():
    risk = RiskEngine(initial_equity=10000.0, limits=RiskLimits(max_position_pct=50.0))
    decision = risk.evaluate_intent(
        intent=_buy_intent(fraction=0.40),
        cash=5.0,
        position_qty=0.0,
        current_price=100.0,
        equity=10000.0,
    )
    assert decision.approved is False
    assert decision.reason_code == "NO_LEVERAGE_CASH_LIMIT"


def test_daily_loss_limit_triggers_auto_stop():
    risk = RiskEngine(initial_equity=10000.0, limits=RiskLimits(daily_loss_limit_pct=3.0, max_drawdown_limit_pct=10.0))
    now = time.time()
    healthy, code, _ = risk.check_health(equity=9650.0, last_tick_epoch=now, now_epoch=now)
    assert healthy is False
    assert code == "AUTO_STOP_DAILY_LOSS"
    assert risk.auto_stopped is True


def test_max_drawdown_triggers_kill_switch():
    risk = RiskEngine(initial_equity=10000.0, limits=RiskLimits(daily_loss_limit_pct=15.0, max_drawdown_limit_pct=8.0))
    now = time.time()
    # Peak rises to 12000, then drops to 10900 (~9.17% drawdown)
    risk.compute_drawdown_pct(12000.0)
    healthy, code, _ = risk.check_health(equity=10900.0, last_tick_epoch=now, now_epoch=now)
    assert healthy is False
    assert code == "KILL_SWITCH_MAX_DRAWDOWN"


def test_stale_data_triggers_auto_stop():
    risk = RiskEngine(initial_equity=10000.0, limits=RiskLimits(max_data_stale_seconds=20))
    now = time.time()
    healthy, code, _ = risk.check_health(equity=10000.0, last_tick_epoch=now - 45.0, now_epoch=now)
    assert healthy is False
    assert code == "AUTO_STOP_STALE_DATA"


def test_consecutive_api_errors_trigger_auto_stop():
    risk = RiskEngine(initial_equity=10000.0, limits=RiskLimits(max_consecutive_errors=3))
    tripped1, _ = risk.record_api_error()
    tripped2, _ = risk.record_api_error()
    tripped3, _ = risk.record_api_error()
    assert tripped1 is False
    assert tripped2 is False
    assert tripped3 is True
    assert risk.halt_code == "AUTO_STOP_API_ERROR"


def test_emergency_stop_blocks_orders_until_manual_clear():
    risk = RiskEngine(initial_equity=10000.0)
    risk.trigger_emergency_stop("জরুরি পরীক্ষা")
    decision = risk.evaluate_intent(
        intent=_buy_intent(),
        cash=10000.0,
        position_qty=0.0,
        current_price=100.0,
        equity=10000.0,
    )
    assert decision.approved is False
    assert decision.reason_code == "MANUAL_EMERGENCY_STOP"

    risk.clear_halt()
    decision2 = risk.evaluate_intent(
        intent=_buy_intent(),
        cash=10000.0,
        position_qty=0.0,
        current_price=100.0,
        equity=10000.0,
    )
    assert decision2.approved is True
