import React from 'react';
import {
  Bot,
  FlaskConical,
  Pause,
  Play,
  RotateCcw,
  SkipForward,
  Sliders,
} from 'lucide-react';
import type { DashboardSnapshot, StrategyId, SymbolId } from '../types/trading';

interface ControlPanelProps {
  snapshot: DashboardSnapshot;
  busy: boolean;
  onStart: () => void;
  onPause: () => void;
  onStep: () => void;
  onReset: () => void;
  onConfigChange: (patch: {
    symbol?: SymbolId;
    strategy_id?: StrategyId;
    tick_interval_seconds?: number;
    fee_bps?: number;
    slippage_bps?: number;
  }) => void;
  onOpenLab: () => void;
}

const PROMOTION_BADGE: Record<string, { text: string; cls: string }> = {
  BASELINE_READY: {
    text: 'বেসলাইন প্রস্তুত',
    cls: 'bg-emerald-500/15 text-emerald-300 border-emerald-500/40',
  },
  PAPER_ELIGIBLE: {
    text: 'পেপার-অনুমোদিত (WF পাস)',
    cls: 'bg-cyan-500/15 text-cyan-300 border-cyan-500/40',
  },
  UNVERIFIED: {
    text: 'যাচাই বাকি (ব্লক)',
    cls: 'bg-amber-500/15 text-amber-300 border-amber-500/40',
  },
  FAILED_GATE: {
    text: 'গেট ব্যর্থ (ব্লক)',
    cls: 'bg-rose-500/15 text-rose-300 border-rose-500/40',
  },
};

export const ControlPanel: React.FC<ControlPanelProps> = ({
  snapshot,
  busy,
  onStart,
  onPause,
  onStep,
  onReset,
  onConfigChange,
  onOpenLab,
}) => {
  const isRunning = snapshot.worker_status === 'RUNNING';
  const isHalted = snapshot.worker_status === 'HALTED';

  return (
    <div className="space-y-4">
      {/* Paper simulation playback controls */}
      <div className="rounded-xl border border-slate-800 bg-[#111827] p-4">
        <div className="mb-3 flex items-center justify-between">
          <h2 className="flex items-center gap-2 text-sm font-bold text-white">
            <Sliders className="h-4 w-4 text-cyan-400" />
            পেপার-ট্রেডিং কন্ট্রোল
          </h2>
          <span className="text-xs text-slate-400 tabular-nums">
            ধাপ (Tick): {snapshot.tick_count}
          </span>
        </div>

        <div className="grid grid-cols-2 gap-2">
          {!isRunning ? (
            <button
              type="button"
              disabled={busy || isHalted}
              onClick={onStart}
              className="inline-flex items-center justify-center gap-1.5 rounded-lg bg-emerald-600 px-3 py-2 text-xs font-bold text-white transition hover:bg-emerald-500 disabled:cursor-not-allowed disabled:opacity-40"
            >
              <Play className="h-4 w-4" />
              চালু করুন
            </button>
          ) : (
            <button
              type="button"
              disabled={busy}
              onClick={onPause}
              className="inline-flex items-center justify-center gap-1.5 rounded-lg bg-amber-600 px-3 py-2 text-xs font-bold text-white transition hover:bg-amber-500 disabled:opacity-40"
            >
              <Pause className="h-4 w-4" />
              বিরতি দিন
            </button>
          )}

          <button
            type="button"
            disabled={busy || isHalted}
            onClick={onStep}
            className="inline-flex items-center justify-center gap-1.5 rounded-lg border border-cyan-500/40 bg-cyan-500/15 px-3 py-2 text-xs font-bold text-cyan-200 transition hover:bg-cyan-500/25 disabled:cursor-not-allowed disabled:opacity-40"
          >
            <SkipForward className="h-4 w-4" />
            ১ ধাপ চালান
          </button>

          <button
            type="button"
            disabled={busy}
            onClick={onReset}
            className="col-span-2 inline-flex items-center justify-center gap-1.5 rounded-lg border border-slate-700 bg-slate-800/80 px-3 py-2 text-xs font-semibold text-slate-200 transition hover:bg-slate-700 disabled:opacity-40"
          >
            <RotateCcw className="h-3.5 w-3.5" />
            পেপার অ্যাকাউন্ট রিসেট ($10,000) — অডিট লগ অক্ষত থাকবে
          </button>
        </div>

        {/* Symbol & Speed */}
        <div className="mt-4 space-y-3 border-t border-slate-800 pt-3">
          <div>
            <label className="mb-1 block text-xs font-medium text-slate-300">
              সিমুলেটেড মার্কেট ডেটাসেট
            </label>
            <select
              disabled={busy}
              value={snapshot.symbol}
              onChange={(e) => onConfigChange({ symbol: e.target.value as SymbolId })}
              className="w-full rounded-lg border border-slate-700 bg-[#0b1120] px-3 py-2 text-xs text-slate-100 focus:border-cyan-500 focus:outline-none"
            >
              {snapshot.available_symbols.map((s) => (
                <option key={s.id} value={s.id}>
                  {s.name_bn}
                </option>
              ))}
            </select>
            <p className="mt-1 text-[11px] text-slate-400">
              {snapshot.available_symbols.find((s) => s.id === snapshot.symbol)?.profile_bn}
            </p>
          </div>

          <div className="grid grid-cols-3 gap-2">
            <div>
              <label className="mb-1 block text-[11px] text-slate-400">গতি (সে.)</label>
              <select
                disabled={busy}
                value={snapshot.tick_interval_seconds}
                onChange={(e) =>
                  onConfigChange({ tick_interval_seconds: Number(e.target.value) })
                }
                className="w-full rounded-lg border border-slate-700 bg-[#0b1120] px-2 py-1.5 text-xs text-slate-100"
              >
                <option value={0.5}>0.5s (দ্রুত)</option>
                <option value={1}>1.0s</option>
                <option value={2}>2.0s (ডিফল্ট)</option>
                <option value={5}>5.0s (ধীর)</option>
              </select>
            </div>
            <div>
              <label className="mb-1 block text-[11px] text-slate-400">ফি (bps)</label>
              <input
                type="number"
                min={0}
                max={100}
                step={1}
                value={snapshot.fee_bps}
                onChange={(e) => onConfigChange({ fee_bps: Number(e.target.value) })}
                className="w-full rounded-lg border border-slate-700 bg-[#0b1120] px-2 py-1.5 text-xs tabular-nums text-slate-100"
              />
            </div>
            <div>
              <label className="mb-1 block text-[11px] text-slate-400">স্লিপেজ (bps)</label>
              <input
                type="number"
                min={0}
                max={100}
                step={1}
                value={snapshot.slippage_bps}
                onChange={(e) => onConfigChange({ slippage_bps: Number(e.target.value) })}
                className="w-full rounded-lg border border-slate-700 bg-[#0b1120] px-2 py-1.5 text-xs tabular-nums text-slate-100"
              />
            </div>
          </div>
        </div>
      </div>

      {/* Strategy selector (Baseline first, RL strictly gated) */}
      <div className="rounded-xl border border-slate-800 bg-[#111827] p-4">
        <div className="mb-3 flex items-center justify-between">
          <h2 className="flex items-center gap-2 text-sm font-bold text-white">
            <Bot className="h-4 w-4 text-violet-400" />
            স্ট্র্যাটেজি ও RL এজেন্ট স্ট্যাটাস
          </h2>
        </div>

        <div className="space-y-2.5">
          {snapshot.strategies.map((st) => {
            const active = snapshot.active_strategy === st.id;
            const badge = PROMOTION_BADGE[st.promotion_status] || PROMOTION_BADGE.UNVERIFIED;
            return (
              <div
                key={st.id}
                className={`rounded-lg border p-3 transition ${
                  active
                    ? 'border-cyan-500/60 bg-cyan-500/10'
                    : 'border-slate-800 bg-[#0b1120]/70 hover:border-slate-700'
                }`}
              >
                <div className="flex flex-wrap items-center justify-between gap-2">
                  <div className="text-xs font-bold text-slate-100">{st.name_bn}</div>
                  <span
                    className={`rounded-full border px-2 py-0.5 text-[10px] font-semibold ${badge.cls}`}
                  >
                    {badge.text}
                  </span>
                </div>
                <p className="mt-1 text-[11px] leading-relaxed text-slate-400">
                  {st.last_validation_summary_bn || st.description_bn}
                </p>

                <div className="mt-2 flex items-center justify-between gap-2">
                  {st.paper_usable ? (
                    <button
                      type="button"
                      disabled={busy || active}
                      onClick={() => onConfigChange({ strategy_id: st.id })}
                      className={`rounded-md px-2.5 py-1 text-[11px] font-semibold transition ${
                        active
                          ? 'bg-cyan-500/20 text-cyan-300'
                          : 'bg-slate-800 text-slate-200 hover:bg-slate-700'
                      }`}
                    >
                      {active ? 'বর্তমানে সক্রিয়' : 'পেপারে নির্বাচন করুন'}
                    </button>
                  ) : (
                    <button
                      type="button"
                      onClick={onOpenLab}
                      className="inline-flex items-center gap-1 rounded-md bg-amber-500/20 px-2.5 py-1 text-[11px] font-semibold text-amber-200 hover:bg-amber-500/30"
                    >
                      <FlaskConical className="h-3 w-3" />
                      আগে Walk-Forward যাচাই করুন →
                    </button>
                  )}
                  <span className="text-[10px] text-slate-500">লাইভ: বন্ধ</span>
                </div>
              </div>
            );
          })}
        </div>

        {/* Last signal explanation */}
        {snapshot.last_signal && (
          <div className="mt-3 rounded-lg border border-slate-800 bg-[#0b1120] p-3">
            <div className="flex items-center justify-between text-[11px]">
              <span className="font-semibold text-slate-300">সর্বশেষ সিগন্যাল (Read-Only প্রস্তাব)</span>
              <span
                className={`rounded px-2 py-0.5 font-bold ${
                  snapshot.last_signal.action === 'BUY'
                    ? 'bg-emerald-500/20 text-emerald-300'
                    : snapshot.last_signal.action === 'SELL'
                      ? 'bg-rose-500/20 text-rose-300'
                      : 'bg-slate-700 text-slate-300'
                }`}
              >
                {snapshot.last_signal.action}
              </span>
            </div>
            <p className="mt-1 text-xs text-slate-400">{snapshot.last_signal.reason_bn}</p>
          </div>
        )}
      </div>
    </div>
  );
};
