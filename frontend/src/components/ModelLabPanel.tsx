import React, { useRef, useState } from 'react';
import {
  Activity,
  BarChart3,
  CheckCircle2,
  Download,
  FlaskConical,
  Layers,
  Play,
  Upload,
  XCircle,
} from 'lucide-react';
import {
  Bar,
  BarChart,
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
  CompareStrategiesResponse,
  DashboardSnapshot,
  MonteCarloResponse,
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
  const [mcSimulations, setMcSimulations] = useState<number>(500);

  const [busyTask, setBusyTask] = useState<string | null>(null);
  const [btResult, setBtResult] = useState<BacktestResponse | null>(null);
  const [compareResult, setCompareResult] = useState<CompareStrategiesResponse | null>(null);
  const [wfResult, setWfResult] = useState<WalkForwardResponse | null>(null);
  const [mcResult, setMcResult] = useState<MonteCarloResponse | null>(null);

  const fileInputRef = useRef<HTMLInputElement | null>(null);

  const handleUploadCsv = async (file: File) => {
    setBusyTask('csv');
    try {
      const csvText = await file.text();
      const res = await api.uploadCustomCsv({ filename: file.name, csv_text: csvText });
      setSymbol('CUSTOM-CSV');
      onNotice(res.message_bn);
      await onRefreshDashboard();
    } catch (e) {
      onError((e as Error).message);
    } finally {
      setBusyTask(null);
      if (fileInputRef.current) fileInputRef.current.value = '';
    }
  };

  const handleRunBacktest = async () => {
    setBusyTask('bt');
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
      setBusyTask(null);
    }
  };

  const handleCompareBaselines = async () => {
    setBusyTask('compare');
    try {
      const res = await api.compareBaselines({
        symbol,
        initial_capital: capital,
        fee_bps: feeBps,
        slippage_bps: slippageBps,
      });
      setCompareResult(res);
      onNotice(`৪টি বেসলাইন স্ট্র্যাটেজির তুলনামূলক রিপোর্ট প্রস্তুত (${symbol})।`);
      await onRefreshDashboard();
    } catch (e) {
      onError((e as Error).message);
    } finally {
      setBusyTask(null);
    }
  };

  const handleRunWalkForward = async (overrideStrategy?: StrategyId) => {
    const targetStrat = overrideStrategy || strategyId;
    setStrategyId(targetStrat);
    setBusyTask('wf');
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
      setBusyTask(null);
    }
  };

  const handleRunMonteCarlo = async () => {
    setBusyTask('mc');
    try {
      const res = await api.runMonteCarlo({
        symbol,
        strategy_id: strategyId,
        initial_capital: capital,
        fee_bps: feeBps,
        slippage_bps: slippageBps,
        simulations: mcSimulations,
        rl_episodes: rlEpisodes,
      });
      setMcResult(res);
      onNotice(
        `Monte Carlo স্ট্রেস টেস্ট (${res.simulations} পাথ) সম্পন্ন: কিল-সুইচ ছোঁয়ার সম্ভাবনা ${res.prob_kill_switch_breach_pct}%।`
      );
      await onRefreshDashboard();
    } catch (e) {
      onError((e as Error).message);
    } finally {
      setBusyTask(null);
    }
  };

  const anyBusy = busyTask !== null;

  return (
    <div className="space-y-4">
      {/* Custom Historical CSV Upload Card */}
      <div className="rounded-xl border border-slate-800 bg-[#111827] p-4">
        <div className="flex flex-wrap items-center justify-between gap-3">
          <div>
            <h2 className="flex items-center gap-2 text-sm font-bold text-white">
              <Upload className="h-4 w-4 text-cyan-400" />
              নিজস্ব ঐতিহাসিক CSV ডেটা আপলোড (ঐচ্ছিক)
            </h2>
            <p className="mt-0.5 text-xs text-slate-400">
              যেকোনো ঐতিহাসিক OHLCV CSV (কলাম:{' '}
              <code className="rounded bg-slate-800 px-1 text-slate-200">
                timestamp, open, high, low, close, volume
              </code>
              ; কমপক্ষে ৮০ বার, Walk-Forward-এর জন্য ২৬০+ বার) আপলোড করে নিরাপদে অফলাইন পরীক্ষা করুন।
            </p>
          </div>
          <div className="flex flex-wrap items-center gap-2">
            <a
              href={api.sampleCsvUrl()}
              download="sample_ohlcv.csv"
              className="inline-flex items-center gap-1.5 rounded-lg border border-slate-700 bg-slate-800 px-3 py-1.5 text-xs font-semibold text-slate-200 transition hover:bg-slate-700"
            >
              <Download className="h-3.5 w-3.5 text-cyan-400" />
              নমুনা CSV ডাউনলোড
            </a>
            <input
              ref={fileInputRef}
              type="file"
              accept=".csv,text/csv"
              className="hidden"
              onChange={(e) => {
                const file = e.target.files?.[0];
                if (file) handleUploadCsv(file);
              }}
            />
            <button
              type="button"
              disabled={anyBusy}
              onClick={() => fileInputRef.current?.click()}
              className="inline-flex items-center gap-1.5 rounded-lg bg-cyan-600 px-3.5 py-1.5 text-xs font-bold text-white transition hover:bg-cyan-500 disabled:opacity-40"
            >
              <Upload className="h-3.5 w-3.5" />
              {busyTask === 'csv' ? 'আপলোড হচ্ছে...' : 'CSV ফাইল আপলোড করুন'}
            </button>
          </div>
        </div>

        {snapshot.custom_csv_info && (
          <div className="mt-3 flex flex-wrap items-center justify-between gap-2 rounded-lg border border-emerald-500/30 bg-emerald-500/10 px-3 py-2 text-xs text-emerald-100">
            <span>
              <strong>লোডকৃত কাস্টম CSV:</strong> {snapshot.custom_csv_info.filename} ·{' '}
              <span className="tabular-nums">{snapshot.custom_csv_info.bars_loaded}টি বার</span> (
              {snapshot.custom_csv_info.start_timestamp} → {snapshot.custom_csv_info.end_timestamp}) ·
              দাম রেঞ্জ ${snapshot.custom_csv_info.min_close}–${snapshot.custom_csv_info.max_close}
            </span>
            <span className="rounded-full bg-emerald-500/20 px-2.5 py-0.5 text-[11px] font-semibold">
              {snapshot.custom_csv_info.walk_forward_ready
                ? 'Walk-Forward প্রস্তুত'
                : 'শুধু ব্যাকটেস্ট (< ২৬০ বার)'}
            </span>
          </div>
        )}
      </div>

      {/* Main Lab Controls */}
      <div className="rounded-xl border border-slate-800 bg-[#111827] p-4">
        <div className="flex flex-wrap items-start justify-between gap-3">
          <div>
            <h2 className="flex items-center gap-2 text-sm font-bold text-white">
              <FlaskConical className="h-4 w-4 text-violet-400" />
              ব্যাকটেস্ট, ৪-বেসলাইন তুলনা, Walk-Forward ও Monte Carlo ল্যাব
            </h2>
            <p className="mt-1 text-xs text-slate-400">
              আগে ৪টি বেসলাইন তুলনা করুন এবং Monte Carlo টেইল-রিস্ক দেখুন; তারপর RL এক্সপেরিমেন্টের
              Walk-Forward গেট যাচাই করুন। Look-ahead bias রোধে অর্ডার পরের বারের Open দামে ফিল হয়।
            </p>
          </div>
          <button
            type="button"
            disabled={anyBusy}
            onClick={() => handleRunWalkForward('rl_sandbox')}
            className="inline-flex items-center gap-1.5 rounded-lg border border-violet-500/50 bg-violet-500/20 px-3 py-1.5 text-xs font-bold text-violet-200 transition hover:bg-violet-500/30 disabled:opacity-40"
          >
            <Layers className="h-3.5 w-3.5" />
            দ্রুত RL Walk-Forward গেট পরীক্ষা
          </button>
        </div>

        <div className="mt-4 grid grid-cols-2 gap-3 sm:grid-cols-3 lg:grid-cols-7">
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

          <div className="col-span-2 sm:col-span-1 lg:col-span-2">
            <label className="mb-1 block text-[11px] text-slate-400">স্ট্র্যাটেজি / মডেল</label>
            <select
              value={strategyId}
              onChange={(e) => setStrategyId(e.target.value as StrategyId)}
              className="w-full rounded-lg border border-slate-700 bg-[#0b1120] px-2.5 py-2 text-xs text-white"
            >
              <option value="sma_crossover">বেসলাইন ১: SMA ক্রসওভার (10/30)</option>
              <option value="rsi_mean_reversion">বেসলাইন ২: RSI মিন-রিভার্শন (14)</option>
              <option value="macd_trend">বেসলাইন ৩: MACD ট্রেন্ড + ATR সাইজিং</option>
              <option value="bollinger_reversion">বেসলাইন ৪: বলিঞ্জার ব্যান্ড (20, 2σ) + ATR</option>
              <option value="rl_sandbox">RL এক্সপেরিমেন্ট: Q-Learning স্যান্ডবক্স</option>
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
            <label className="mb-1 block text-[11px] text-slate-400">ফি / স্লিপেজ (bps)</label>
            <div className="flex gap-1.5">
              <input
                type="number"
                min={0}
                max={100}
                value={feeBps}
                onChange={(e) => setFeeBps(Number(e.target.value))}
                title="Commission Fee (bps)"
                className="w-1/2 rounded-lg border border-slate-700 bg-[#0b1120] px-2 py-2 text-xs tabular-nums text-white"
              />
              <input
                type="number"
                min={0}
                max={100}
                value={slippageBps}
                onChange={(e) => setSlippageBps(Number(e.target.value))}
                title="Slippage (bps)"
                className="w-1/2 rounded-lg border border-slate-700 bg-[#0b1120] px-2 py-2 text-xs tabular-nums text-white"
              />
            </div>
          </div>

          <div>
            <label className="mb-1 block text-[11px] text-slate-400">WF ফোল্ড / RL এপি.</label>
            <div className="flex gap-1.5">
              <input
                type="number"
                min={2}
                max={6}
                value={nFolds}
                onChange={(e) => setNFolds(Number(e.target.value))}
                className="w-1/2 rounded-lg border border-slate-700 bg-[#0b1120] px-2 py-2 text-xs tabular-nums text-white"
              />
              <input
                type="number"
                min={5}
                max={80}
                value={rlEpisodes}
                onChange={(e) => setRlEpisodes(Number(e.target.value))}
                className="w-1/2 rounded-lg border border-slate-700 bg-[#0b1120] px-2 py-2 text-xs tabular-nums text-white"
              />
            </div>
          </div>

          <div>
            <label className="mb-1 block text-[11px] text-slate-400">Monte Carlo পাথ</label>
            <select
              value={mcSimulations}
              onChange={(e) => setMcSimulations(Number(e.target.value))}
              className="w-full rounded-lg border border-slate-700 bg-[#0b1120] px-2.5 py-2 text-xs tabular-nums text-white"
            >
              <option value={250}>২৫০ সিমুলেশন</option>
              <option value={500}>৫০০ (ডিফল্ট)</option>
              <option value={1000}>১,০০০ স্ট্রেস</option>
            </select>
          </div>
        </div>

        <div className="mt-4 flex flex-wrap gap-2.5">
          <button
            type="button"
            disabled={anyBusy}
            onClick={handleRunBacktest}
            className="inline-flex items-center gap-1.5 rounded-lg bg-cyan-600 px-3.5 py-2 text-xs font-bold text-white transition hover:bg-cyan-500 disabled:opacity-40"
          >
            <Play className="h-3.5 w-3.5" />
            {busyTask === 'bt' ? 'ব্যাকটেস্ট চলছে...' : 'ব্যাকটেস্ট চালান'}
          </button>

          <button
            type="button"
            disabled={anyBusy}
            onClick={handleCompareBaselines}
            className="inline-flex items-center gap-1.5 rounded-lg bg-emerald-600 px-3.5 py-2 text-xs font-bold text-white transition hover:bg-emerald-500 disabled:opacity-40"
          >
            <BarChart3 className="h-3.5 w-3.5" />
            {busyTask === 'compare' ? 'তুলনা হচ্ছে...' : '৪টি বেসলাইন তুলনা করুন'}
          </button>

          <button
            type="button"
            disabled={anyBusy}
            onClick={() => handleRunWalkForward()}
            className="inline-flex items-center gap-1.5 rounded-lg bg-violet-600 px-3.5 py-2 text-xs font-bold text-white transition hover:bg-violet-500 disabled:opacity-40"
          >
            <Layers className="h-3.5 w-3.5" />
            {busyTask === 'wf' ? 'Walk-Forward চলছে...' : 'Walk-Forward যাচাইকরণ'}
          </button>

          <button
            type="button"
            disabled={anyBusy}
            onClick={handleRunMonteCarlo}
            className="inline-flex items-center gap-1.5 rounded-lg bg-amber-600 px-3.5 py-2 text-xs font-bold text-white transition hover:bg-amber-500 disabled:opacity-40"
          >
            <Activity className="h-3.5 w-3.5" />
            {busyTask === 'mc' ? 'Monte Carlo চলছে...' : 'Monte Carlo স্ট্রেস টেস্ট'}
          </button>
        </div>
      </div>

      {/* 4-Baseline Comparison Table */}
      {compareResult && (
        <div className="rounded-xl border border-slate-800 bg-[#111827] p-4 space-y-3">
          <div className="flex flex-wrap items-center justify-between gap-2">
            <div>
              <h3 className="text-sm font-bold text-white">
                ৪টি বেসলাইন স্ট্র্যাটেজির তুলনামূলক রিপোর্ট ({compareResult.symbol})
              </h3>
              <p className="text-xs text-slate-400">
                {compareResult.bars_tested}টি বার · ফি {compareResult.fee_bps} bps · স্লিপেজ{' '}
                {compareResult.slippage_bps} bps
              </p>
            </div>
            <span className="rounded-full bg-slate-800 px-3 py-1 text-xs tabular-nums text-slate-300">
              Buy &amp; Hold বেঞ্চমার্ক: {compareResult.benchmark_buy_hold_pct >= 0 ? '+' : ''}
              {compareResult.benchmark_buy_hold_pct.toFixed(2)}%
            </span>
          </div>

          <div className="overflow-x-auto rounded-lg border border-slate-800">
            <table className="w-full text-left text-xs">
              <thead className="bg-[#0b1120] text-[11px] text-slate-400">
                <tr>
                  <th className="px-3 py-2">বেসলাইন স্ট্র্যাটেজি</th>
                  <th className="px-3 py-2">নিট রিটার্ন</th>
                  <th className="px-3 py-2">গ্রস রিটার্ন</th>
                  <th className="px-3 py-2">খরচ (ড্র্যাগ)</th>
                  <th className="px-3 py-2">সর্বোচ্চ DD</th>
                  <th className="px-3 py-2">Sharpe</th>
                  <th className="px-3 py-2">উইন রেট</th>
                  <th className="px-3 py-2">ট্রেড</th>
                </tr>
              </thead>
              <tbody className="divide-y divide-slate-800/80 tabular-nums">
                {compareResult.rows.map((r) => (
                  <tr key={r.strategy_id} className="hover:bg-slate-800/40">
                    <td className="px-3 py-2 font-semibold text-white">{r.name_bn}</td>
                    <td
                      className={`px-3 py-2 font-bold ${
                        r.net_return_pct >= 0 ? 'text-emerald-400' : 'text-rose-400'
                      }`}
                    >
                      {r.net_return_pct >= 0 ? '+' : ''}
                      {r.net_return_pct.toFixed(2)}%
                    </td>
                    <td className="px-3 py-2 text-slate-300">
                      {r.gross_return_pct >= 0 ? '+' : ''}
                      {r.gross_return_pct.toFixed(2)}%
                    </td>
                    <td className="px-3 py-2 text-amber-300">{r.cost_drag_pct.toFixed(2)}%</td>
                    <td className="px-3 py-2 text-rose-300">{r.max_drawdown_pct.toFixed(2)}%</td>
                    <td className="px-3 py-2 font-semibold text-cyan-300">
                      {r.sharpe_ratio.toFixed(2)}
                    </td>
                    <td className="px-3 py-2 text-slate-300">{r.win_rate_pct.toFixed(1)}%</td>
                    <td className="px-3 py-2 text-slate-300">{r.total_trades}</td>
                  </tr>
                ))}
              </tbody>
            </table>
          </div>
          <p className="text-[11px] text-slate-400">{compareResult.note_bn}</p>
        </div>
      )}

      {/* Monte Carlo Stress Test Panel */}
      {mcResult && (
        <div className="rounded-xl border border-amber-500/30 bg-[#111827] p-4 space-y-4">
          <div className="flex flex-wrap items-center justify-between gap-2">
            <div>
              <h3 className="text-sm font-bold text-white">
                Monte Carlo টেইল-রিস্ক ও স্ট্রেস টেস্ট ({mcResult.strategy_id} · {mcResult.symbol})
              </h3>
              <p className="mt-0.5 text-xs text-slate-300">{mcResult.interpretation_bn}</p>
            </div>
            <span className="rounded-full border border-amber-500/40 bg-amber-500/15 px-3 py-1 text-xs font-semibold tabular-nums text-amber-200">
              {mcResult.simulations} সিমুলেটেড পাথ ({mcResult.closed_trades_sampled} ক্লোজড ট্রেড)
            </span>
          </div>

          <div className="grid grid-cols-2 gap-2.5 sm:grid-cols-3 lg:grid-cols-6">
            <MetricBox
              label="খারাপ ৫% কেস (P5)"
              value={`${mcResult.p5_return_pct >= 0 ? '+' : ''}${mcResult.p5_return_pct.toFixed(2)}%`}
              accent={mcResult.p5_return_pct < 0 ? 'rose' : 'emerald'}
            />
            <MetricBox
              label="মিডিয়ান রিটার্ন (P50)"
              value={`${mcResult.p50_return_pct >= 0 ? '+' : ''}${mcResult.p50_return_pct.toFixed(2)}%`}
              accent={mcResult.p50_return_pct >= 0 ? 'emerald' : 'rose'}
            />
            <MetricBox
              label="ভালো ৫% কেস (P95)"
              value={`${mcResult.p95_return_pct >= 0 ? '+' : ''}${mcResult.p95_return_pct.toFixed(2)}%`}
              accent="emerald"
            />
            <MetricBox
              label="৯৫% সর্বোচ্চ ড্রডাউন"
              value={`${mcResult.p95_worst_drawdown_pct.toFixed(2)}%`}
              accent={mcResult.p95_worst_drawdown_pct >= mcResult.kill_switch_limit_pct ? 'rose' : 'amber'}
            />
            <MetricBox
              label="লোকসানের সম্ভাবনা"
              value={`${mcResult.prob_loss_pct.toFixed(1)}%`}
              accent={mcResult.prob_loss_pct > 45 ? 'rose' : 'default'}
            />
            <MetricBox
              label={`কিল-সুইচ ঝুঁকি (≥${mcResult.kill_switch_limit_pct}%)`}
              value={`${mcResult.prob_kill_switch_breach_pct.toFixed(1)}%`}
              accent={mcResult.prob_kill_switch_breach_pct >= 20 ? 'rose' : 'emerald'}
            />
          </div>

          <div className="grid grid-cols-1 gap-4 lg:grid-cols-2">
            {/* Percentile Fan Chart */}
            <div className="rounded-lg border border-slate-800 bg-[#0b1120] p-3">
              <div className="mb-2 text-xs font-semibold text-slate-300">
                ইকুইটি ফ্যান চার্ট (P95 / মিডিয়ান P50 / খারাপ P5)
              </div>
              <div className="h-56 w-full">
                <ResponsiveContainer width="100%" height="100%">
                  <LineChart data={mcResult.percentile_paths}>
                    <CartesianGrid strokeDasharray="3 3" stroke="#1e293b" />
                    <XAxis dataKey="trade" stroke="#64748b" tick={{ fontSize: 11 }} />
                    <YAxis
                      stroke="#64748b"
                      tick={{ fontSize: 11 }}
                      domain={['auto', 'auto']}
                      width={60}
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
                    <Legend wrapperStyle={{ fontSize: '11px' }} />
                    <Line type="monotone" dataKey="p95" name="P95 (ভালো)" stroke="#10b981" dot={false} strokeWidth={1.8} isAnimationActive={false} />
                    <Line type="monotone" dataKey="p50" name="P50 (মিডিয়ান)" stroke="#06b6d4" dot={false} strokeWidth={2.2} isAnimationActive={false} />
                    <Line type="monotone" dataKey="p5" name="P5 (খারাপ ৫%)" stroke="#f43f5e" dot={false} strokeWidth={2} isAnimationActive={false} />
                  </LineChart>
                </ResponsiveContainer>
              </div>
            </div>

            {/* Return Distribution Histogram */}
            <div className="rounded-lg border border-slate-800 bg-[#0b1120] p-3">
              <div className="mb-2 text-xs font-semibold text-slate-300">
                চূড়ান্ত রিটার্ন ডিস্ট্রিবিউশন (হিস্টোগ্রাম)
              </div>
              <div className="h-56 w-full">
                <ResponsiveContainer width="100%" height="100%">
                  <BarChart data={mcResult.return_histogram}>
                    <CartesianGrid strokeDasharray="3 3" stroke="#1e293b" />
                    <XAxis dataKey="range" stroke="#64748b" tick={{ fontSize: 10 }} interval={1} />
                    <YAxis stroke="#64748b" tick={{ fontSize: 11 }} width={36} />
                    <Tooltip
                      contentStyle={{
                        backgroundColor: '#0f172a',
                        border: '1px solid #334155',
                        borderRadius: '10px',
                        fontSize: '12px',
                      }}
                    />
                    <Bar dataKey="count" name="সিমুলেশন সংখ্যা" fill="#f59e0b" radius={[4, 4, 0, 0]} isAnimationActive={false} />
                  </BarChart>
                </ResponsiveContainer>
              </div>
            </div>
          </div>

          <p className="rounded-lg border border-amber-500/25 bg-amber-500/10 p-2.5 text-[11px] text-amber-200">
            {mcResult.disclaimer_bn}
          </p>
        </div>
      )}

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
