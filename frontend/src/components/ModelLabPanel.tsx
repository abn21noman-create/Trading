import React, { useState } from 'react';
import {
  CheckCircle2,
  FlaskConical,
  Layers,
  Play,
  XCircle,
} from 'lucide-react';
import {
  CartesianGrid,
  Legend,
  Line,
  LineChart,
  ResponsiveContainer,
  Tooltip,
  XAxis,
  YAxis,
} from 'recharts';
import { api } from '../api/client';
import type {
  BacktestResponse,
  DashboardSnapshot,
  StrategyId,
  SymbolId,
  WalkForwardResponse,
} from '../types/trading';

interface ModelLabPanelProps {
  snapshot: DashboardSnapshot;
  onRefreshDashboard: () => Promise<void>;
  onError: (msg: string) => void;
  onNotice: (msg: string) => void;
}

export const ModelLabPanel: React.FC<ModelLabPanelProps> = ({
  snapshot,
  onRefreshDashboard,
  onError,
  onNotice,
}) => {
  const [symbol, setSymbol] = useState<SymbolId>(snapshot.symbol);
  const [strategyId, setStrategyId] = useState<StrategyId>('sma_crossover');
  const [feeBps, setFeeBps] = useState<number>(10);
  const [slippageBps, setSlippageBps] = useState<number>(5);
  const [capital, setCapital] = useState<number>(10000);
  const [nFolds, setNFolds] = useState<number>(4);
  const [rlEpisodes, setRlEpisodes] = useState<number>(25);

  const [runningBt, setRunningBt] = useState(false);
  const [runningWf, setRunningWf] = useState(false);
  const [btResult, setBtResult] = useState<BacktestResponse | null>(null);
  const [wfResult, setWfResult] = useState<WalkForwardResponse | null>(null);

  const handleRunBacktest = async () => {
    setRunningBt(true);
    try {
      const res = await api.runBacktest({
        symbol,
        strategy_id: strategyId,
        initial_capital: capital,
        fee_bps: feeBps,
        slippage_bps: slippageBps,
        rl_episodes: rlEpisodes,
      });
      setBtResult(res);
      onNotice('ঐতিহাসিক ব্যাকটেস্ট (ফি ও স্লিপেজ সহ) সফলভাবে সম্পন্ন হয়েছে।');
      await onRefreshDashboard();
    } catch (e) {
      onError((e as Error).message);
    } finally {
      setRunningBt(false);
    }
  };

  const handleRunWalkForward = async (overrideStrategy?: StrategyId) => {
    const targetStrat = overrideStrategy || strategyId;
    setStrategyId(targetStrat);
    setRunningWf(true);
    try {
      const res = await api.runWalkForward({
        symbol,
        strategy_id: targetStrat,
        n_folds: nFolds,
        initial_capital: capital,
        fee_bps: feeBps,
        slippage_bps: slippageBps,
        rl_episodes: rlEpisodes,
      });
      setWfResult(res);
      onNotice(res.verdict_bn);
      await onRefreshDashboard();
    } catch (e) {
      onError((e as Error).message);
    } finally {
      setRunningWf(false);
    }
  };

  return (
    <div className="space-y-4">
      {/* Intro & Controls */}
      <div className="rounded-xl border border-slate-800 bg-[#111827] p-4">
        <div className="flex flex-wrap items-start justify-between gap-3">
          <div>
            <h2 className="flex items-center gap-2 text-sm font-bold text-white">
              <FlaskConical className="h-4 w-4 text-violet-400" />
              ব্যাকটেস্ট, ফি/স্লিপেজ ও Walk-Forward ভ্যালিডেশন ল্যাব
            </h2>
            <p className="mt-1 text-xs text-slate-400">
              আগে বেসলাইন স্ট্র্যাটেজি পরীক্ষা করুন, তারপর RL এক্সপেরিমেন্টের Walk-Forward যাচাই
              চালান। ভবিষ্যৎ ডেটা লিক (look-ahead bias) রোধে প্রতিটি অর্ডার পরের বারের Open দামে ফিল হয়।
            </p>
          </div>
          <button
            type="button"
            disabled={runningWf}
            onClick={() => handleRunWalkForward('rl_sandbox')}
            className="inline-flex items-center gap-1.5 rounded-lg border border-violet-500/50 bg-violet-500/20 px-3 py-1.5 text-xs font-bold text-violet-200 transition hover:bg-violet-500/30 disabled:opacity-40"
          >
            <Layers className="h-3.5 w-3.5" />
            দ্রুত RL Walk-Forward গেট পরীক্ষা করুন
          </button>
        </div>

        <div className="mt-4 grid grid-cols-2 gap-3 sm:grid-cols-3 lg:grid-cols-6">
          <div>
            <label className="mb-1 block text-[11px] text-slate-400">ডেটাসেট</label>
            <select
              value={symbol}
              onChange={(e) => setSymbol(e.target.value as SymbolId)}
              className="w-full rounded-lg border border-slate-700 bg-[#0b1120] px-2.5 py-2 text-xs text-white"
            >
              {snapshot.available_symbols.map((s) => (
                <option key={s.id} value={s.id}>
                  {s.id}
                </option>
              ))}
            </select>
          </div>

          <div>
            <label className="mb-1 block text-[11px] text-slate-400">স্ট্র্যাটেজি / মডেল</label>
            <select
              value={strategyId}
              onChange={(e) => setStrategyId(e.target.value as StrategyId)}
              className="w-full rounded-lg border border-slate-700 bg-[#0b1120] px-2.5 py-2 text-xs text-white"
            >
              <option value="sma_crossover">বেসলাইন: SMA (10/30)</option>
              <option value="rsi_mean_reversion">বেসলাইন: RSI (14)</option>
              <option value="rl_sandbox">RL স্যান্ডবক্স (Q-Learning)</option>
            </select>
          </div>

          <div>
            <label className="mb-1 block text-[11px] text-slate-400">মূলধন ($)</label>
            <input
              type="number"
              min={1000}
              max={1000000}
              step={1000}
              value={capital}
              onChange={(e) => setCapital(Number(e.target.value))}
              className="w-full rounded-lg border border-slate-700 bg-[#0b1120] px-2.5 py-2 text-xs tabular-nums text-white"
            />
          </div>

          <div>
            <label className="mb-1 block text-[11px] text-slate-400">কমিশন ফি (bps)</label>
            <input
              type="number"
              min={0}
              max={100}
              step={1}
              value={feeBps}
              onChange={(e) => setFeeBps(Number(e.target.value))}
              className="w-full rounded-lg border border-slate-700 bg-[#0b1120] px-2.5 py-2 text-xs tabular-nums text-white"
            />
          </div>

          <div>
            <label className="mb-1 block text-[11px] text-slate-400">স্লিপেজ (bps)</label>
            <input
              type="number"
              min={0}
              max={100}
              step={1}
              value={slippageBps}
              onChange={(e) => setSlippageBps(Number(e.target.value))}
              className="w-full rounded-lg border border-slate-700 bg-[#0b1120] px-2.5 py-2 text-xs tabular-nums text-white"
            />
          </div>

          <div>
            <label className="mb-1 block text-[11px] text-slate-400">
              WF ফোল্ড / RL এপিসোড
            </label>
            <div className="flex gap-1.5">
              <input
                type="number"
                min={2}
                max={6}
                value={nFolds}
                onChange={(e) => setNFolds(Number(e.target.value))}
                title="Walk-Forward Folds"
                className="w-1/2 rounded-lg border border-slate-700 bg-[#0b1120] px-2 py-2 text-xs tabular-nums text-white"
              />
              <input
                type="number"
                min={5}
                max={80}
                value={rlEpisodes}
                onChange={(e) => setRlEpisodes(Number(e.target.value))}
                title="RL Training Episodes"
                className="w-1/2 rounded-lg border border-slate-700 bg-[#0b1120] px-2 py-2 text-xs tabular-nums text-white"
              />
            </div>
          </div>
        </div>

        <div className="mt-4 flex flex-wrap gap-2.5">
          <button
            type="button"
            disabled={runningBt || runningWf}
            onClick={handleRunBacktest}
            className="inline-flex items-center gap-1.5 rounded-lg bg-cyan-600 px-4 py-2 text-xs font-bold text-white transition hover:bg-cyan-500 disabled:opacity-40"
          >
            <Play className="h-3.5 w-3.5" />
            {runningBt ? 'ব্যাকটেস্ট চলছে...' : 'ব্যাকটেস্ট চালান (Fee + Slippage সহ)'}
          </button>

          <button
            type="button"
            disabled={runningBt || runningWf}
            onClick={() => handleRunWalkForward()}
            className="inline-flex items-center gap-1.5 rounded-lg bg-violet-600 px-4 py-2 text-xs font-bold text-white transition hover:bg-violet-500 disabled:opacity-40"
          >
            <Layers className="h-3.5 w-3.5" />
            {runningWf ? 'Walk-Forward চলছে...' : 'Walk-Forward যাচাইকরণ চালান'}
          </button>
        </div>
      </div>

      {/* Backtest Results */}
      {btResult && (
        <div className="rounded-xl border border-slate-800 bg-[#111827] p-4 space-y-4">
          <div className="flex flex-wrap items-center justify-between gap-2">
            <div>
              <h3 className="text-sm font-bold text-white">
                ব্যাকটেস্ট ফলাফল ({btResult.strategy_id} · {btResult.symbol})
              </h3>
              <p className="text-xs text-slate-400">
                মোট {btResult.bars_tested}টি বার · ফি {btResult.fee_bps} bps · স্লিপেজ {btResult.slippage_bps} bps
              </p>
            </div>
            <span className="rounded-full bg-slate-800 px-3 py-1 text-xs tabular-nums text-slate-300">
              Buy &amp; Hold বেঞ্চমার্ক: {btResult.metrics.benchmark_buy_hold_pct >= 0 ? '+' : ''}
              {btResult.metrics.benchmark_buy_hold_pct.toFixed(2)}%
            </span>
          </div>

          <div className="grid grid-cols-2 gap-2.5 sm:grid-cols-4 lg:grid-cols-8">
            <MetricBox
              label="নিট রিটার্ন"
              value={`${btResult.metrics.net_return_pct >= 0 ? '+' : ''}${btResult.metrics.net_return_pct.toFixed(2)}%`}
              accent={btResult.metrics.net_return_pct >= 0 ? 'emerald' : 'rose'}
            />
            <MetricBox
              label="গ্রস রিটার্ন (খরচ আগে)"
              value={`${btResult.metrics.gross_return_pct >= 0 ? '+' : ''}${btResult.metrics.gross_return_pct.toFixed(2)}%`}
            />
            <MetricBox
              label="ফি + স্লিপেজ খরচ"
              value={`$${(btResult.metrics.total_fees + btResult.metrics.total_slippage).toFixed(2)}`}
              accent="amber"
            />
            <MetricBox
              label="সর্বোচ্চ ড্রডাউন"
              value={`${btResult.metrics.max_drawdown_pct.toFixed(2)}%`}
              accent={btResult.metrics.max_drawdown_pct > 6 ? 'rose' : 'default'}
            />
            <MetricBox label="Sharpe Ratio" value={btResult.metrics.sharpe_ratio.toFixed(2)} />
            <MetricBox label="Sortino Ratio" value={btResult.metrics.sortino_ratio.toFixed(2)} />
            <MetricBox label="উইন রেট" value={`${btResult.metrics.win_rate_pct.toFixed(1)}%`} />
            <MetricBox label="মোট ট্রেড" value={String(btResult.metrics.total_trades)} />
          </div>

          <div className="h-64 w-full">
            <ResponsiveContainer width="100%" height="100%">
              <LineChart data={btResult.equity_curve} margin={{ top: 8, right: 12, left: 0, bottom: 0 }}>
                <CartesianGrid strokeDasharray="3 3" stroke="#1e293b" />
                <XAxis dataKey="step" stroke="#64748b" tick={{ fontSize: 11 }} />
                <YAxis
                  stroke="#64748b"
                  tick={{ fontSize: 11 }}
                  domain={['auto', 'auto']}
                  width={64}
                  tickFormatter={(v: number) => `$${v.toFixed(0)}`}
                />
                <Tooltip
                  contentStyle={{
                    backgroundColor: '#0f172a',
                    border: '1px solid #334155',
                    borderRadius: '10px',
                    fontSize: '12px',
                  }}
                />
                <Legend wrapperStyle={{ fontSize: '12px' }} />
                <Line
                  type="monotone"
                  dataKey="equity"
                  name="স্ট্র্যাটেজি ইকুইটি (ফি+স্লিপেজ বাদে)"
                  stroke="#06b6d4"
                  strokeWidth={2}
                  dot={false}
                  isAnimationActive={false}
                />
                <Line
                  type="monotone"
                  dataKey="benchmark"
                  name="Buy & Hold বেঞ্চমার্ক"
                  stroke="#64748b"
                  strokeWidth={1.5}
                  strokeDasharray="4 4"
                  dot={false}
                  isAnimationActive={false}
                />
              </LineChart>
            </ResponsiveContainer>
          </div>

          <p className="rounded-lg border border-amber-500/25 bg-amber-500/10 p-2.5 text-[11px] text-amber-200">
            {btResult.disclaimer_bn}
          </p>
        </div>
      )}

      {/* Walk-Forward Validation Results */}
      {wfResult && (
        <div className="rounded-xl border border-slate-800 bg-[#111827] p-4 space-y-4">
          <div className="flex flex-wrap items-center justify-between gap-2">
            <div>
              <h3 className="text-sm font-bold text-white">
                Walk-Forward যাচাইকরণ ও প্রোমোশন গেট ({wfResult.strategy_id} · {wfResult.symbol})
              </h3>
              <p className="mt-0.5 text-xs text-slate-300">{wfResult.verdict_bn}</p>
            </div>
            <span
              className={`inline-flex items-center gap-1.5 rounded-full border px-3 py-1 text-xs font-bold ${
                wfResult.gate_passed
                  ? 'border-emerald-500/50 bg-emerald-500/15 text-emerald-300'
                  : 'border-rose-500/50 bg-rose-500/15 text-rose-300'
              }`}
            >
              {wfResult.gate_passed ? (
                <CheckCircle2 className="h-4 w-4" />
              ) : (
                <XCircle className="h-4 w-4" />
              )}
              {wfResult.gate_passed ? 'গেট পাস (পেপার-অনুমোদিত)' : 'গেট ব্যর্থ (ব্লকড)'}
            </span>
          </div>

          {/* 4 Gate Checks */}
          <div className="grid grid-cols-1 gap-2.5 sm:grid-cols-2 lg:grid-cols-4">
            {wfResult.gate_checks.map((g) => (
              <div
                key={g.id}
                className={`rounded-lg border p-3 text-xs ${
                  g.passed
                    ? 'border-emerald-500/35 bg-emerald-500/10 text-emerald-100'
                    : 'border-rose-500/40 bg-rose-500/10 text-rose-100'
                }`}
              >
                <div className="flex items-center justify-between font-semibold">
                  <span>{g.passed ? 'পাস' : 'ব্যর্থ'}</span>
                  {g.passed ? (
                    <CheckCircle2 className="h-4 w-4 text-emerald-400" />
                  ) : (
                    <XCircle className="h-4 w-4 text-rose-400" />
                  )}
                </div>
                <div className="mt-1 text-[11px] opacity-90">{g.label_bn}</div>
                <div className="mt-1 text-xs font-bold tabular-nums">{g.detail}</div>
              </div>
            ))}
          </div>

          {/* Summary Comparison vs Baseline */}
          <div className="grid grid-cols-2 gap-2.5 sm:grid-cols-4">
            <MetricBox
              label="মোট OOS রিটার্ন"
              value={`${wfResult.aggregate_oos_return_pct >= 0 ? '+' : ''}${wfResult.aggregate_oos_return_pct.toFixed(2)}%`}
              accent={wfResult.aggregate_oos_return_pct >= 0 ? 'emerald' : 'rose'}
            />
            <MetricBox
              label="বেসলাইন OOS রিটার্ন"
              value={`${wfResult.baseline_aggregate_oos_return_pct >= 0 ? '+' : ''}${wfResult.baseline_aggregate_oos_return_pct.toFixed(2)}%`}
            />
            <MetricBox
              label="ওভারফিটিং গ্যাপ (IS−OOS)"
              value={`${wfResult.overfitting_gap_pct >= 0 ? '+' : ''}${wfResult.overfitting_gap_pct.toFixed(2)}%`}
              accent={wfResult.overfitting_gap_pct > 15 ? 'rose' : 'default'}
            />
            <MetricBox
              label="সর্বোচ্চ ফোল্ড ড্রডাউন"
              value={`${wfResult.worst_fold_drawdown_pct.toFixed(2)}%`}
            />
          </div>

          {/* Fold-by-fold table */}
          <div className="overflow-x-auto rounded-lg border border-slate-800">
            <table className="w-full text-left text-xs">
              <thead className="bg-[#0b1120] text-[11px] text-slate-400">
                <tr>
                  <th className="px-3 py-2">ফোল্ড</th>
                  <th className="px-3 py-2">ট্রেন বার</th>
                  <th className="px-3 py-2">অদেখা টেস্ট বার</th>
                  <th className="px-3 py-2">In-Sample রিটার্ন</th>
                  <th className="px-3 py-2">OOS রিটার্ন</th>
                  <th className="px-3 py-2">OOS Sharpe</th>
                  <th className="px-3 py-2">OOS সর্বোচ্চ DD</th>
                  <th className="px-3 py-2">OOS ট্রেড</th>
                  <th className="px-3 py-2">বেসলাইন OOS</th>
                </tr>
              </thead>
              <tbody className="divide-y divide-slate-800/80 tabular-nums">
                {wfResult.folds.map((f) => (
                  <tr key={f.fold} className="hover:bg-slate-800/40">
                    <td className="px-3 py-2 font-semibold text-white">ফোল্ড #{f.fold}</td>
                    <td className="px-3 py-2 text-slate-300">{f.train_bars}</td>
                    <td className="px-3 py-2 text-slate-300">{f.test_bars}</td>
                    <td className="px-3 py-2 text-slate-300">
                      {f.in_sample_return_pct >= 0 ? '+' : ''}
                      {f.in_sample_return_pct.toFixed(2)}%
                    </td>
                    <td
                      className={`px-3 py-2 font-semibold ${
                        f.oos_return_pct >= 0 ? 'text-emerald-400' : 'text-rose-400'
                      }`}
                    >
                      {f.oos_return_pct >= 0 ? '+' : ''}
                      {f.oos_return_pct.toFixed(2)}%
                    </td>
                    <td className="px-3 py-2 text-slate-200">{f.oos_sharpe.toFixed(2)}</td>
                    <td className="px-3 py-2 text-amber-300">{f.oos_max_drawdown_pct.toFixed(2)}%</td>
                    <td className="px-3 py-2 text-slate-300">{f.oos_trades}</td>
                    <td className="px-3 py-2 text-slate-400">
                      {f.baseline_oos_return_pct >= 0 ? '+' : ''}
                      {f.baseline_oos_return_pct.toFixed(2)}%
                    </td>
                  </tr>
                ))}
              </tbody>
            </table>
          </div>

          <p className="rounded-lg border border-cyan-500/25 bg-cyan-500/10 p-2.5 text-[11px] text-cyan-100">
            {wfResult.live_note_bn}
          </p>
        </div>
      )}
    </div>
  );
};

const MetricBox: React.FC<{
  label: string;
  value: string;
  accent?: 'default' | 'emerald' | 'rose' | 'amber';
}> = ({ label, value, accent = 'default' }) => {
  const color =
    accent === 'emerald'
      ? 'text-emerald-400'
      : accent === 'rose'
        ? 'text-rose-400'
        : accent === 'amber'
          ? 'text-amber-300'
          : 'text-white';
  return (
    <div className="rounded-lg border border-slate-800 bg-[#0b1120] p-2.5">
      <div className="text-[11px] text-slate-400">{label}</div>
      <div className={`mt-1 text-base font-bold tabular-nums ${color}`}>{value}</div>
    </div>
  );
};
