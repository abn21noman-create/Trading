"""Tests for historical backtesting (fee/slippage modeling) and Walk-Forward validation."""

from app.backtest import run_backtest
from app.market_data import load_historical_bars
from app.models import RiskLimits
from app.strategies.baseline import RSIMeanReversionStrategy, SMACrossoverStrategy
from app.walk_forward import run_walk_forward_validation


def test_backtest_fees_and_slippage_reduce_net_return():
    bars = load_historical_bars("SIM-IDX")
    zero_cost = run_backtest(
        bars=bars,
        strategy=SMACrossoverStrategy(),
        initial_capital=10000.0,
        fee_bps=0.0,
        slippage_bps=0.0,
    )
    with_cost = run_backtest(
        bars=bars,
        strategy=SMACrossoverStrategy(),
        initial_capital=10000.0,
        fee_bps=25.0,
        slippage_bps=15.0,
    )
    assert with_cost.metrics.total_trades > 0
    assert with_cost.metrics.total_fees > 0
    assert with_cost.metrics.total_slippage > 0
    assert with_cost.metrics.final_equity < zero_cost.metrics.final_equity
    assert with_cost.metrics.net_return_pct < with_cost.metrics.gross_return_pct


def test_backtest_is_deterministic_for_baseline():
    bars = load_historical_bars("SIM-GOLD")
    r1 = run_backtest(bars=bars, strategy=RSIMeanReversionStrategy(), initial_capital=10000.0)
    r2 = run_backtest(bars=bars, strategy=RSIMeanReversionStrategy(), initial_capital=10000.0)
    assert r1.metrics == r2.metrics


def test_walk_forward_validation_evaluates_oos_folds_and_rl_gate():
    bars = load_historical_bars("SIM-IDX")
    wf_res, trained_rl = run_walk_forward_validation(
        bars=bars,
        strategy_id="rl_sandbox",
        n_folds=4,
        initial_capital=10000.0,
        fee_bps=10.0,
        slippage_bps=5.0,
        risk_limits=RiskLimits(),
        rl_episodes=15,
    )
    assert len(wf_res.folds) == 4
    assert len(wf_res.gate_checks) == 4
    for fold in wf_res.folds:
        assert fold.train_bars > 0
        assert fold.test_bars > 0
    if wf_res.gate_passed:
        assert wf_res.resulting_status == "PAPER_ELIGIBLE"
        assert trained_rl is not None
        assert trained_rl.trained is True
    else:
        assert wf_res.resulting_status == "FAILED_GATE"
        assert trained_rl is None
