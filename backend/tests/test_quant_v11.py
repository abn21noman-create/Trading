"""Tests for v1.1 Quant Lab: MACD/Bollinger+ATR baselines, Custom CSV upload, Comparison & Monte Carlo."""

from fastapi.testclient import TestClient

from app.backtest import compare_baseline_strategies, run_backtest
from app.config import Settings
from app.database import PaperDatabase
from app.main import create_app
from app.market_data import CUSTOM_CSV_PATH, ensure_sample_csv, load_historical_bars
from app.monte_carlo import run_monte_carlo_stress_test
from app.strategies.baseline import BollingerReversionStrategy, MACDTrendATRStrategy


def _make_client() -> TestClient:
    db = PaperDatabase(":memory:")
    cfg = Settings(database_path=":memory:", initial_capital=10000.0)
    app = create_app(app_settings=cfg, db=db, enable_background_loop=False)
    return TestClient(app)


def test_macd_and_bollinger_baselines_run_cleanly():
    bars = load_historical_bars("SIM-IDX")
    r_macd = run_backtest(bars=bars, strategy=MACDTrendATRStrategy(), initial_capital=10000.0)
    r_bb = run_backtest(bars=bars, strategy=BollingerReversionStrategy(), initial_capital=10000.0)
    assert r_macd.metrics.total_trades > 0
    assert r_bb.metrics.total_trades > 0
    assert r_macd.metrics.final_equity > 0
    assert r_bb.metrics.final_equity > 0


def test_compare_all_four_baselines():
    bars = load_historical_bars("SIM-IDX")
    comp = compare_baseline_strategies(bars=bars, initial_capital=10000.0, fee_bps=10.0, slippage_bps=5.0)
    assert len(comp.rows) == 4
    ids = {r.strategy_id for r in comp.rows}
    assert ids == {"sma_crossover", "rsi_mean_reversion", "macd_trend", "bollinger_reversion"}


def test_monte_carlo_is_deterministic_and_orders_percentiles():
    bars = load_historical_bars("SIM-IDX")
    mc1 = run_monte_carlo_stress_test(bars=bars, strategy_id="sma_crossover", simulations=300, seed=77)
    mc2 = run_monte_carlo_stress_test(bars=bars, strategy_id="sma_crossover", simulations=300, seed=77)
    assert mc1.p5_final_equity == mc2.p5_final_equity
    assert mc1.p50_final_equity == mc2.p50_final_equity
    assert mc1.p95_final_equity == mc2.p95_final_equity
    assert mc1.p5_final_equity <= mc1.p50_final_equity <= mc1.p95_final_equity
    assert 0.0 <= mc1.prob_loss_pct <= 100.0
    assert 0.0 <= mc1.prob_kill_switch_breach_pct <= 100.0
    assert len(mc1.percentile_paths) >= 13
    assert len(mc1.return_histogram) == 8


def test_csv_upload_validation_compare_and_monte_carlo_endpoints():
    sample_text = ensure_sample_csv().read_text(encoding="utf-8")
    try:
        with _make_client() as client:
            # 1. Sample CSV download works
            dl = client.get("/api/data/sample-csv")
            assert dl.status_code == 200
            assert "timestamp,symbol,open,high,low,close,volume" in dl.text

            # 2. Invalid CSV (missing columns) rejected with HTTP 400
            bad = client.post(
                "/api/data/upload-csv",
                json={"filename": "bad.csv", "csv_text": "date,price\n2025-01-01,100\n2025-01-02,101"},
            )
            assert bad.status_code == 400

            # 3. Valid CSV upload succeeds and unlocks CUSTOM-CSV
            ok = client.post(
                "/api/data/upload-csv",
                json={"filename": "my_history.csv", "csv_text": sample_text},
            )
            assert ok.status_code == 200
            assert ok.json()["bars_loaded"] == 640
            assert ok.json()["walk_forward_ready"] is True

            # 4. Compare all 4 baselines on CUSTOM-CSV
            comp = client.post(
                "/api/backtest/compare",
                json={"symbol": "CUSTOM-CSV", "initial_capital": 10000.0, "fee_bps": 10.0, "slippage_bps": 5.0},
            )
            assert comp.status_code == 200
            assert len(comp.json()["rows"]) == 4

            # 5. Monte Carlo Stress Test on CUSTOM-CSV with MACD+ATR
            mc = client.post(
                "/api/monte-carlo/run",
                json={
                    "symbol": "CUSTOM-CSV",
                    "strategy_id": "macd_trend",
                    "initial_capital": 10000.0,
                    "fee_bps": 10.0,
                    "slippage_bps": 5.0,
                    "simulations": 250,
                },
            )
            assert mc.status_code == 200
            assert mc.json()["simulations"] == 250
            assert mc.json()["p5_return_pct"] <= mc.json()["p95_return_pct"]
    finally:
        if CUSTOM_CSV_PATH.exists():
            CUSTOM_CSV_PATH.unlink()
