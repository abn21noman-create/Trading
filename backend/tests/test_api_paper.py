"""End-to-end FastAPI integration tests for Paper-Only controls, Risk Engine & Audit Logs."""

from fastapi.testclient import TestClient

from app.config import Settings
from app.database import PaperDatabase
from app.main import create_app


def _make_client() -> TestClient:
    db = PaperDatabase(":memory:")
    cfg = Settings(database_path=":memory:", initial_capital=10000.0)
    app = create_app(app_settings=cfg, db=db, enable_background_loop=False)
    return TestClient(app)


def test_health_and_live_mode_hard_blocked():
    with _make_client() as client:
        h = client.get("/api/health")
        assert h.status_code == 200
        body = h.json()
        assert body["trading_mode"] == "paper"
        assert body["live_mode_locked"] is True

        # Attempting live mode MUST return HTTP 403 and log a SAFETY_BLOCK audit entry
        live_res = client.post("/api/system/mode", json={"mode": "live"})
        assert live_res.status_code == 403
        assert live_res.json()["error_code"] == "LIVE_MODE_HARD_LOCKED"

        logs = client.get("/api/audit-logs?category=SAFETY_BLOCK").json()
        assert any(e["event_code"] == "LIVE_MODE_BLOCKED" for e in logs)


def test_unverified_rl_agent_blocked_until_walk_forward():
    with _make_client() as client:
        # Before walk-forward, switching to RL sandbox must be rejected
        res = client.post("/api/paper/config", json={"strategy_id": "rl_sandbox"})
        assert res.status_code == 400

        logs = client.get("/api/audit-logs?category=SAFETY_BLOCK").json()
        assert any(e["event_code"] == "RL_PROMOTION_GATE_BLOCKED" for e in logs)


def test_paper_stepping_fault_drills_and_manual_reset():
    with _make_client() as client:
        # Step paper engine several ticks cleanly
        for _ in range(5):
            r = client.post("/api/paper/step")
            assert r.status_code == 200
        snap = client.get("/api/dashboard").json()
        assert snap["tick_count"] == 5
        assert snap["trading_mode"] == "paper"

        # Leverage update must be rejected
        lev = client.post("/api/risk/limits", json={"leverage_allowed": True, "max_leverage": 3.0})
        assert lev.status_code == 400

        # Stale data fault drill must trigger auto-stop -> HALTED
        stale = client.post("/api/risk/simulate-fault", json={"fault_type": "stale_data"})
        assert stale.status_code == 200
        assert stale.json()["worker_status"] == "HALTED"
        assert stale.json()["risk"]["halt_code"] == "AUTO_STOP_STALE_DATA"

        # Trying to start while halted must fail with 409
        blocked_start = client.post("/api/paper/start")
        assert blocked_start.status_code == 409

        # Operator manually clears halt -> can start again
        cleared = client.post("/api/risk/reset-halt", json={"operator_note": "পর্যালোচনা সম্পন্ন"})
        assert cleared.status_code == 200
        assert cleared.json()["worker_status"] == "PAUSED"

        # API error fault drill must also trigger auto-stop
        api_err = client.post("/api/risk/simulate-fault", json={"fault_type": "api_error"})
        assert api_err.status_code == 200
        assert api_err.json()["worker_status"] == "HALTED"
        assert api_err.json()["risk"]["halt_code"] == "AUTO_STOP_API_ERROR"

        # Emergency stop works and paper reset preserves immutable audit log
        estop = client.post("/api/risk/emergency-stop", json={"reason_bn": "টেস্ট স্টপ", "flatten_position": True})
        assert estop.status_code == 200
        assert estop.json()["risk"]["emergency_stop_active"] is True

        audit_before_reset = len(client.get("/api/audit-logs?limit=200").json())
        reset = client.post("/api/paper/reset")
        assert reset.status_code == 200
        assert reset.json()["equity"] == 10000.0
        assert reset.json()["tick_count"] == 0
        audit_after_reset = len(client.get("/api/audit-logs?limit=200").json())
        assert audit_after_reset > audit_before_reset


def test_backtest_and_walk_forward_endpoints():
    with _make_client() as client:
        bt = client.post(
            "/api/backtest/run",
            json={
                "symbol": "SIM-IDX",
                "strategy_id": "sma_crossover",
                "initial_capital": 10000.0,
                "fee_bps": 10.0,
                "slippage_bps": 5.0,
            },
        )
        assert bt.status_code == 200
        assert bt.json()["bars_tested"] > 100

        wf = client.post(
            "/api/walk-forward/run",
            json={
                "symbol": "SIM-IDX",
                "strategy_id": "rl_sandbox",
                "n_folds": 4,
                "rl_episodes": 15,
            },
        )
        assert wf.status_code == 200
        assert len(wf.json()["folds"]) == 4

        vals = client.get("/api/validations").json()
        assert len(vals) == 2


def test_supabase_sync_disabled_by_default_and_never_leaks_secrets():
    cfg = Settings(
        database_path=":memory:",
        supabase_url="https://example.supabase.co",
        supabase_service_role_key="super-secret-do-not-leak",
    )
    app = create_app(app_settings=cfg, db=PaperDatabase(":memory:"), enable_background_loop=False)
    with TestClient(app) as client:
        h = client.get("/api/health").text
        d = client.get("/api/dashboard").text
        assert "super-secret-do-not-leak" not in h
        assert "super-secret-do-not-leak" not in d
        assert client.get("/api/health").json()["supabase_sync_enabled"] is False

