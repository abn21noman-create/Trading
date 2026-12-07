"""
Visual HTML Report
==================
backtest ফলাফল থেকে একটা সুন্দর HTML ড্যাশবোর্ড বানায়:
  - equity curve (SVG)
  - drawdown curve (SVG)
  - trade P&L distribution (SVG bars)
  - সব metric কার্ড আকারে

সব chart inline SVG — কোনো external library/CDN লাগে না, তাই workspace
preview-তেও পুরো রেন্ডার হয়।
"""
import numpy as np
import pandas as pd


def _poly_points(values, w, h, pad=4):
    """একটা সংখ্যার তালিকাকে SVG polyline-এর points-এ রূপান্তর করে।"""
    if len(values) < 2:
        return ""
    vmin, vmax = min(values), max(values)
    rng = (vmax - vmin) or 1.0
    n = len(values)
    pts = []
    for i, v in enumerate(values):
        x = pad + (w - 2 * pad) * i / (n - 1)
        y = pad + (h - 2 * pad) * (1 - (v - vmin) / rng)
        pts.append(f"{x:.1f},{y:.1f}")
    return " ".join(pts)


def _line_chart(values, w, h, color, fill=None):
    pts = _poly_points(values, w, h)
    svg = f'<svg viewBox="0 0 {w} {h}" width="100%" height="{h}" preserveAspectRatio="none">'
    if fill and pts:
        first_x = pts.split()[0].split(",")[0]
        last_x = pts.split()[-1].split(",")[0]
        svg += (f'<polygon points="{first_x},{h} {pts} {last_x},{h}" '
                f'fill="{fill}" opacity="0.15"/>')
    svg += f'<polyline points="{pts}" fill="none" stroke="{color}" stroke-width="2"/>'
    svg += "</svg>"
    return svg


def _hist_chart(pnls, w, h):
    if not pnls:
        return "<p>কোনো trade নেই</p>"
    bins = 20
    arr = np.array(pnls)
    counts, edges = np.histogram(arr, bins=bins)
    maxc = counts.max() or 1
    bw = w / bins
    bars = ""
    for i, cnt in enumerate(counts):
        bh = (h - 20) * cnt / maxc
        x = i * bw
        y = h - 20 - bh
        mid = (edges[i] + edges[i+1]) / 2
        color = "#16a34a" if mid >= 0 else "#dc2626"
        bars += f'<rect x="{x:.1f}" y="{y:.1f}" width="{bw-1:.1f}" height="{bh:.1f}" fill="{color}"/>'
    return (f'<svg viewBox="0 0 {w} {h}" width="100%" height="{h}">{bars}'
            f'<line x1="0" y1="{h-20}" x2="{w}" y2="{h-20}" stroke="#94a3b8"/></svg>')


def _fold_chart(folds, w, h):
    """প্রতি walk-forward fold-এর return (সবুজ=লাভ, লাল=লস)।"""
    if not folds:
        return "<p>কোনো fold নেই</p>"
    n = len(folds)
    bw = w / n
    rets = [f["ret"] * 100 for f in folds]
    vmax = max(1.0, max(abs(r) for r in rets))
    mid = h / 2
    bars = ""
    for i, r in enumerate(rets):
        bh = (h / 2 - 14) * abs(r) / vmax
        x = i * bw
        color = "#16a34a" if r >= 0 else "#dc2626"
        y = mid - bh if r >= 0 else mid
        label = str(folds[i]["fold"]) if (n <= 20 or i % 2 == 0) else ""
        bars += (f'<rect x="{x+1:.1f}" y="{y:.1f}" width="{bw-2:.1f}" '
                 f'height="{bh:.1f}" fill="{color}"/>')
        bars += (f'<text x="{x+bw/2:.1f}" y="{h-2}" font-size="9" '
                 f'fill="#64748b" text-anchor="middle">{label}</text>')
    return (f'<svg viewBox="0 0 {w} {h}" width="100%" height="{h}">{bars}'
            f'<line x1="0" y1="{mid}" x2="{w}" y2="{mid}" '
            f'stroke="#94a3b8" stroke-width="1"/></svg>')


def _metric_card(label, value, good=None):
    color = "#0f172a"
    if good is True:
        color = "#16a34a"
    elif good is False:
        color = "#dc2626"
    return f'''<div class="card">
      <div class="card-label">{label}</div>
      <div class="card-value" style="color:{color}">{value}</div>
    </div>'''


def generate(result: dict, title: str, out_path: str,
             mc: dict | None = None, extra_note: str = "",
             folds: list | None = None):
    eq = result["equity"].tolist()
    s = result["stats"]
    pnls = result["trade_pnls"]

    # drawdown curve
    eq_arr = np.array(eq)
    roll_max = np.maximum.accumulate(eq_arr)
    dd = ((eq_arr - roll_max) / roll_max * 100).tolist()

    def pct(x): return f"{x*100:.2f}%"

    cards = "".join([
        _metric_card("Total Return", pct(s["total_return"]), s["total_return"] > 0),
        _metric_card("Sharpe Ratio", f"{s['sharpe']:.2f}", s["sharpe"] > 1),
        _metric_card("Sortino", f"{s['sortino']:.2f}", s["sortino"] > 1),
        _metric_card("Max Drawdown", pct(s["max_drawdown"]), s["max_drawdown"] > -0.15),
        _metric_card("Win Rate", pct(s["win_rate"]), s["win_rate"] > 0.5),
        _metric_card("Profit Factor", f"{s['profit_factor']:.2f}", s["profit_factor"] > 1.3),
        _metric_card("Trades", f"{s['num_trades']}"),
        _metric_card("Deflated Sharpe", f"{s['deflated_sharpe_prob']:.2f}",
                     s["deflated_sharpe_prob"] > 0.5),
    ])

    fold_html = ""
    if folds:
        n_win = sum(1 for f in folds if f["ret"] > 0)
        fold_html = f'''
        <h2>📈 Walk-Forward প্রতি Fold-এর Return ({n_win}/{len(folds)} fold লাভজনক)</h2>
        <div class="chart">{_fold_chart(folds, 900, 200)}</div>
        <div class="sub">প্রতিটা bar = একটা out-of-sample সময়খণ্ড।
        বেশি সবুজ ও স্থিতিশীল = বিশ্বাসযোগ্য strategy।</div>'''

    mc_html = ""
    if mc:
        mc_html = f'''
        <h2>🎲 Monte Carlo ({len(pnls)} trades resampled)</h2>
        <div class="grid">
          {_metric_card("Median Final", f"${mc['median_final']:,.0f}")}
          {_metric_card("5th %ile", f"${mc['p5_final']:,.0f}")}
          {_metric_card("95th %ile", f"${mc['p95_final']:,.0f}")}
          {_metric_card("Worst DD", f"{mc['worst_drawdown']*100:.1f}%")}
          {_metric_card("Prob Profit", f"{mc['prob_profit']*100:.1f}%",
                        mc['prob_profit'] > 0.5)}
        </div>'''

    html = f'''<!DOCTYPE html>
<html lang="bn"><head><meta charset="utf-8">
<meta name="viewport" content="width=device-width, initial-scale=1">
<title>{title}</title>
<style>
  body {{ font-family: -apple-system, "Segoe UI", system-ui, sans-serif;
         background:#0f172a; color:#e2e8f0; margin:0; padding:24px; }}
  h1 {{ font-size:22px; margin:0 0 4px; }}
  h2 {{ font-size:16px; margin:28px 0 12px; color:#94a3b8;
        border-bottom:1px solid #1e293b; padding-bottom:6px; }}
  .sub {{ color:#64748b; font-size:13px; margin-bottom:20px; }}
  .grid {{ display:grid; grid-template-columns:repeat(auto-fit,minmax(130px,1fr));
           gap:12px; }}
  .card {{ background:#1e293b; border-radius:10px; padding:14px; }}
  .card-label {{ font-size:11px; color:#94a3b8; text-transform:uppercase;
                 letter-spacing:.5px; }}
  .card-value {{ font-size:22px; font-weight:700; margin-top:4px; color:#fff; }}
  .chart {{ background:#1e293b; border-radius:10px; padding:16px; margin-top:12px; }}
  .note {{ background:#422006; border:1px solid #a16207; border-radius:10px;
           padding:14px; margin-top:24px; font-size:13px; color:#fde68a; }}
  .verdict {{ font-size:18px; font-weight:700; padding:16px; border-radius:10px;
              margin-top:20px; text-align:center; }}
</style></head>
<body>
  <h1>🏦 {title}</h1>
  <div class="sub">Hedge-Fund Style XAUUSD Trading System — Performance Report</div>

  <h2>📊 মূল Metrics</h2>
  <div class="grid">{cards}</div>

  <h2>📈 Equity Curve (account balance)</h2>
  <div class="chart">{_line_chart(eq, 900, 220, "#22d3ee", "#22d3ee")}</div>

  <h2>📉 Drawdown (%)</h2>
  <div class="chart">{_line_chart(dd, 900, 160, "#f87171", "#f87171")}</div>

  <h2>💰 Trade P&L Distribution</h2>
  <div class="chart">{_hist_chart(pnls, 900, 180)}</div>

  {fold_html}

  {mc_html}

  <div class="note">⚠️ <b>মনে রাখবেন:</b> ভালো backtest = ভবিষ্যৎ লাভের নিশ্চয়তা নয়।
  In-sample-এ দারুণ কিন্তু walk-forward-এ খারাপ হলে সেটা overfitting।
  সবসময় Demo/paper-এ অনেকদিন পরীক্ষা করুন। {extra_note}</div>
</body></html>'''

    with open(out_path, "w", encoding="utf-8") as f:
        f.write(html)
    return out_path
