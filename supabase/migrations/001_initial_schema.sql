-- ============================================================================
-- Paper-Trading Control System — Supabase / PostgreSQL Initial Migration
-- ============================================================================
-- Purpose:
--   Mirrors the local SQLite schema so you can graduate from local development
--   to Supabase Postgres without changing domain models.
-- Security:
--   - RLS enabled on every table.
--   - Never store exchange API keys or secrets in database tables; keep them
--     only in backend/worker environment secrets (and NEVER grant withdrawal
--     permissions on exchange keys).
-- ============================================================================

CREATE TABLE IF NOT EXISTS public.paper_trades (
    id              BIGSERIAL PRIMARY KEY,
    timestamp       TIMESTAMPTZ NOT NULL DEFAULT NOW(),
    symbol          TEXT NOT NULL,
    side            TEXT NOT NULL CHECK (side IN ('BUY', 'SELL')),
    quantity        DOUBLE PRECISION NOT NULL CHECK (quantity > 0),
    market_price    DOUBLE PRECISION NOT NULL CHECK (market_price > 0),
    fill_price      DOUBLE PRECISION NOT NULL CHECK (fill_price > 0),
    notional        DOUBLE PRECISION NOT NULL,
    fee             DOUBLE PRECISION NOT NULL DEFAULT 0,
    slippage_cost   DOUBLE PRECISION NOT NULL DEFAULT 0,
    realized_pnl    DOUBLE PRECISION NOT NULL DEFAULT 0,
    strategy_id     TEXT NOT NULL,
    mode            TEXT NOT NULL DEFAULT 'paper' CHECK (mode = 'paper'),
    note_bn         TEXT NOT NULL DEFAULT ''
);

CREATE INDEX IF NOT EXISTS idx_paper_trades_timestamp ON public.paper_trades (timestamp DESC);
CREATE INDEX IF NOT EXISTS idx_paper_trades_symbol ON public.paper_trades (symbol);

CREATE TABLE IF NOT EXISTS public.equity_snapshots (
    id              BIGSERIAL PRIMARY KEY,
    timestamp       TIMESTAMPTZ NOT NULL DEFAULT NOW(),
    step            INTEGER NOT NULL,
    price           DOUBLE PRECISION NOT NULL,
    equity          DOUBLE PRECISION NOT NULL,
    cash            DOUBLE PRECISION NOT NULL,
    drawdown_pct    DOUBLE PRECISION NOT NULL DEFAULT 0,
    position_value  DOUBLE PRECISION NOT NULL DEFAULT 0
);

CREATE INDEX IF NOT EXISTS idx_equity_snapshots_timestamp ON public.equity_snapshots (timestamp DESC);

-- Append-only immutable audit log table
CREATE TABLE IF NOT EXISTS public.audit_logs (
    id              BIGSERIAL PRIMARY KEY,
    timestamp       TIMESTAMPTZ NOT NULL DEFAULT NOW(),
    category        TEXT NOT NULL CHECK (category IN ('SYSTEM', 'CONTROL', 'ORDER', 'RISK', 'MODEL', 'SAFETY_BLOCK')),
    severity        TEXT NOT NULL CHECK (severity IN ('INFO', 'WARNING', 'CRITICAL')),
    event_code      TEXT NOT NULL,
    message_bn      TEXT NOT NULL,
    metadata_json   JSONB NOT NULL DEFAULT '{}'::jsonb
);

CREATE INDEX IF NOT EXISTS idx_audit_logs_timestamp ON public.audit_logs (timestamp DESC);
CREATE INDEX IF NOT EXISTS idx_audit_logs_category ON public.audit_logs (category);
CREATE INDEX IF NOT EXISTS idx_audit_logs_severity ON public.audit_logs (severity);

CREATE TABLE IF NOT EXISTS public.validation_runs (
    id              BIGSERIAL PRIMARY KEY,
    timestamp       TIMESTAMPTZ NOT NULL DEFAULT NOW(),
    run_type        TEXT NOT NULL CHECK (run_type IN ('backtest', 'walk_forward')),
    symbol          TEXT NOT NULL,
    strategy_id     TEXT NOT NULL,
    gate_passed     BOOLEAN,
    summary_json    JSONB NOT NULL
);

CREATE INDEX IF NOT EXISTS idx_validation_runs_timestamp ON public.validation_runs (timestamp DESC);

CREATE TABLE IF NOT EXISTS public.risk_config (
    id              INTEGER PRIMARY KEY CHECK (id = 1),
    limits_json     JSONB NOT NULL,
    updated_at      TIMESTAMPTZ NOT NULL DEFAULT NOW()
);

-- Enable Row Level Security (RLS) on all tables
ALTER TABLE public.paper_trades ENABLE ROW LEVEL SECURITY;
ALTER TABLE public.equity_snapshots ENABLE ROW LEVEL SECURITY;
ALTER TABLE public.audit_logs ENABLE ROW LEVEL SECURITY;
ALTER TABLE public.validation_runs ENABLE ROW LEVEL SECURITY;
ALTER TABLE public.risk_config ENABLE ROW LEVEL SECURITY;

-- Default least-privilege policy: only authenticated service role / backend writes;
-- authenticated dashboard users can read (tighten per user_id when multi-user auth is added).
CREATE POLICY "Authenticated read paper_trades"
    ON public.paper_trades FOR SELECT TO authenticated USING (true);

CREATE POLICY "Authenticated read equity_snapshots"
    ON public.equity_snapshots FOR SELECT TO authenticated USING (true);

CREATE POLICY "Authenticated read audit_logs"
    ON public.audit_logs FOR SELECT TO authenticated USING (true);

CREATE POLICY "Authenticated read validation_runs"
    ON public.validation_runs FOR SELECT TO authenticated USING (true);

CREATE POLICY "Authenticated read risk_config"
    ON public.risk_config FOR SELECT TO authenticated USING (true);
