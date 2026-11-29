import React from 'react';
import {
  Activity,
  AlertOctagon,
  BookOpen,
  FlaskConical,
  LayoutDashboard,
  Lock,
  ScrollText,
  ShieldAlert,
  ShieldCheck,
} from 'lucide-react';
import type { DashboardSnapshot } from '../types/trading';

export type TabKey = 'overview' | 'risk' | 'lab' | 'logs' | 'safety';

interface HeaderBarProps {
  snapshot: DashboardSnapshot;
  activeTab: TabKey;
  onSelectTab: (tab: TabKey) => void;
  onEmergencyStop: () => void;
  busy: boolean;
}

const TABS: Array<{ key: TabKey; label: string; icon: React.ReactNode }> = [
  { key: 'overview', label: 'ড্যাশবোর্ড', icon: <LayoutDashboard className="h-4 w-4" /> },
  { key: 'risk', label: 'ঝুঁকি ইঞ্জিন', icon: <ShieldAlert className="h-4 w-4" /> },
  { key: 'lab', label: 'ব্যাকটেস্ট ও RL ল্যাব', icon: <FlaskConical className="h-4 w-4" /> },
  { key: 'logs', label: 'ট্রেড ও অডিট লগ', icon: <ScrollText className="h-4 w-4" /> },
  { key: 'safety', label: 'নিরাপত্তা ও বাংলাদেশ গাইড', icon: <BookOpen className="h-4 w-4" /> },
];

export const HeaderBar: React.FC<HeaderBarProps> = ({
  snapshot,
  activeTab,
  onSelectTab,
  onEmergencyStop,
  busy,
}) => {
  const statusBadge =
    snapshot.worker_status === 'RUNNING'
      ? {
          cls: 'bg-emerald-500/15 text-emerald-300 border-emerald-500/40',
          dot: 'bg-emerald-400 animate-pulse',
          text: 'সিমুলেশন চলছে',
        }
      : snapshot.worker_status === 'HALTED'
        ? {
            cls: 'bg-rose-500/15 text-rose-300 border-rose-500/50',
            dot: 'bg-rose-500',
            text: 'অটো-স্টপ / হ্যাল্ট',
          }
        : {
            cls: 'bg-slate-700/60 text-slate-200 border-slate-600',
            dot: 'bg-amber-400',
            text: 'বিরতি (Paused)',
          };

  return (
    <header className="sticky top-0 z-30 border-b border-slate-800/90 bg-[#0b1120]/95 backdrop-blur">
      {/* Top safety banner */}
      <div className="border-b border-amber-500/20 bg-amber-500/10 px-4 py-1.5 text-center text-xs text-amber-200">
        <span className="font-semibold">নিরাপদ পেপার-ট্রেডিং সিমুলেশন (v1):</span> কোনো বাস্তব ব্রোকার সংযুক্ত নয়, কোনো আসল টাকা ঝুঁকিতে নেই এবং লাভের কোনো নিশ্চয়তা নেই।
      </div>

      <div className="mx-auto max-w-7xl px-4 py-3">
        <div className="flex flex-wrap items-center justify-between gap-3">
          {/* Brand */}
          <div className="flex items-center gap-3">
            <div className="flex h-10 w-10 items-center justify-center rounded-xl bg-cyan-500/15 text-cyan-400 ring-1 ring-cyan-500/30">
              <ShieldCheck className="h-5 w-5" />
            </div>
            <div>
              <div className="flex flex-wrap items-center gap-2">
                <h1 className="text-base font-bold tracking-tight text-white sm:text-lg">
                  ট্রেডিং কন্ট্রোল স্টেশন
                </h1>
                <span className="inline-flex items-center gap-1 rounded-full border border-cyan-500/40 bg-cyan-500/10 px-2.5 py-0.5 text-[11px] font-semibold text-cyan-300">
                  পেপার-অনলি
                </span>
                <button
                  type="button"
                  onClick={() => onSelectTab('safety')}
                  title="কেন লাইভ মোড বন্ধ তা দেখুন"
                  className="inline-flex items-center gap-1 rounded-full border border-slate-700 bg-slate-800/90 px-2.5 py-0.5 text-[11px] font-medium text-slate-300 transition hover:border-amber-500/50 hover:text-amber-200"
                >
                  <Lock className="h-3 w-3 text-amber-400" />
                  লাইভ মোড: লকড
                </button>
              </div>
              <p className="mt-0.5 flex flex-wrap items-center gap-2 text-xs text-slate-400">
                <span className="inline-flex items-center gap-1">
                  <Activity className="h-3 w-3 text-cyan-400" />
                  হার্টবিট: <span className="tabular-nums text-slate-300">{snapshot.worker_heartbeat.replace('T', ' ').replace('Z', ' UTC')}</span>
                </span>
                <span>•</span>
                <span>সিম্বল: <strong className="text-slate-200">{snapshot.symbol}</strong></span>
              </p>
            </div>
          </div>

          {/* Right status + Emergency Stop */}
          <div className="flex flex-wrap items-center gap-2.5">
            <div
              className={`inline-flex items-center gap-2 rounded-lg border px-3 py-1.5 text-xs font-semibold ${statusBadge.cls}`}
            >
              <span className={`h-2 w-2 rounded-full ${statusBadge.dot}`} />
              {statusBadge.text}
            </div>

            <button
              type="button"
              disabled={busy}
              onClick={onEmergencyStop}
              className="inline-flex items-center gap-1.5 rounded-lg bg-rose-600 px-3.5 py-1.5 text-xs font-bold text-white shadow-lg shadow-rose-950/50 transition hover:bg-rose-500 active:scale-[0.99] disabled:opacity-50"
            >
              <AlertOctagon className="h-4 w-4" />
              জরুরি স্টপ
            </button>
          </div>
        </div>

        {/* Halt Alert Bar if halted */}
        {snapshot.worker_status === 'HALTED' && (
          <div className="mt-3 flex flex-wrap items-center justify-between gap-2 rounded-lg border border-rose-500/40 bg-rose-500/15 px-3.5 py-2 text-xs text-rose-100">
            <div className="flex items-center gap-2">
              <AlertOctagon className="h-4 w-4 shrink-0 text-rose-400" />
              <span>
                <strong>সিস্টেম হ্যাল্ট ({snapshot.risk.halt_code}):</strong>{' '}
                {snapshot.risk.halt_reason_bn}
              </span>
            </div>
            <button
              type="button"
              onClick={() => onSelectTab('risk')}
              className="rounded-md bg-rose-500/30 px-2.5 py-1 font-semibold text-white hover:bg-rose-500/50"
            >
              ঝুঁকি ইঞ্জিনে পর্যালোচনা করুন →
            </button>
          </div>
        )}

        {/* Responsive navigation tabs */}
        <nav className="mt-3 -mb-3 flex gap-1 overflow-x-auto pb-0.5">
          {TABS.map((t) => {
            const active = activeTab === t.key;
            return (
              <button
                key={t.key}
                type="button"
                onClick={() => onSelectTab(t.key)}
                className={`inline-flex shrink-0 items-center gap-2 border-b-2 px-3.5 py-2.5 text-xs font-semibold transition sm:text-sm ${
                  active
                    ? 'border-cyan-400 text-cyan-300'
                    : 'border-transparent text-slate-400 hover:border-slate-700 hover:text-slate-200'
                }`}
              >
                {t.icon}
                {t.label}
              </button>
            );
          })}
        </nav>
      </div>
    </header>
  );
};
