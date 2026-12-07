"""
📊 LIVE DASHBOARD
=================
trade journal (trades_journal.csv) পড়ে একটা সুন্দর HTML dashboard বানায়:
  - মোট trade, win-rate, মোট P&L (approx)
  - equity-ধরন curve
  - সাম্প্রতিক trade-এর টেবিল

দুই ভাবে ব্যবহার:
  python dashboard.py            -> একবার dashboard.html বানায়
  python dashboard.py --watch    -> প্রতি ১৫ সেকেন্ডে আপডেট করতে থাকে (live)

dashboard.html ব্রাউজারে খুলে রাখুন; --watch মোডে এটা নিজে রিফ্রেশ হবে।
"""
import os
import sys
import time
import csv
from datetime import datetime

from settings import CONFIG

HERE = os.path.dirname(os.path.abspath(__file__))
OUT = os.path.join(HERE, "dashboard.html")


def _read_journal():
    path = CONFIG.exec.journal_file
    if not os.path.isabs(path):
        path = os.path.join(HERE, path)
    rows = []
    if os.path.exists(path):
        try:
            with open(path, encoding="utf-8") as f:
                rows = list(csv.DictReader(f))
        except Exception:
            pass
    return rows


def _svg_line(values, w, h, color):
    if len(values) < 2:
        return f'<svg viewBox="0 0 {w} {h}" width="100%" height="{h}"></svg>'
    vmin, vmax = min(values), max(values)
    rng = (vmax - vmin) or 1
    pts = " ".join(
        f"{4 + (w-8)*i/(len(values)-1):.1f},{4 + (h-8)*(1-(v-vmin)/rng):.1f}"
        for i, v in enumerate(values))
    return (f'<svg viewBox="0 0 {w} {h}" width="100%" height="{h}" '
            f'preserveAspectRatio="none"><polyline points="{pts}" fill="none" '
            f'stroke="{color}" stroke-width="2"/></svg>')


def build_html() -> str:
    rows = _read_journal()
    opens = [r for r in rows if r.get("event") == "OPEN"]
    n_trades = len(opens)

    # journal-এ pnl সরাসরি নেই (broker-side close), তাই equity কলাম দিয়ে আঁকি
    equities = []
    for r in rows:
        try:
            equities.append(float(r.get("equity") or 0))
        except ValueError:
            pass
    equities = [e for e in equities if e > 0] or [CONFIG.backtest.initial_capital]

    last_eq = equities[-1]
    start_eq = equities[0]
    pnl = last_eq - start_eq
    pnl_pct = (pnl / start_eq * 100) if start_eq else 0

    # সাম্প্রতিক ২৫টা trade টেবিল
    recent = opens[-25:][::-1]
    rows_html = ""
    for r in recent:
        dir_color = "#16a34a" if r.get("direction") == "BUY" else "#dc2626"
        rows_html += f'''<tr>
          <td>{r.get("timestamp","")[-8:]}</td>
          <td>{r.get("symbol","")}</td>
          <td style="color:{dir_color};font-weight:700">{r.get("direction","")}</td>
          <td>{r.get("lot","")}</td>
          <td>{r.get("price","")}</td>
          <td>{r.get("sl","")}</td>
          <td>{r.get("tp","")}</td>
          <td>{r.get("alpha_score","")}</td>
        </tr>'''
    if not rows_html:
        rows_html = '<tr><td colspan="8" style="text-align:center;color:#64748b">এখনো কোনো trade নেই</td></tr>'

    mode = "🧪 DRY_RUN" if CONFIG.exec.dry_run else "🔴 LIVE"
    updated = datetime.now().strftime("%Y-%m-%d %H:%M:%S")
    pnl_color = "#16a34a" if pnl >= 0 else "#dc2626"

    return f'''<!DOCTYPE html>
<html lang="bn"><head><meta charset="utf-8">
<meta name="viewport" content="width=device-width, initial-scale=1">
<meta http-equiv="refresh" content="15">
<title>Live Trading Dashboard</title>
<style>
  body {{ font-family:-apple-system,"Segoe UI",system-ui,sans-serif;
         background:#0f172a; color:#e2e8f0; margin:0; padding:20px; }}
  h1 {{ font-size:20px; margin:0 0 2px; }}
  .sub {{ color:#64748b; font-size:12px; margin-bottom:18px; }}
  .grid {{ display:grid; grid-template-columns:repeat(auto-fit,minmax(150px,1fr));
           gap:12px; margin-bottom:8px; }}
  .card {{ background:#1e293b; border-radius:10px; padding:14px; }}
  .lbl {{ font-size:11px; color:#94a3b8; text-transform:uppercase; }}
  .val {{ font-size:24px; font-weight:700; margin-top:4px; }}
  .chart {{ background:#1e293b; border-radius:10px; padding:16px; margin:14px 0; }}
  table {{ width:100%; border-collapse:collapse; background:#1e293b;
           border-radius:10px; overflow:hidden; }}
  th,td {{ padding:8px 10px; text-align:left; font-size:13px;
           border-bottom:1px solid #0f172a; }}
  th {{ background:#0f172a; color:#94a3b8; font-size:11px; text-transform:uppercase; }}
  .badge {{ display:inline-block; padding:3px 10px; border-radius:6px;
            background:#334155; font-size:12px; }}
</style></head>
<body>
  <h1>📊 Live Trading Dashboard <span class="badge">{mode}</span></h1>
  <div class="sub">আপডেট: {updated} · প্রতি ১৫ সেকেন্ডে অটো-রিফ্রেশ ·
       {', '.join(CONFIG.data.symbols)}</div>

  <div class="grid">
    <div class="card"><div class="lbl">Equity</div>
      <div class="val">${last_eq:,.0f}</div></div>
    <div class="card"><div class="lbl">P&L (approx)</div>
      <div class="val" style="color:{pnl_color}">${pnl:,.0f} ({pnl_pct:+.1f}%)</div></div>
    <div class="card"><div class="lbl">Total Trades</div>
      <div class="val">{n_trades}</div></div>
    <div class="card"><div class="lbl">Start Capital</div>
      <div class="val">${start_eq:,.0f}</div></div>
  </div>

  <div class="chart">
    <div class="lbl">Equity Curve</div>
    {_svg_line(equities, 900, 200, "#22d3ee")}
  </div>

  <h3 style="font-size:14px;color:#94a3b8">সাম্প্রতিক Trades</h3>
  <table>
    <tr><th>সময়</th><th>Symbol</th><th>Dir</th><th>Lot</th>
        <th>Price</th><th>SL</th><th>TP</th><th>Score</th></tr>
    {rows_html}
  </table>

  <div class="sub" style="margin-top:16px">⚠️ P&L আনুমানিক (journal-ভিত্তিক)।
       সঠিক হিসাব MT5-এ দেখুন। ব্রাউজার ট্যাব খোলা রাখলে নিজে রিফ্রেশ হবে।</div>
</body></html>'''


def write_once():
    html = build_html()
    with open(OUT, "w", encoding="utf-8") as f:
        f.write(html)
    return OUT


def main():
    watch = "--watch" in sys.argv
    if watch:
        print(f"📊 Dashboard live mode — {OUT} প্রতি ১৫s আপডেট হচ্ছে। Ctrl+C থামাতে।")
        try:
            while True:
                write_once()
                time.sleep(15)
        except KeyboardInterrupt:
            print("⏹️ থামানো হলো।")
    else:
        path = write_once()
        print(f"✅ Dashboard তৈরি: {path}  (ব্রাউজারে খুলুন)")


if __name__ == "__main__":
    main()
