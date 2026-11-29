"""Thread-safe SQLite persistence layer (local zero-setup mirror of Supabase schema)."""

from __future__ import annotations

import json
import sqlite3
import threading
from pathlib import Path
from typing import Any, Optional

from app.models import AuditLogEntry, EquityPoint, PaperTrade, RiskLimits
from app.supabase_sync import SupabaseSyncAdapter


class PaperDatabase:
    """Persists paper trades, equity snapshots, immutable audit logs, validation runs, and risk limits."""

    def __init__(
        self,
        db_path: str,
        supabase_sync: Optional[SupabaseSyncAdapter] = None,
    ) -> None:
        self.db_path = db_path
        self.supabase_sync = supabase_sync or SupabaseSyncAdapter()
        if db_path != ":memory:":
            Path(db_path).parent.mkdir(parents=True, exist_ok=True)
        self._lock = threading.RLock()
        self._conn = sqlite3.connect(db_path, check_same_thread=False)
        self._conn.row_factory = sqlite3.Row
        self._init_schema()

    def _init_schema(self) -> None:
        with self._lock:
            cur = self._conn.cursor()
            cur.executescript(
                """
                PRAGMA journal_mode=WAL;

                CREATE TABLE IF NOT EXISTS paper_trades (
                    id INTEGER PRIMARY KEY AUTOINCREMENT,
                    timestamp TEXT NOT NULL,
                    symbol TEXT NOT NULL,
                    side TEXT NOT NULL,
                    quantity REAL NOT NULL,
                    market_price REAL NOT NULL,
                    fill_price REAL NOT NULL,
                    notional REAL NOT NULL,
                    fee REAL NOT NULL,
                    slippage_cost REAL NOT NULL,
                    realized_pnl REAL NOT NULL,
                    strategy_id TEXT NOT NULL,
                    mode TEXT NOT NULL DEFAULT 'paper',
                    note_bn TEXT NOT NULL
                );

                CREATE TABLE IF NOT EXISTS equity_snapshots (
                    id INTEGER PRIMARY KEY AUTOINCREMENT,
                    timestamp TEXT NOT NULL,
                    step INTEGER NOT NULL,
                    price REAL NOT NULL,
                    equity REAL NOT NULL,
                    cash REAL NOT NULL,
                    drawdown_pct REAL NOT NULL,
                    position_value REAL NOT NULL
                );

                CREATE TABLE IF NOT EXISTS audit_logs (
                    id INTEGER PRIMARY KEY AUTOINCREMENT,
                    timestamp TEXT NOT NULL,
                    category TEXT NOT NULL,
                    severity TEXT NOT NULL,
                    event_code TEXT NOT NULL,
                    message_bn TEXT NOT NULL,
                    metadata_json TEXT NOT NULL DEFAULT '{}'
                );

                CREATE TABLE IF NOT EXISTS validation_runs (
                    id INTEGER PRIMARY KEY AUTOINCREMENT,
                    timestamp TEXT NOT NULL,
                    run_type TEXT NOT NULL,
                    symbol TEXT NOT NULL,
                    strategy_id TEXT NOT NULL,
                    gate_passed INTEGER,
                    summary_json TEXT NOT NULL
                );

                CREATE TABLE IF NOT EXISTS risk_config (
                    id INTEGER PRIMARY KEY CHECK (id = 1),
                    limits_json TEXT NOT NULL,
                    updated_at TEXT NOT NULL
                );
                """
            )
            self._conn.commit()

    def close(self) -> None:
        with self._lock:
            self._conn.close()

    # ---- Audit Logs (Append-Only) ----
    def insert_audit_log(self, entry: AuditLogEntry) -> int:
        with self._lock:
            cur = self._conn.execute(
                """
                INSERT INTO audit_logs (timestamp, category, severity, event_code, message_bn, metadata_json)
                VALUES (?, ?, ?, ?, ?, ?)
                """,
                (
                    entry.timestamp,
                    entry.category,
                    entry.severity,
                    entry.event_code,
                    entry.message_bn,
                    json.dumps(entry.metadata, ensure_ascii=False),
                ),
            )
            self._conn.commit()
            row_id = int(cur.lastrowid)
        if self.supabase_sync.enabled:
            self.supabase_sync.insert_row(
                "audit_logs",
                {
                    "timestamp": entry.timestamp,
                    "category": entry.category,
                    "severity": entry.severity,
                    "event_code": entry.event_code,
                    "message_bn": entry.message_bn,
                    "metadata_json": entry.metadata,
                },
            )
        return row_id

    def list_audit_logs(
        self,
        limit: int = 100,
        category: Optional[str] = None,
        severity: Optional[str] = None,
    ) -> list[AuditLogEntry]:
        with self._lock:
            clauses: list[str] = []
            params: list[Any] = []
            if category:
                clauses.append("category = ?")
                params.append(category)
            if severity:
                clauses.append("severity = ?")
                params.append(severity)
            where = f"WHERE {' AND '.join(clauses)}" if clauses else ""
            params.append(limit)
            rows = self._conn.execute(
                f"SELECT * FROM audit_logs {where} ORDER BY id DESC LIMIT ?",
                params,
            ).fetchall()
            return [
                AuditLogEntry(
                    id=r["id"],
                    timestamp=r["timestamp"],
                    category=r["category"],
                    severity=r["severity"],
                    event_code=r["event_code"],
                    message_bn=r["message_bn"],
                    metadata=json.loads(r["metadata_json"] or "{}"),
                )
                for r in rows
            ]

    # ---- Paper Trades ----
    def insert_trade(self, trade: PaperTrade) -> int:
        with self._lock:
            cur = self._conn.execute(
                """
                INSERT INTO paper_trades
                (timestamp, symbol, side, quantity, market_price, fill_price, notional, fee, slippage_cost, realized_pnl, strategy_id, mode, note_bn)
                VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
                """,
                (
                    trade.timestamp,
                    trade.symbol,
                    trade.side,
                    trade.quantity,
                    trade.market_price,
                    trade.fill_price,
                    trade.notional,
                    trade.fee,
                    trade.slippage_cost,
                    trade.realized_pnl,
                    trade.strategy_id,
                    "paper",
                    trade.note_bn,
                ),
            )
            self._conn.commit()
            row_id = int(cur.lastrowid)
        if self.supabase_sync.enabled:
            self.supabase_sync.insert_row(
                "paper_trades",
                {
                    "timestamp": trade.timestamp,
                    "symbol": trade.symbol,
                    "side": trade.side,
                    "quantity": trade.quantity,
                    "market_price": trade.market_price,
                    "fill_price": trade.fill_price,
                    "notional": trade.notional,
                    "fee": trade.fee,
                    "slippage_cost": trade.slippage_cost,
                    "realized_pnl": trade.realized_pnl,
                    "strategy_id": trade.strategy_id,
                    "mode": "paper",
                    "note_bn": trade.note_bn,
                },
            )
        return row_id

    def list_trades(self, limit: int = 100) -> list[PaperTrade]:
        with self._lock:
            rows = self._conn.execute(
                "SELECT * FROM paper_trades ORDER BY id DESC LIMIT ?",
                (limit,),
            ).fetchall()
            return [
                PaperTrade(
                    id=r["id"],
                    timestamp=r["timestamp"],
                    symbol=r["symbol"],
                    side=r["side"],
                    quantity=r["quantity"],
                    market_price=r["market_price"],
                    fill_price=r["fill_price"],
                    notional=r["notional"],
                    fee=r["fee"],
                    slippage_cost=r["slippage_cost"],
                    realized_pnl=r["realized_pnl"],
                    strategy_id=r["strategy_id"],
                    mode="paper",
                    note_bn=r["note_bn"],
                )
                for r in rows
            ]

    def clear_paper_session_data(self) -> None:
        """Clears paper trades and equity snapshots on paper account reset. NEVER deletes audit_logs."""
        with self._lock:
            self._conn.execute("DELETE FROM paper_trades")
            self._conn.execute("DELETE FROM equity_snapshots")
            self._conn.commit()

    # ---- Equity Snapshots ----
    def insert_equity_point(self, point: EquityPoint) -> None:
        with self._lock:
            self._conn.execute(
                """
                INSERT INTO equity_snapshots (timestamp, step, price, equity, cash, drawdown_pct, position_value)
                VALUES (?, ?, ?, ?, ?, ?, ?)
                """,
                (
                    point.timestamp,
                    point.step,
                    point.price,
                    point.equity,
                    point.cash,
                    point.drawdown_pct,
                    point.position_value,
                ),
            )
            self._conn.commit()
        if self.supabase_sync.enabled:
            self.supabase_sync.insert_row("equity_snapshots", point.model_dump())

    def list_equity_points(self, limit: int = 240) -> list[EquityPoint]:
        with self._lock:
            rows = self._conn.execute(
                "SELECT * FROM equity_snapshots ORDER BY id DESC LIMIT ?",
                (limit,),
            ).fetchall()
            rows = list(reversed(rows))
            return [
                EquityPoint(
                    timestamp=r["timestamp"],
                    step=r["step"],
                    price=r["price"],
                    equity=r["equity"],
                    cash=r["cash"],
                    drawdown_pct=r["drawdown_pct"],
                    position_value=r["position_value"],
                )
                for r in rows
            ]

    # ---- Validation Runs (Backtest & Walk-Forward) ----
    def insert_validation_run(
        self,
        timestamp: str,
        run_type: str,
        symbol: str,
        strategy_id: str,
        gate_passed: Optional[bool],
        summary: dict[str, Any],
    ) -> int:
        with self._lock:
            cur = self._conn.execute(
                """
                INSERT INTO validation_runs (timestamp, run_type, symbol, strategy_id, gate_passed, summary_json)
                VALUES (?, ?, ?, ?, ?, ?)
                """,
                (
                    timestamp,
                    run_type,
                    symbol,
                    strategy_id,
                    None if gate_passed is None else (1 if gate_passed else 0),
                    json.dumps(summary, ensure_ascii=False),
                ),
            )
            self._conn.commit()
            row_id = int(cur.lastrowid)
        if self.supabase_sync.enabled:
            self.supabase_sync.insert_row(
                "validation_runs",
                {
                    "timestamp": timestamp,
                    "run_type": run_type,
                    "symbol": symbol,
                    "strategy_id": strategy_id,
                    "gate_passed": gate_passed,
                    "summary_json": summary,
                },
            )
        return row_id

    def list_validation_runs(self, limit: int = 30) -> list[dict[str, Any]]:
        with self._lock:
            rows = self._conn.execute(
                "SELECT * FROM validation_runs ORDER BY id DESC LIMIT ?",
                (limit,),
            ).fetchall()
            result: list[dict[str, Any]] = []
            for r in rows:
                result.append(
                    {
                        "id": r["id"],
                        "timestamp": r["timestamp"],
                        "run_type": r["run_type"],
                        "symbol": r["symbol"],
                        "strategy_id": r["strategy_id"],
                        "gate_passed": None if r["gate_passed"] is None else bool(r["gate_passed"]),
                        "summary": json.loads(r["summary_json"]),
                    }
                )
            return result

    # ---- Risk Config ----
    def save_risk_limits(self, limits: RiskLimits, updated_at: str) -> None:
        with self._lock:
            self._conn.execute(
                """
                INSERT INTO risk_config (id, limits_json, updated_at)
                VALUES (1, ?, ?)
                ON CONFLICT(id) DO UPDATE SET limits_json = excluded.limits_json, updated_at = excluded.updated_at
                """,
                (limits.model_dump_json(), updated_at),
            )
            self._conn.commit()
        if self.supabase_sync.enabled:
            self.supabase_sync.upsert_risk_config(limits.model_dump(), updated_at)

    def load_risk_limits(self) -> Optional[RiskLimits]:
        with self._lock:
            row = self._conn.execute("SELECT limits_json FROM risk_config WHERE id = 1").fetchone()
            if not row:
                return None
            return RiskLimits.model_validate_json(row["limits_json"])
