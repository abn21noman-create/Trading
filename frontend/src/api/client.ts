import type {
  AuditLogEntry,
  BacktestResponse,
  CompareStrategiesResponse,
  CsvUploadResponse,
  DashboardSnapshot,
  LiveBlockResponse,
  MonteCarloResponse,
  PaperTrade,
  RiskLimits,
  StrategyId,
  SymbolId,
  WalkForwardResponse,
} from '../types/trading';

const API_BASE = (import.meta.env.VITE_API_BASE_URL || '').replace(/\/$/, '');

async function request<T>(path: string, init?: RequestInit): Promise<T> {
  const res = await fetch(`${API_BASE}${path}`, {
    headers: { 'Content-Type': 'application/json', ...(init?.headers || {}) },
    ...init,
  });
  const text = await res.text();
  const data = text ? JSON.parse(text) : {};
  if (!res.ok) {
    const msg =
      typeof data?.detail === 'string'
        ? data.detail
        : typeof data?.message_bn === 'string'
          ? data.message_bn
          : `HTTP ${res.status} ত্রুটি হয়েছে`;
    const err = new Error(msg) as Error & { status?: number; payload?: unknown };
    err.status = res.status;
    err.payload = data;
    throw err;
  }
  return data as T;
}

export const api = {
  getDashboard: () => request<DashboardSnapshot>('/api/dashboard'),

  startPaper: () => request<DashboardSnapshot>('/api/paper/start', { method: 'POST' }),
  pausePaper: () => request<DashboardSnapshot>('/api/paper/pause', { method: 'POST' }),
  stepPaper: () => request<DashboardSnapshot>('/api/paper/step', { method: 'POST' }),
  resetPaper: () => request<DashboardSnapshot>('/api/paper/reset', { method: 'POST' }),

  updatePaperConfig: (body: {
    symbol?: SymbolId;
    strategy_id?: StrategyId;
    tick_interval_seconds?: number;
    fee_bps?: number;
    slippage_bps?: number;
  }) =>
    request<DashboardSnapshot>('/api/paper/config', {
      method: 'POST',
      body: JSON.stringify(body),
    }),

  updateRiskLimits: (body: Partial<RiskLimits>) =>
    request<{ message_bn: string; snapshot: DashboardSnapshot }>('/api/risk/limits', {
      method: 'POST',
      body: JSON.stringify(body),
    }),

  emergencyStop: (reason_bn?: string, flatten_position = true) =>
    request<DashboardSnapshot>('/api/risk/emergency-stop', {
      method: 'POST',
      body: JSON.stringify({
        reason_bn: reason_bn || 'অপারেটর ড্যাশবোর্ড থেকে জরুরি স্টপ চাপিয়েছেন।',
        flatten_position,
      }),
    }),

  resetHalt: (operator_note?: string) =>
    request<DashboardSnapshot>('/api/risk/reset-halt', {
      method: 'POST',
      body: JSON.stringify({
        operator_note: operator_note || 'ঝুঁকি পর্যালোচনা সম্পন্ন করে পেপার-ট্রেডিং রিসেট করা হয়েছে।',
      }),
    }),

  simulateFault: (fault_type: 'stale_data' | 'api_error') =>
    request<DashboardSnapshot>('/api/risk/simulate-fault', {
      method: 'POST',
      body: JSON.stringify({ fault_type }),
    }),

  testLiveModeBlock: async (): Promise<{ status: number; payload: LiveBlockResponse }> => {
    const res = await fetch(`${API_BASE}/api/system/mode`, {
      method: 'POST',
      headers: { 'Content-Type': 'application/json' },
      body: JSON.stringify({ mode: 'live' }),
    });
    const payload = (await res.json()) as LiveBlockResponse;
    return { status: res.status, payload };
  },

  runBacktest: (body: {
    symbol: SymbolId;
    strategy_id: StrategyId;
    initial_capital: number;
    fee_bps: number;
    slippage_bps: number;
    rl_episodes?: number;
  }) =>
    request<BacktestResponse>('/api/backtest/run', {
      method: 'POST',
      body: JSON.stringify(body),
    }),

  runWalkForward: (body: {
    symbol: SymbolId;
    strategy_id: StrategyId;
    n_folds: number;
    initial_capital: number;
    fee_bps: number;
    slippage_bps: number;
    rl_episodes?: number;
  }) =>
    request<WalkForwardResponse>('/api/walk-forward/run', {
      method: 'POST',
      body: JSON.stringify(body),
    }),

  compareBaselines: (body: {
    symbol: SymbolId;
    initial_capital: number;
    fee_bps: number;
    slippage_bps: number;
  }) =>
    request<CompareStrategiesResponse>('/api/backtest/compare', {
      method: 'POST',
      body: JSON.stringify(body),
    }),

  runMonteCarlo: (body: {
    symbol: SymbolId;
    strategy_id: StrategyId;
    initial_capital: number;
    fee_bps: number;
    slippage_bps: number;
    simulations: number;
    rl_episodes?: number;
  }) =>
    request<MonteCarloResponse>('/api/monte-carlo/run', {
      method: 'POST',
      body: JSON.stringify(body),
    }),

  uploadCustomCsv: (body: { filename: string; csv_text: string }) =>
    request<CsvUploadResponse>('/api/data/upload-csv', {
      method: 'POST',
      body: JSON.stringify(body),
    }),

  sampleCsvUrl: () => `${API_BASE}/api/data/sample-csv`,

  getTrades: (limit = 100) => request<PaperTrade[]>(`/api/trades?limit=${limit}`),
  getAuditLogs: (params?: { limit?: number; category?: string; severity?: string }) => {
    const qs = new URLSearchParams();
    if (params?.limit) qs.set('limit', String(params.limit));
    if (params?.category) qs.set('category', params.category);
    if (params?.severity) qs.set('severity', params.severity);
    return request<AuditLogEntry[]>(`/api/audit-logs?${qs.toString()}`);
  },
};
