"""FastAPI Backend Server for the Paper-Trading Control System.

All routes live under `/api/...` so the Vite frontend (dev/preview) and Vercel
deployment can reach the backend cleanly via relative URL or env-configured API URL.
"""

from __future__ import annotations

import asyncio
import logging
from contextlib import asynccontextmanager
from typing import Optional

from fastapi import FastAPI, HTTPException, Query
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import JSONResponse, PlainTextResponse

from app.audit import utc_now_iso
from app.config import PAPER_ONLY_BUILD, Settings, settings as default_settings
from app.database import PaperDatabase
from app.market_data import ensure_sample_csv
from app.models import (
    AuditLogEntry,
    BacktestRequest,
    BacktestResponse,
    CompareStrategiesRequest,
    CompareStrategiesResponse,
    CsvUploadRequest,
    CsvUploadResponse,
    DashboardSnapshot,
    EmergencyStopRequest,
    MonteCarloRequest,
    MonteCarloResponse,
    PaperConfigUpdate,
    PaperTrade,
    ResetHaltRequest,
    RiskLimitsUpdate,
    SimulateFaultRequest,
    SystemModeRequest,
    WalkForwardRequest,
    WalkForwardResponse,
)
from app.paper_engine import PaperTradingEngine

logging.basicConfig(
    level=logging.INFO,
    format="%(asctime)s | %(levelname)s | %(name)s | %(message)s",
)


def create_app(
    app_settings: Optional[Settings] = None,
    db: Optional[PaperDatabase] = None,
    enable_background_loop: bool = True,
) -> FastAPI:
    cfg = app_settings or default_settings
    engine = PaperTradingEngine(settings=cfg, db=db)

    @asynccontextmanager
    async def lifespan(app: FastAPI):
        stop_event = asyncio.Event()
        task: Optional[asyncio.Task] = None
        if enable_background_loop:
            task = asyncio.create_task(engine.background_loop(stop_event))
        try:
            yield
        finally:
            stop_event.set()
            if task is not None:
                task.cancel()
                try:
                    await task
                except asyncio.CancelledError:
                    pass
            engine.db.close()

    app = FastAPI(
        title="পেপার-ট্রেডিং কন্ট্রোল API (Paper-Only v1)",
        version="1.0.0",
        description="নিরাপদ পেপার-ট্রেডিং, ব্যাকটেস্ট, Walk-Forward যাচাইকরণ ও স্বাধীন ঝুঁকি ইঞ্জিন API।",
        lifespan=lifespan,
    )

    app.state.engine = engine

    app.add_middleware(
        CORSMiddleware,
        allow_origins=cfg.cors_origin_list(),
        allow_credentials=False,
        allow_methods=["*"],
        allow_headers=["*"],
    )

    # ---- Health & Dashboard ----
    @app.get("/api/health")
    def health() -> dict:
        return {
            "status": "ok",
            "timestamp": utc_now_iso(),
            "trading_mode": cfg.effective_mode(),
            "paper_only_build": PAPER_ONLY_BUILD,
            "live_mode_locked": True,
            "supabase_sync_enabled": engine.db.supabase_sync.enabled,
            "worker_status": "HALTED"
            if (engine.risk.emergency_stop_active or engine.risk.auto_stopped)
            else ("RUNNING" if engine.running else "PAUSED"),
            "worker_heartbeat": engine.worker_heartbeat,
        }

    @app.get("/api/dashboard", response_model=DashboardSnapshot)
    def get_dashboard() -> DashboardSnapshot:
        return engine.get_snapshot()

    # ---- Paper Simulation Controls ----
    @app.post("/api/paper/start", response_model=DashboardSnapshot)
    def start_paper() -> DashboardSnapshot:
        try:
            return engine.start()
        except ValueError as exc:
            raise HTTPException(status_code=409, detail=str(exc)) from exc

    @app.post("/api/paper/pause", response_model=DashboardSnapshot)
    def pause_paper() -> DashboardSnapshot:
        return engine.pause()

    @app.post("/api/paper/step", response_model=DashboardSnapshot)
    def step_paper() -> DashboardSnapshot:
        return engine.step_once()

    @app.post("/api/paper/reset", response_model=DashboardSnapshot)
    def reset_paper() -> DashboardSnapshot:
        return engine.reset_account()

    @app.post("/api/paper/config", response_model=DashboardSnapshot)
    def update_paper_config(body: PaperConfigUpdate) -> DashboardSnapshot:
        try:
            return engine.update_config(body)
        except ValueError as exc:
            raise HTTPException(status_code=400, detail=str(exc)) from exc

    # ---- Independent Risk Engine Endpoints ----
    @app.post("/api/risk/limits")
    def update_risk_limits(body: RiskLimitsUpdate):
        ok, msg, snapshot = engine.update_risk_limits(body)
        if not ok:
            raise HTTPException(status_code=400, detail=msg)
        return {"message_bn": msg, "snapshot": snapshot}

    @app.post("/api/risk/emergency-stop", response_model=DashboardSnapshot)
    def emergency_stop(body: EmergencyStopRequest) -> DashboardSnapshot:
        return engine.emergency_stop(
            reason_bn=body.reason_bn,
            flatten_position=body.flatten_position,
        )

    @app.post("/api/risk/reset-halt", response_model=DashboardSnapshot)
    def reset_halt(body: ResetHaltRequest) -> DashboardSnapshot:
        return engine.reset_halt(operator_note=body.operator_note)

    @app.post("/api/risk/simulate-fault", response_model=DashboardSnapshot)
    def simulate_fault(body: SimulateFaultRequest) -> DashboardSnapshot:
        return engine.simulate_fault(body.fault_type)

    # ---- Hard Live-Mode Gate ----
    @app.post("/api/system/mode")
    def set_system_mode(body: SystemModeRequest):
        allowed, payload = engine.attempt_mode_change(body.mode)
        if not allowed:
            return JSONResponse(status_code=403, content=payload)
        return payload

    # ---- Backtest, Comparison, Monte Carlo & Walk-Forward Validation ----
    @app.post("/api/backtest/run", response_model=BacktestResponse)
    def run_backtest_endpoint(body: BacktestRequest) -> BacktestResponse:
        try:
            return engine.execute_backtest(body)
        except ValueError as exc:
            raise HTTPException(status_code=400, detail=str(exc)) from exc

    @app.post("/api/backtest/compare", response_model=CompareStrategiesResponse)
    def compare_baselines_endpoint(body: CompareStrategiesRequest) -> CompareStrategiesResponse:
        try:
            return engine.execute_compare_baselines(body)
        except ValueError as exc:
            raise HTTPException(status_code=400, detail=str(exc)) from exc

    @app.post("/api/walk-forward/run", response_model=WalkForwardResponse)
    def run_walk_forward_endpoint(body: WalkForwardRequest) -> WalkForwardResponse:
        try:
            return engine.execute_walk_forward(body)
        except ValueError as exc:
            raise HTTPException(status_code=400, detail=str(exc)) from exc

    @app.post("/api/monte-carlo/run", response_model=MonteCarloResponse)
    def run_monte_carlo_endpoint(body: MonteCarloRequest) -> MonteCarloResponse:
        try:
            return engine.execute_monte_carlo(body)
        except ValueError as exc:
            raise HTTPException(status_code=400, detail=str(exc)) from exc

    # ---- Historical CSV Upload & Sample Download ----
    @app.get("/api/data/sample-csv")
    def download_sample_csv() -> PlainTextResponse:
        csv_path = ensure_sample_csv()
        return PlainTextResponse(
            content=csv_path.read_text(encoding="utf-8"),
            media_type="text/csv",
            headers={"Content-Disposition": 'attachment; filename="sample_ohlcv.csv"'},
        )

    @app.post("/api/data/upload-csv", response_model=CsvUploadResponse)
    def upload_custom_csv_endpoint(body: CsvUploadRequest) -> CsvUploadResponse:
        try:
            return engine.upload_custom_csv(body)
        except ValueError as exc:
            raise HTTPException(status_code=400, detail=str(exc)) from exc

    # ---- Trades, Audit & Validation History ----
    @app.get("/api/trades", response_model=list[PaperTrade])
    def list_trades(limit: int = Query(default=100, ge=1, le=500)) -> list[PaperTrade]:
        return engine.db.list_trades(limit=limit)

    @app.get("/api/audit-logs", response_model=list[AuditLogEntry])
    def list_audit_logs(
        limit: int = Query(default=100, ge=1, le=500),
        category: Optional[str] = Query(default=None),
        severity: Optional[str] = Query(default=None),
    ) -> list[AuditLogEntry]:
        return engine.db.list_audit_logs(limit=limit, category=category, severity=severity)

    @app.get("/api/validations")
    def list_validations(limit: int = Query(default=30, ge=1, le=100)) -> list[dict]:
        return engine.db.list_validation_runs(limit=limit)

    return app


app = create_app()
