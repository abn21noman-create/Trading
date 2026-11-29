import React, { useState } from 'react';
import { History, ScrollText } from 'lucide-react';
import type { AuditCategory, AuditLogEntry, AuditSeverity, PaperTrade } from '../types/trading';

interface AuditAndTradesPanelProps {
  trades: PaperTrade[];
  auditLogs: AuditLogEntry[];
  compact?: boolean;
}

const SEV_STYLE: Record<AuditSeverity, string> = {
  INFO: 'bg-slate-700/70 text-slate-200',
  WARNING: 'bg-amber-500/20 text-amber-300',
  CRITICAL: 'bg-rose-500/25 text-rose-300',
};

export const AuditAndTradesPanel: React.FC<AuditAndTradesPanelProps> = ({
  trades,
  auditLogs,
  compact = false,
}) => {
  const [catFilter, setCatFilter] = useState<string>('ALL');
  const [sevFilter, setSevFilter] = useState<string>('ALL');

  const filteredLogs = auditLogs.filter((log) => {
    if (catFilter !== 'ALL' && log.category !== catFilter) return false;
    if (sevFilter !== 'ALL' && log.severity !== sevFilter) return false;
    return true;
  });

  const shownTrades = compact ? trades.slice(0, 8) : trades;
  const shownLogs = compact ? filteredLogs.slice(0, 10) : filteredLogs;

  return (
    <div className={`grid grid-cols-1 gap-4 ${compact ? 'lg:grid-cols-2' : ''}`}>
      {/* Paper Trades Table */}
      <div className="rounded-xl border border-slate-800 bg-[#111827] p-4">
        <div className="mb-3 flex items-center justify-between">
          <h3 className="flex items-center gap-2 text-sm font-bold text-white">
            <History className="h-4 w-4 text-cyan-400" />
            পেপার ট্রেড লগ (সিমুলেটেড অর্ডার)
          </h3>
          <span className="text-xs text-slate-400 tabular-nums">মোট: {trades.length}</span>
        </div>

        {shownTrades.length === 0 ? (
          <div className="rounded-lg border border-dashed border-slate-800 bg-[#0b1120] p-6 text-center text-xs text-slate-400">
            এখনো কোনো পেপার ট্রেড সম্পন্ন হয়নি। "চালু করুন" বা "১ ধাপ চালান" চেপে সিমুলেশন দেখুন।
          </div>
        ) : (
          <div className="overflow-x-auto rounded-lg border border-slate-800">
            <table className="w-full text-left text-xs">
              <thead className="bg-[#0b1120] text-[11px] text-slate-400">
                <tr>
                  <th className="px-2.5 py-2">সময় (UTC)</th>
                  <th className="px-2.5 py-2">সিম্বল</th>
                  <th className="px-2.5 py-2">ধরন</th>
                  <th className="px-2.5 py-2">পরিমাণ</th>
                  <th className="px-2.5 py-2">ফিল মূল্য</th>
                  <th className="px-2.5 py-2">ফি + স্লিপেজ</th>
                  <th className="px-2.5 py-2">রিয়েলাইজড P&amp;L</th>
                  {!compact && <th className="px-2.5 py-2">স্ট্র্যাটেজি ও নোট</th>}
                </tr>
              </thead>
              <tbody className="divide-y divide-slate-800/80 tabular-nums">
                {shownTrades.map((t, idx) => (
                  <tr key={t.id ?? idx} className="hover:bg-slate-800/40">
                    <td className="whitespace-nowrap px-2.5 py-2 text-[11px] text-slate-400">
                      {t.timestamp.slice(11, 19)}
                    </td>
                    <td className="px-2.5 py-2 font-medium text-slate-200">{t.symbol}</td>
                    <td className="px-2.5 py-2">
                      <span
                        className={`rounded px-1.5 py-0.5 text-[10px] font-bold ${
                          t.side === 'BUY'
                            ? 'bg-emerald-500/20 text-emerald-300'
                            : 'bg-rose-500/20 text-rose-300'
                        }`}
                      >
                        {t.side}
                      </span>
                    </td>
                    <td className="px-2.5 py-2 text-slate-200">{t.quantity.toFixed(4)}</td>
                    <td className="px-2.5 py-2 text-slate-200">${t.fill_price.toFixed(2)}</td>
                    <td className="px-2.5 py-2 text-amber-300">
                      ${(t.fee + t.slippage_cost).toFixed(2)}
                    </td>
                    <td
                      className={`px-2.5 py-2 font-semibold ${
                        t.side === 'BUY'
                          ? 'text-slate-500'
                          : t.realized_pnl >= 0
                            ? 'text-emerald-400'
                            : 'text-rose-400'
                      }`}
                    >
                      {t.side === 'BUY'
                        ? '—'
                        : `${t.realized_pnl >= 0 ? '+' : ''}$${t.realized_pnl.toFixed(2)}`}
                    </td>
                    {!compact && (
                      <td className="max-w-xs truncate px-2.5 py-2 text-[11px] text-slate-400" title={t.note_bn}>
                        <span className="mr-1.5 rounded bg-slate-800 px-1.5 py-0.5 text-[10px] text-cyan-300">
                          {t.strategy_id}
                        </span>
                        {t.note_bn}
                      </td>
                    )}
                  </tr>
                ))}
              </tbody>
            </table>
          </div>
        )}
      </div>

      {/* Immutable Audit Log */}
      <div className="rounded-xl border border-slate-800 bg-[#111827] p-4">
        <div className="mb-3 flex flex-wrap items-center justify-between gap-2">
          <h3 className="flex items-center gap-2 text-sm font-bold text-white">
            <ScrollText className="h-4 w-4 text-amber-400" />
            অপরিবর্তনীয় অডিট ও মনিটরিং লগ
          </h3>

          {!compact && (
            <div className="flex flex-wrap gap-2 text-xs">
              <select
                value={catFilter}
                onChange={(e) => setCatFilter(e.target.value)}
                className="rounded-lg border border-slate-700 bg-[#0b1120] px-2 py-1 text-xs text-slate-200"
              >
                <option value="ALL">সব ক্যাটাগরি</option>
                {(['SYSTEM', 'CONTROL', 'ORDER', 'RISK', 'MODEL', 'SAFETY_BLOCK'] as AuditCategory[]).map(
                  (c) => (
                    <option key={c} value={c}>
                      {c}
                    </option>
                  )
                )}
              </select>
              <select
                value={sevFilter}
                onChange={(e) => setSevFilter(e.target.value)}
                className="rounded-lg border border-slate-700 bg-[#0b1120] px-2 py-1 text-xs text-slate-200"
              >
                <option value="ALL">সব গুরুত্ব</option>
                <option value="INFO">INFO</option>
                <option value="WARNING">WARNING</option>
                <option value="CRITICAL">CRITICAL</option>
              </select>
            </div>
          )}
        </div>

        <div className="max-h-96 space-y-2 overflow-y-auto pr-1">
          {shownLogs.map((log, idx) => (
            <div
              key={log.id ?? idx}
              className="rounded-lg border border-slate-800/90 bg-[#0b1120] p-2.5 text-xs"
            >
              <div className="flex flex-wrap items-center justify-between gap-1.5">
                <div className="flex items-center gap-1.5">
                  <span
                    className={`rounded px-1.5 py-0.5 text-[10px] font-bold ${
                      SEV_STYLE[log.severity]
                    }`}
                  >
                    {log.severity}
                  </span>
                  <span className="rounded bg-slate-800 px-1.5 py-0.5 text-[10px] font-semibold text-cyan-300">
                    {log.category}
                  </span>
                  <span className="font-mono text-[10px] text-slate-400">{log.event_code}</span>
                </div>
                <span className="text-[10px] tabular-nums text-slate-500">
                  {log.timestamp.replace('T', ' ').replace('Z', ' UTC')}
                </span>
              </div>
              <p className="mt-1.5 leading-relaxed text-slate-200">{log.message_bn}</p>
            </div>
          ))}
        </div>
      </div>
    </div>
  );
};
