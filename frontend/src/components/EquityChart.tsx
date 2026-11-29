import React, { useState } from 'react';
import {
  Area,
  AreaChart,
  CartesianGrid,
  ResponsiveContainer,
  Tooltip,
  XAxis,
  YAxis,
} from 'recharts';
import type { EquityPoint } from '../types/trading';

interface EquityChartProps {
  data: EquityPoint[];
  symbol: string;
  currentPrice: number;
  priceChangePct: number;
}

export const EquityChart: React.FC<EquityChartProps> = ({
  data,
  symbol,
  currentPrice,
  priceChangePct,
}) => {
  const [mode, setMode] = useState<'equity' | 'drawdown' | 'price'>('equity');

  const chartData = data.map((p) => ({
    ...p,
    label: `#${p.step}`,
  }));

  return (
    <div className="rounded-xl border border-slate-800 bg-[#111827] p-4">
      <div className="mb-3 flex flex-wrap items-center justify-between gap-2">
        <div>
          <h2 className="text-sm font-bold text-white">
            সিমুলেটেড ইকুইটি ও ঝুঁকি কার্ভ
          </h2>
          <p className="mt-0.5 text-xs text-slate-400 tabular-nums">
            {symbol} মূল্য: <strong className="text-slate-200">${currentPrice.toFixed(2)}</strong>{' '}
            <span className={priceChangePct >= 0 ? 'text-emerald-400' : 'text-rose-400'}>
              ({priceChangePct >= 0 ? '+' : ''}
              {priceChangePct.toFixed(2)}%)
            </span>
          </p>
        </div>

        <div className="inline-flex rounded-lg border border-slate-800 bg-[#0b1120] p-0.5 text-xs">
          <button
            type="button"
            onClick={() => setMode('equity')}
            className={`rounded-md px-2.5 py-1 font-medium transition ${
              mode === 'equity' ? 'bg-cyan-500/20 text-cyan-300' : 'text-slate-400 hover:text-slate-200'
            }`}
          >
            ইকুইটি ($)
          </button>
          <button
            type="button"
            onClick={() => setMode('drawdown')}
            className={`rounded-md px-2.5 py-1 font-medium transition ${
              mode === 'drawdown' ? 'bg-rose-500/20 text-rose-300' : 'text-slate-400 hover:text-slate-200'
            }`}
          >
            ড্রডাউন (%)
          </button>
          <button
            type="button"
            onClick={() => setMode('price')}
            className={`rounded-md px-2.5 py-1 font-medium transition ${
              mode === 'price' ? 'bg-violet-500/20 text-violet-300' : 'text-slate-400 hover:text-slate-200'
            }`}
          >
            মার্কেট দাম
          </button>
        </div>
      </div>

      <div className="h-64 w-full sm:h-72">
        <ResponsiveContainer width="100%" height="100%">
          <AreaChart data={chartData} margin={{ top: 8, right: 12, left: 0, bottom: 0 }}>
            <defs>
              <linearGradient id="eqGrad" x1="0" y1="0" x2="0" y2="1">
                <stop offset="5%" stopColor="#06b6d4" stopOpacity={0.35} />
                <stop offset="95%" stopColor="#06b6d4" stopOpacity={0.02} />
              </linearGradient>
              <linearGradient id="ddGrad" x1="0" y1="0" x2="0" y2="1">
                <stop offset="5%" stopColor="#f43f5e" stopOpacity={0.35} />
                <stop offset="95%" stopColor="#f43f5e" stopOpacity={0.02} />
              </linearGradient>
              <linearGradient id="prGrad" x1="0" y1="0" x2="0" y2="1">
                <stop offset="5%" stopColor="#a78bfa" stopOpacity={0.35} />
                <stop offset="95%" stopColor="#a78bfa" stopOpacity={0.02} />
              </linearGradient>
            </defs>
            <CartesianGrid strokeDasharray="3 3" stroke="#1e293b" />
            <XAxis dataKey="label" stroke="#64748b" tick={{ fontSize: 11 }} minTickGap={24} />
            <YAxis
              stroke="#64748b"
              tick={{ fontSize: 11 }}
              domain={['auto', 'auto']}
              width={62}
              tickFormatter={(v: number) =>
                mode === 'drawdown' ? `${v.toFixed(1)}%` : `$${v.toFixed(0)}`
              }
            />
            <Tooltip
              contentStyle={{
                backgroundColor: '#0f172a',
                border: '1px solid #334155',
                borderRadius: '10px',
                fontSize: '12px',
              }}
              formatter={(value: number) => {
                if (mode === 'drawdown') return [`${value.toFixed(2)}%`, 'ড্রডাউন'];
                if (mode === 'price') return [`$${value.toFixed(2)}`, 'সিমুলেটেড মূল্য'];
                return [`$${value.toLocaleString('en-US', { minimumFractionDigits: 2 })}`, 'ইকুইটি'];
              }}
            />
            {mode === 'equity' && (
              <Area
                type="monotone"
                dataKey="equity"
                stroke="#06b6d4"
                strokeWidth={2}
                fill="url(#eqGrad)"
                isAnimationActive={false}
              />
            )}
            {mode === 'drawdown' && (
              <Area
                type="monotone"
                dataKey="drawdown_pct"
                stroke="#f43f5e"
                strokeWidth={2}
                fill="url(#ddGrad)"
                isAnimationActive={false}
              />
            )}
            {mode === 'price' && (
              <Area
                type="monotone"
                dataKey="price"
                stroke="#a78bfa"
                strokeWidth={2}
                fill="url(#prGrad)"
                isAnimationActive={false}
              />
            )}
          </AreaChart>
        </ResponsiveContainer>
      </div>
    </div>
  );
};
