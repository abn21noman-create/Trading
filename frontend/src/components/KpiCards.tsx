import React from 'react';
import {
  ArrowDownRight,
  ArrowUpRight,
  Briefcase,
  Coins,
  Shield,
  TrendingUp,
  Wallet,
} from 'lucide-react';
import type { DashboardSnapshot } from '../types/trading';

interface KpiCardsProps {
  snapshot: DashboardSnapshot;
}

const fmtUsd = (n: number) =>
  `$${n.toLocaleString('en-US', { minimumFractionDigits: 2, maximumFractionDigits: 2 })}`;

export const KpiCards: React.FC<KpiCardsProps> = ({ snapshot }) => {
  const pnlPos = snapshot.total_pnl >= 0;
  const dailyPos = snapshot.risk.daily_pnl_pct >= 0;
  const ddHigh = snapshot.risk.current_drawdown_pct >= snapshot.risk.limits.max_drawdown_limit_pct * 0.7;

  return (
    <section className="grid grid-cols-1 gap-3 sm:grid-cols-2 lg:grid-cols-3 xl:grid-cols-6">
      {/* 1. Total Simulated Equity */}
      <div className="rounded-xl border border-slate-800 bg-[#111827] p-4">
        <div className="flex items-center justify-between text-xs text-slate-400">
          <span>সিমুলেটেড ইকুইটি</span>
          <Wallet className="h-4 w-4 text-cyan-400" />
        </div>
        <div className="mt-2 text-2xl font-bold tabular-nums text-white">
          {fmtUsd(snapshot.equity)}
        </div>
        <div className="mt-1 text-xs text-slate-400 tabular-nums">
          ক্যাশ: {fmtUsd(snapshot.cash)}
        </div>
      </div>

      {/* 2. Total P&L */}
      <div className="rounded-xl border border-slate-800 bg-[#111827] p-4">
        <div className="flex items-center justify-between text-xs text-slate-400">
          <span>মোট পেপার P&amp;L</span>
          {pnlPos ? (
            <ArrowUpRight className="h-4 w-4 text-emerald-400" />
          ) : (
            <ArrowDownRight className="h-4 w-4 text-rose-400" />
          )}
        </div>
        <div
          className={`mt-2 text-2xl font-bold tabular-nums ${
            pnlPos ? 'text-emerald-400' : 'text-rose-400'
          }`}
        >
          {pnlPos ? '+' : ''}
          {fmtUsd(snapshot.total_pnl)}
        </div>
        <div className="mt-1 text-xs text-slate-400 tabular-nums">
          রিটার্ন: {snapshot.total_pnl_pct >= 0 ? '+' : ''}
          {snapshot.total_pnl_pct.toFixed(2)}%
        </div>
      </div>

      {/* 3. Daily P&L vs Limit */}
      <div className="rounded-xl border border-slate-800 bg-[#111827] p-4">
        <div className="flex items-center justify-between text-xs text-slate-400">
          <span>দৈনিক P&amp;L</span>
          <TrendingUp className="h-4 w-4 text-sky-400" />
        </div>
        <div
          className={`mt-2 text-2xl font-bold tabular-nums ${
            dailyPos ? 'text-emerald-400' : 'text-amber-300'
          }`}
        >
          {snapshot.risk.daily_pnl_pct >= 0 ? '+' : ''}
          {snapshot.risk.daily_pnl_pct.toFixed(2)}%
        </div>
        <div className="mt-1 text-xs text-slate-400 tabular-nums">
          ক্ষতি সীমা: -{snapshot.risk.limits.daily_loss_limit_pct.toFixed(1)}%
        </div>
      </div>

      {/* 4. Drawdown vs Kill Switch */}
      <div className="rounded-xl border border-slate-800 bg-[#111827] p-4">
        <div className="flex items-center justify-between text-xs text-slate-400">
          <span>বর্তমান ড্রডাউন</span>
          <Shield className={`h-4 w-4 ${ddHigh ? 'text-rose-400' : 'text-emerald-400'}`} />
        </div>
        <div
          className={`mt-2 text-2xl font-bold tabular-nums ${
            ddHigh ? 'text-rose-400' : 'text-slate-100'
          }`}
        >
          {snapshot.risk.current_drawdown_pct.toFixed(2)}%
        </div>
        <div className="mt-1 text-xs text-slate-400 tabular-nums">
          কিল সুইচ: {snapshot.risk.limits.max_drawdown_limit_pct.toFixed(1)}%
        </div>
      </div>

      {/* 5. Open Paper Position */}
      <div className="rounded-xl border border-slate-800 bg-[#111827] p-4">
        <div className="flex items-center justify-between text-xs text-slate-400">
          <span>ওপেন পজিশন ({snapshot.symbol})</span>
          <Briefcase className="h-4 w-4 text-violet-400" />
        </div>
        <div className="mt-2 text-2xl font-bold tabular-nums text-white">
          {fmtUsd(snapshot.position_value)}
        </div>
        <div className="mt-1 text-xs text-slate-400 tabular-nums">
          এক্সপোজার: {snapshot.risk.position_exposure_pct.toFixed(1)}% / {snapshot.risk.limits.max_position_pct}%
        </div>
      </div>

      {/* 6. Trades, Win Rate & Costs */}
      <div className="rounded-xl border border-slate-800 bg-[#111827] p-4">
        <div className="flex items-center justify-between text-xs text-slate-400">
          <span>ট্রেড ও খরচ (ফি+স্লিপেজ)</span>
          <Coins className="h-4 w-4 text-amber-400" />
        </div>
        <div className="mt-2 text-2xl font-bold tabular-nums text-white">
          {snapshot.total_trades}{' '}
          <span className="text-sm font-medium text-slate-400">({snapshot.win_rate_pct.toFixed(0)}% উইন)</span>
        </div>
        <div className="mt-1 text-xs text-slate-400 tabular-nums">
          মোট খরচ: {fmtUsd(snapshot.total_fees + snapshot.total_slippage)}
        </div>
      </div>
    </section>
  );
};
