import { useCallback, useEffect, useState } from 'react';
import { AlertCircle, CheckCircle2, RefreshCw } from 'lucide-react';
import { api } from './api/client';
import { AuditAndTradesPanel } from './components/AuditAndTradesPanel';
import { ControlPanel } from './components/ControlPanel';
import { EquityChart } from './components/EquityChart';
import { HeaderBar, type TabKey } from './components/HeaderBar';
import { KpiCards } from './components/KpiCards';
import { ModelLabPanel } from './components/ModelLabPanel';
import { RiskMonitor } from './components/RiskMonitor';
import { SafetyCompliancePanel } from './components/SafetyCompliancePanel';
import type { DashboardSnapshot, RiskLimits, StrategyId, SymbolId } from './types/trading';

export default function App() {
  const [snapshot, setSnapshot] = useState<DashboardSnapshot | null>(null);
  const [activeTab, setActiveTab] = useState<TabKey>('overview');
  const [loading, setLoading] = useState(true);
  const [busy, setBusy] = useState(false);
  const [errorMsg, setErrorMsg] = useState<string | null>(null);
  const [noticeMsg, setNoticeMsg] = useState<string | null>(null);

  const showNotice = useCallback((msg: string) => {
    setErrorMsg(null);
    setNoticeMsg(msg);
  }, []);

  const showError = useCallback((msg: string) => {
    setNoticeMsg(null);
    setErrorMsg(msg);
  }, []);

  const fetchSnapshot = useCallback(async () => {
    try {
      const data = await api.getDashboard();
      setSnapshot(data);
    } catch (e) {
      setErrorMsg(`ব্যাকএন্ড সার্ভারের সাথে সংযোগ ব্যর্থ: ${(e as Error).message}`);
    } finally {
      setLoading(false);
    }
  }, []);

  useEffect(() => {
    fetchSnapshot();
  }, [fetchSnapshot]);

  // Poll dashboard state cleanly every 1.5s while running, or every 5s when idle
  useEffect(() => {
    const intervalMs = snapshot?.worker_status === 'RUNNING' ? 1500 : 5000;
    const timer = window.setInterval(() => {
      fetchSnapshot();
    }, intervalMs);
    return () => window.clearInterval(timer);
  }, [fetchSnapshot, snapshot?.worker_status]);

  const runAction = async (fn: () => Promise<DashboardSnapshot>, okMessage?: string) => {
    setBusy(true);
    try {
      const updated = await fn();
      setSnapshot(updated);
      if (okMessage) showNotice(okMessage);
    } catch (e) {
      showError((e as Error).message);
    } finally {
      setBusy(false);
    }
  };

  if (loading && !snapshot) {
    return (
      <div className="flex min-h-screen items-center justify-center bg-[#090e1a] p-6 text-slate-300">
        <div className="flex items-center gap-3 rounded-xl border border-slate-800 bg-[#111827] px-5 py-4 text-sm">
          <RefreshCw className="h-4 w-4 animate-spin text-cyan-400" />
          পেপার-ট্রেডিং কন্ট্রোল ড্যাশবোর্ড লোড হচ্ছে...
        </div>
      </div>
    );
  }

  if (!snapshot) {
    return (
      <div className="flex min-h-screen items-center justify-center bg-[#090e1a] p-6 text-slate-200">
        <div className="max-w-lg rounded-xl border border-rose-500/40 bg-[#111827] p-6">
          <div className="flex items-center gap-3">
            <AlertCircle className="h-7 w-7 shrink-0 text-rose-400" />
            <div>
              <h2 className="text-base font-bold text-white">ব্যাকএন্ড API পাওয়া যাচ্ছে না</h2>
              <p className="mt-0.5 text-xs text-slate-400">
                {errorMsg || 'ব্যাকএন্ড সার্ভার চালু আছে কিনা নিশ্চিত করুন।'}
              </p>
            </div>
          </div>
          <div className="mt-4 space-y-2 rounded-lg border border-slate-800 bg-[#0b1120] p-3.5 text-xs text-slate-300">
            <div className="font-semibold text-cyan-300">কীভাবে সংযুক্ত করবেন:</div>
            <p>
              • <strong>লোকালে:</strong> <code className="rounded bg-slate-800 px-1.5 py-0.5">./scripts/dev.sh</code>{' '}
              চালালে ব্যাকএন্ড (পোর্ট 8000) ও ড্যাশবোর্ড (পোর্ট 5173) একসাথে চালু হবে।
            </p>
            <p>
              • <strong>Vercel ডিপ্লয়মেন্টে:</strong> Vercel শুধুমাত্র ফ্রন্টএন্ড হোস্ট করে। আলাদা
              ব্যাকএন্ড/ওয়ার্কার (Railway / Render / Fly.io / VPS) চালু করে Vercel Environment
              Variables-এ <code className="rounded bg-slate-800 px-1.5 py-0.5">VITE_API_BASE_URL</code>{' '}
              সেট করুন।
            </p>
          </div>
          <button
            type="button"
            onClick={fetchSnapshot}
            className="mt-4 w-full rounded-lg bg-cyan-600 px-4 py-2 text-xs font-bold text-white hover:bg-cyan-500"
          >
            পুনরায় চেষ্টা করুন
          </button>
        </div>
      </div>
    );
  }

  return (
    <div className="flex min-h-screen flex-col bg-[#090e1a] text-slate-100">
      <HeaderBar
        snapshot={snapshot}
        activeTab={activeTab}
        onSelectTab={setActiveTab}
        busy={busy}
        onEmergencyStop={() =>
          runAction(
            () => api.emergencyStop('ড্যাশবোর্ড হেডার থেকে ম্যানুয়াল জরুরি স্টপ চাপানো হয়েছে।', true),
            'জরুরি স্টপ সক্রিয়! সিমুলেশন তাৎক্ষণিক বন্ধ করা হয়েছে।'
          )
        }
      />

      <main className="mx-auto w-full max-w-7xl flex-1 space-y-4 px-4 py-5">
        {/* Toast feedback */}
        {errorMsg && (
          <div className="flex items-center justify-between gap-2 rounded-xl border border-rose-500/40 bg-rose-500/15 px-4 py-2.5 text-xs text-rose-200">
            <span className="flex items-center gap-2">
              <AlertCircle className="h-4 w-4 shrink-0 text-rose-400" />
              {errorMsg}
            </span>
            <button
              type="button"
              onClick={() => setErrorMsg(null)}
              className="text-rose-300 hover:text-white"
            >
              ✕
            </button>
          </div>
        )}
        {noticeMsg && (
          <div className="flex items-center justify-between gap-2 rounded-xl border border-emerald-500/35 bg-emerald-500/10 px-4 py-2.5 text-xs text-emerald-200">
            <span className="flex items-center gap-2">
              <CheckCircle2 className="h-4 w-4 shrink-0 text-emerald-400" />
              {noticeMsg}
            </span>
            <button
              type="button"
              onClick={() => setNoticeMsg(null)}
              className="text-emerald-300 hover:text-white"
            >
              ✕
            </button>
          </div>
        )}

        {/* TAB 1: Overview */}
        {activeTab === 'overview' && (
          <div className="space-y-4">
            <KpiCards snapshot={snapshot} />

            <div className="grid grid-cols-1 gap-4 lg:grid-cols-12">
              <div className="space-y-4 lg:col-span-8">
                <EquityChart
                  data={snapshot.equity_curve}
                  symbol={snapshot.symbol}
                  currentPrice={snapshot.current_price}
                  priceChangePct={snapshot.price_change_pct}
                />

                {/* Quick Risk Snapshot Bar */}
                <div className="rounded-xl border border-slate-800 bg-[#111827] p-4">
                  <div className="mb-2.5 flex items-center justify-between">
                    <h3 className="text-xs font-bold text-slate-200">
                      স্বাধীন ঝুঁকি গার্ডের সারসংক্ষেপ
                    </h3>
                    <button
                      type="button"
                      onClick={() => setActiveTab('risk')}
                      className="text-xs font-semibold text-cyan-400 hover:text-cyan-300"
                    >
                      বিস্তারিত ও নিরাপত্তা পরীক্ষা →
                    </button>
                  </div>
                  <div className="grid grid-cols-2 gap-2 sm:grid-cols-4">
                    {snapshot.risk.checks.slice(0, 4).map((c) => (
                      <div
                        key={c.id}
                        className="rounded-lg border border-slate-800 bg-[#0b1120] p-2.5 text-xs"
                      >
                        <div className="truncate text-[11px] text-slate-400">{c.label_bn}</div>
                        <div className="mt-1 font-bold tabular-nums text-slate-100">
                          {c.current_value}{' '}
                          <span className="text-[10px] font-normal text-slate-500">
                            / {c.limit_value}
                          </span>
                        </div>
                      </div>
                    ))}
                  </div>
                </div>
              </div>

              <div className="lg:col-span-4">
                <ControlPanel
                  snapshot={snapshot}
                  busy={busy}
                  onStart={() => runAction(() => api.startPaper(), 'পেপার-ট্রেডিং সিমুলেশন চালু হয়েছে।')}
                  onPause={() => runAction(() => api.pausePaper(), 'সিমুলেশন বিরতিতে রাখা হয়েছে।')}
                  onStep={() => runAction(() => api.stepPaper())}
                  onReset={() =>
                    runAction(
                      () => api.resetPaper(),
                      'পেপার অ্যাকাউন্ট $10,000-এ রিসেট হয়েছে (অডিট লগ অক্ষত)।'
                    )
                  }
                  onConfigChange={(patch: {
                    symbol?: SymbolId;
                    strategy_id?: StrategyId;
                    tick_interval_seconds?: number;
                    fee_bps?: number;
                    slippage_bps?: number;
                  }) =>
                    runAction(
                      () => api.updatePaperConfig(patch),
                      'সিমুলেশন কনফিগারেশন আপডেট হয়েছে।'
                    )
                  }
                  onOpenLab={() => setActiveTab('lab')}
                />
              </div>
            </div>

            <AuditAndTradesPanel
              trades={snapshot.recent_trades}
              auditLogs={snapshot.recent_audit_logs}
              compact
            />
          </div>
        )}

        {/* TAB 2: Independent Risk Engine */}
        {activeTab === 'risk' && (
          <RiskMonitor
            snapshot={snapshot}
            busy={busy}
            onSaveLimits={async (patch: Partial<RiskLimits>) => {
              setBusy(true);
              try {
                const res = await api.updateRiskLimits(patch);
                setSnapshot(res.snapshot);
                showNotice(res.message_bn);
              } catch (e) {
                showError((e as Error).message);
              } finally {
                setBusy(false);
              }
            }}
            onEmergencyStop={async () => {
              await runAction(
                () => api.emergencyStop('ঝুঁকি প্যানেল থেকে জরুরি স্টপ চালু করা হয়েছে।', true),
                'জরুরি স্টপ সক্রিয় হয়েছে।'
              );
            }}
            onResetHalt={async () => {
              await runAction(
                () => api.resetHalt(),
                'অপারেটর পর্যালোচনার পর হ্যাল্ট রিসেট করা হয়েছে। এখন চাইলে পুনরায় চালু করতে পারেন।'
              );
            }}
            onSimulateFault={async (fault) => {
              await runAction(
                () => api.simulateFault(fault),
                fault === 'stale_data'
                  ? 'স্টেল ডেটা ড্রিল সম্পন্ন: ঝুঁকি ইঞ্জিন স্বয়ংক্রিয়ভাবে অটো-স্টপ চালু করেছে!'
                  : 'API ত্রুটি ড্রিল সম্পন্ন: ধারাবাহিক ত্রুটিতে অটো-স্টপ চালু হয়েছে!'
              );
            }}
          />
        )}

        {/* TAB 3: Backtest & RL Walk-Forward Lab */}
        {activeTab === 'lab' && (
          <ModelLabPanel
            snapshot={snapshot}
            onRefreshDashboard={fetchSnapshot}
            onError={showError}
            onNotice={showNotice}
          />
        )}

        {/* TAB 4: Full Trades & Audit Logs */}
        {activeTab === 'logs' && (
          <AuditAndTradesPanel
            trades={snapshot.recent_trades}
            auditLogs={snapshot.recent_audit_logs}
          />
        )}

        {/* TAB 5: Safety & Bangladesh Compliance */}
        {activeTab === 'safety' && (
          <SafetyCompliancePanel onRefreshDashboard={fetchSnapshot} />
        )}
      </main>

      <footer className="border-t border-slate-800/80 bg-[#0b1120] px-4 py-3 text-center text-[11px] text-slate-400">
        পেপার-ট্রেডিং কন্ট্রোল সিস্টেম v1.1 (Paper-Only) · কোনো বাস্তব ব্রোকার অর্ডার সংযুক্ত নয় ·
        ট্রেডিংয়ে ক্ষতির ঝুঁকি রয়েছে এবং লাভের কোনো নিশ্চয়তা নেই।
      </footer>
    </div>
  );
}
