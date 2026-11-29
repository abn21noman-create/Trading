import React, { useEffect, useState } from 'react';
import {
  AlertOctagon,
  CheckCircle2,
  Lock,
  RefreshCw,
  ShieldAlert,
  WifiOff,
  ZapOff,
} from 'lucide-react';
import type { DashboardSnapshot, RiskLimits } from '../types/trading';

interface RiskMonitorProps {
  snapshot: DashboardSnapshot;
  busy: boolean;
  onSaveLimits: (patch: Partial<RiskLimits>) => Promise<void>;
  onEmergencyStop: () => Promise<void>;
  onResetHalt: () => Promise<void>;
  onSimulateFault: (fault: 'stale_data' | 'api_error') => Promise<void>;
}

export const RiskMonitor: React.FC<RiskMonitorProps> = ({
  snapshot,
  busy,
  onSaveLimits,
  onEmergencyStop,
  onResetHalt,
  onSimulateFault,
}) => {
  const { risk } = snapshot;
  const [form, setForm] = useState({
    max_position_pct: risk.limits.max_position_pct,
    daily_loss_limit_pct: risk.limits.daily_loss_limit_pct,
    max_drawdown_limit_pct: risk.limits.max_drawdown_limit_pct,
    max_data_stale_seconds: risk.limits.max_data_stale_seconds,
    max_consecutive_errors: risk.limits.max_consecutive_errors,
  });

  useEffect(() => {
    setForm({
      max_position_pct: risk.limits.max_position_pct,
      daily_loss_limit_pct: risk.limits.daily_loss_limit_pct,
      max_drawdown_limit_pct: risk.limits.max_drawdown_limit_pct,
      max_data_stale_seconds: risk.limits.max_data_stale_seconds,
      max_consecutive_errors: risk.limits.max_consecutive_errors,
    });
  }, [risk.limits]);

  const handleSubmit = async (e: React.FormEvent) => {
    e.preventDefault();
    await onSaveLimits(form);
  };

  return (
    <div className="space-y-4">
      {/* Architecture Banner */}
      <div className="rounded-xl border border-cyan-500/30 bg-cyan-500/10 p-4 text-xs text-cyan-100">
        <div className="font-bold text-cyan-200">
          স্বাধীন ঝুঁকি ইঞ্জিন (Agent থেকে সম্পূর্ণ আলাদা স্তর)
        </div>
        <p className="mt-1 leading-relaxed text-cyan-100/85">
          কোনো বেসলাইন স্ট্র্যাটেজি বা RL এজেন্ট এই সীমাগুলো বদলাতে বা বাইপাস করতে পারে না। প্রতিটি
          প্রস্তাবিত অর্ডার আগে এই ইঞ্জিন দিয়ে যাচাই হয়—সীমা লঙ্ঘন, স্টেল ডেটা বা ধারাবাহিক API ত্রুটিতে
          সিস্টেম স্বয়ংক্রিয়ভাবে বন্ধ হয়ে যায়।
        </p>
      </div>

      {/* Live Checks Grid */}
      <div className="grid grid-cols-1 gap-3 md:grid-cols-2 lg:grid-cols-4">
        {risk.checks.map((c) => {
          const style =
            c.status === 'BREACHED'
              ? 'border-rose-500/50 bg-rose-500/10 text-rose-200'
              : c.status === 'WARN'
                ? 'border-amber-500/40 bg-amber-500/10 text-amber-200'
                : c.status === 'LOCKED'
                  ? 'border-cyan-500/40 bg-cyan-500/10 text-cyan-200'
                  : 'border-slate-800 bg-[#111827] text-slate-200';
          return (
            <div key={c.id} className={`rounded-xl border p-3.5 ${style}`}>
              <div className="flex items-center justify-between text-xs">
                <span className="font-semibold">{c.label_bn}</span>
                {c.status === 'LOCKED' ? (
                  <Lock className="h-4 w-4 text-cyan-400" />
                ) : c.status === 'BREACHED' ? (
                  <AlertOctagon className="h-4 w-4 text-rose-400" />
                ) : (
                  <CheckCircle2 className="h-4 w-4 text-emerald-400" />
                )}
              </div>
              <div className="mt-2 text-lg font-bold tabular-nums">{c.current_value}</div>
              <div className="mt-0.5 text-[11px] opacity-80">সীমা: {c.limit_value}</div>
            </div>
          );
        })}
      </div>

      <div className="grid grid-cols-1 gap-4 lg:grid-cols-2">
        {/* Risk Limits Editor */}
        <form
          onSubmit={handleSubmit}
          className="rounded-xl border border-slate-800 bg-[#111827] p-4"
        >
          <h3 className="flex items-center gap-2 text-sm font-bold text-white">
            <ShieldAlert className="h-4 w-4 text-cyan-400" />
            ঝুঁকির সীমা কনফিগার করুন
          </h3>
          <p className="mt-1 text-xs text-slate-400">
            পরিবর্তনগুলো SQLite ডাটাবেসে সংরক্ষিত হয় এবং অডিট লগে রেকর্ড থাকে।
          </p>

          <div className="mt-4 grid grid-cols-1 gap-3 sm:grid-cols-2">
            <div>
              <label className="mb-1 block text-xs text-slate-300">
                সর্বোচ্চ পজিশন সীমা (% ইকুইটি)
              </label>
              <input
                type="number"
                min={1}
                max={50}
                step={1}
                value={form.max_position_pct}
                onChange={(e) => setForm({ ...form, max_position_pct: Number(e.target.value) })}
                className="w-full rounded-lg border border-slate-700 bg-[#0b1120] px-3 py-2 text-xs tabular-nums text-white"
              />
            </div>

            <div>
              <label className="mb-1 block text-xs text-slate-300">
                লিভারেজ (হার্ড-লকড বন্ধ)
              </label>
              <div className="flex items-center justify-between rounded-lg border border-cyan-500/30 bg-cyan-500/10 px-3 py-2 text-xs font-semibold text-cyan-200">
                <span>1.0x (বন্ধ · শর্ট নিষিদ্ধ)</span>
                <Lock className="h-3.5 w-3.5" />
              </div>
            </div>

            <div>
              <label className="mb-1 block text-xs text-slate-300">
                দৈনিক ক্ষতি সীমা (%) → অটো-স্টপ
              </label>
              <input
                type="number"
                min={0.5}
                max={20}
                step={0.5}
                value={form.daily_loss_limit_pct}
                onChange={(e) => setForm({ ...form, daily_loss_limit_pct: Number(e.target.value) })}
                className="w-full rounded-lg border border-slate-700 bg-[#0b1120] px-3 py-2 text-xs tabular-nums text-white"
              />
            </div>

            <div>
              <label className="mb-1 block text-xs text-slate-300">
                সর্বোচ্চ ড্রডাউন কিল সুইচ (%)
              </label>
              <input
                type="number"
                min={1}
                max={35}
                step={0.5}
                value={form.max_drawdown_limit_pct}
                onChange={(e) =>
                  setForm({ ...form, max_drawdown_limit_pct: Number(e.target.value) })
                }
                className="w-full rounded-lg border border-slate-700 bg-[#0b1120] px-3 py-2 text-xs tabular-nums text-white"
              />
            </div>

            <div>
              <label className="mb-1 block text-xs text-slate-300">
                স্টেল ডেটা সময়সীমা (সেকেন্ড)
              </label>
              <input
                type="number"
                min={5}
                max={300}
                step={5}
                value={form.max_data_stale_seconds}
                onChange={(e) =>
                  setForm({ ...form, max_data_stale_seconds: Number(e.target.value) })
                }
                className="w-full rounded-lg border border-slate-700 bg-[#0b1120] px-3 py-2 text-xs tabular-nums text-white"
              />
            </div>

            <div>
              <label className="mb-1 block text-xs text-slate-300">
                সর্বোচ্চ ধারাবাহিক API ত্রুটি
              </label>
              <input
                type="number"
                min={1}
                max={10}
                step={1}
                value={form.max_consecutive_errors}
                onChange={(e) =>
                  setForm({ ...form, max_consecutive_errors: Number(e.target.value) })
                }
                className="w-full rounded-lg border border-slate-700 bg-[#0b1120] px-3 py-2 text-xs tabular-nums text-white"
              />
            </div>
          </div>

          <button
            type="submit"
            disabled={busy}
            className="mt-4 w-full rounded-lg bg-cyan-600 px-4 py-2 text-xs font-bold text-white transition hover:bg-cyan-500 disabled:opacity-40"
          >
            ঝুঁকির সীমা সংরক্ষণ করুন
          </button>
        </form>

        {/* Interactive Safety Drills */}
        <div className="rounded-xl border border-slate-800 bg-[#111827] p-4">
          <h3 className="flex items-center gap-2 text-sm font-bold text-white">
            <AlertOctagon className="h-4 w-4 text-rose-400" />
            নিরাপত্তা ও কিল-সুইচ পরীক্ষা (Safety Drill)
          </h3>
          <p className="mt-1 text-xs leading-relaxed text-slate-400">
            বাস্তব ঝুঁকির আগেই নিরাপদভাবে যাচাই করে দেখুন—ডেটা বন্ধ হলে বা API ব্যর্থ হলে অটো-স্টপ
            আসলেই কাজ করে কিনা। প্রতিটি পরীক্ষা অডিট লগে রেকর্ড হবে।
          </p>

          <div className="mt-4 space-y-2.5">
            <button
              type="button"
              disabled={busy}
              onClick={() => onSimulateFault('stale_data')}
              className="flex w-full items-center justify-between rounded-lg border border-amber-500/35 bg-amber-500/10 px-3.5 py-2.5 text-left text-xs font-semibold text-amber-200 transition hover:bg-amber-500/20 disabled:opacity-40"
            >
              <span className="flex items-center gap-2">
                <WifiOff className="h-4 w-4 shrink-0" />
                স্টেল ডেটা পরীক্ষা করুন (Simulate Stale Data Auto-Stop)
              </span>
              <span className="text-[11px] opacity-80">টেস্ট</span>
            </button>

            <button
              type="button"
              disabled={busy}
              onClick={() => onSimulateFault('api_error')}
              className="flex w-full items-center justify-between rounded-lg border border-orange-500/35 bg-orange-500/10 px-3.5 py-2.5 text-left text-xs font-semibold text-orange-200 transition hover:bg-orange-500/20 disabled:opacity-40"
            >
              <span className="flex items-center gap-2">
                <ZapOff className="h-4 w-4 shrink-0" />
                API ত্রুটি পরীক্ষা করুন (Simulate Consecutive API Errors)
              </span>
              <span className="text-[11px] opacity-80">টেস্ট</span>
            </button>

            <button
              type="button"
              disabled={busy}
              onClick={onEmergencyStop}
              className="flex w-full items-center justify-between rounded-lg bg-rose-600/90 px-3.5 py-2.5 text-left text-xs font-bold text-white transition hover:bg-rose-500 disabled:opacity-40"
            >
              <span className="flex items-center gap-2">
                <AlertOctagon className="h-4 w-4 shrink-0" />
                ম্যানুয়াল জরুরি স্টপ (সব বন্ধ + পেপার পজিশন ক্লোজ)
              </span>
              <span className="text-[11px]">KILL</span>
            </button>

            {(risk.emergency_stop_active || risk.auto_stopped) && (
              <div className="mt-3 rounded-lg border border-emerald-500/35 bg-emerald-500/10 p-3">
                <div className="text-xs font-bold text-emerald-300">
                  বর্তমান হ্যাল্ট: {risk.halt_code}
                </div>
                <p className="mt-1 text-xs text-slate-300">{risk.halt_reason_bn}</p>
                <button
                  type="button"
                  disabled={busy}
                  onClick={onResetHalt}
                  className="mt-2.5 inline-flex items-center gap-1.5 rounded-lg bg-emerald-600 px-3 py-1.5 text-xs font-bold text-white hover:bg-emerald-500 disabled:opacity-40"
                >
                  <RefreshCw className="h-3.5 w-3.5" />
                  পর্যালোচনা সম্পন্ন — হ্যাল্ট রিসেট করুন
                </button>
              </div>
            )}
          </div>
        </div>
      </div>
    </div>
  );
};
