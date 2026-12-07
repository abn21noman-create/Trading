"""
📊 BEAUTIFUL WEB DASHBOARD (interactive)
========================================
ব্রাউজারে একটা সুন্দর live dashboard খোলে যেখানে:
  - ✅ checkbox দিয়ে pair select করবেন → সেগুলোই trade হবে (১টা=১টা, ৩টা=৩টা)
  - 📊 প্রতি pair-এর live analysis: direction, কত%, কত ঘণ্টা, কত$ target
  - 🧠 প্রতি AI alpha-এর অবদান (breakdown bar)
  - 💰 equity, open trades, mode, P&L
  - ⏸️ pause/resume, 🔻 close-all বাটন

কোনো extra library লাগে না (Python-এর নিজের http.server)।
চালাতে:  python web_dashboard.py  → ব্রাউজারে http://localhost:8080
"""
import json
import http.server
import socketserver
import os
import sys

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from settings import CONFIG
import runtime_state as rs

PORT = 8080


PAGE = """<!DOCTYPE html>
<html lang="bn"><head><meta charset="utf-8">
<meta name="viewport" content="width=device-width, initial-scale=1">
<title>🏦 Gold AI Trading Dashboard</title>
<style>
 *{box-sizing:border-box;margin:0;padding:0}
 body{font-family:-apple-system,"Segoe UI",system-ui,sans-serif;
   background:#0a0f1e;color:#e2e8f0;padding:16px}
 h1{font-size:20px;margin-bottom:2px}
 .sub{color:#64748b;font-size:12px;margin-bottom:16px}
 .top{display:grid;grid-template-columns:repeat(auto-fit,minmax(130px,1fr));
   gap:10px;margin-bottom:16px}
 .card{background:#141c30;border:1px solid #1e293b;border-radius:12px;padding:14px}
 .lbl{font-size:11px;color:#94a3b8;text-transform:uppercase;letter-spacing:.5px}
 .val{font-size:22px;font-weight:700;margin-top:4px;color:#fff}
 .bar{display:flex;gap:8px;margin-bottom:16px;flex-wrap:wrap}
 button{background:#1e293b;color:#e2e8f0;border:1px solid #334155;
   border-radius:8px;padding:9px 16px;cursor:pointer;font-size:14px}
 button:hover{background:#334155}
 button.danger{background:#7f1d1d;border-color:#b91c1c}
 button.warn{background:#78350f;border-color:#b45309}
 button.on{background:#166534;border-color:#16a34a}
 table{width:100%;border-collapse:collapse;background:#141c30;
   border-radius:12px;overflow:hidden;font-size:13px}
 th,td{padding:10px;text-align:left;border-bottom:1px solid #0a0f1e}
 th{background:#0a0f1e;color:#94a3b8;font-size:11px;text-transform:uppercase}
 .up{color:#22c55e;font-weight:700}.down{color:#ef4444;font-weight:700}
 .side{color:#eab308;font-weight:700}
 .pill{display:inline-block;padding:2px 8px;border-radius:6px;font-size:11px;
   background:#1e293b}
 .prob{height:6px;background:#1e293b;border-radius:3px;overflow:hidden;width:60px}
 .prob>div{height:100%;background:linear-gradient(90deg,#3b82f6,#22d3ee)}
 .abk{display:flex;gap:2px;align-items:center}
 .abk span{width:14px;height:14px;border-radius:3px;font-size:0}
 input[type=checkbox]{width:18px;height:18px;cursor:pointer;accent-color:#22c55e}
 .trading{color:#22c55e;font-weight:700}.idle{color:#64748b}
 .legend{font-size:11px;color:#64748b;margin-top:8px}
</style></head>
<body>
 <h1>🏦 Gold AI Trading Dashboard</h1>
 <div class="sub" id="updated">লোড হচ্ছে...</div>

 <div class="top" id="stats"></div>

 <div class="bar">
   <button class="warn" onclick="cmd('pause')">⏸️ Pause</button>
   <button class="on" onclick="cmd('resume')">▶️ Resume</button>
   <button class="danger" onclick="cmd('closeall')">🔻 Close All</button>
   <button onclick="cmd('selectall')">✅ সব Trade</button>
   <button onclick="cmd('selectnone')">⬜ কোনোটা না</button>
   <span style="align-self:center;color:#64748b;font-size:12px">
     ☑️ যেগুলো টিক দেবেন শুধু সেগুলোই trade হবে</span>
 </div>

 <table>
  <thead><tr>
   <th>Trade?</th><th>Pair</th><th>Price</th><th>Direction</th>
   <th>সম্ভাবনা</th><th>কত ঘণ্টা</th><th>Target $</th><th>Signal</th>
   <th>RSI</th><th>Trend</th><th>AI Breakdown</th><th>Status</th>
  </tr></thead>
  <tbody id="rows"></tbody>
 </table>
 <div class="legend">AI Breakdown রং: 🟦trend 🟪reversion 🟩ML 🟨deep 🟧extra ⬜RL/PPO
   — সবুজ=bullish, লাল=bearish অবদান</div>

<script>
async function fetchStatus(){
  try{
    const r = await fetch('/api/status'); const s = await r.json();
    render(s);
  }catch(e){ document.getElementById('updated').textContent='engine বন্ধ? '+e; }
}
function dirClass(d){ if(d.includes('UP'))return 'up'; if(d.includes('DOWN'))return 'down'; return 'side';}
function abk(b){
  if(!b)return '';
  const map={trend:'#3b82f6',reversion:'#a855f7',ml:'#22c55e',deep:'#eab308',extra:'#f97316',rl:'#94a3b8',ppo:'#64748b'};
  let h='<div class="abk">';
  for(const k in map){ const v=b[k]||0; const op=Math.min(1,Math.abs(v)+0.15);
    const col = v>=0? map[k] : '#ef4444';
    h+=`<span title="${k}: ${v}" style="background:${col};opacity:${op}">.</span>`;}
  return h+'</div>';
}
function render(s){
  document.getElementById('updated').textContent =
    `আপডেট: ${s.updated||'-'} · Mode: ${s.mode||'-'} ${s.paused?'· ⏸️ PAUSED':''}`;
  const stats = [
    ['Equity', '$'+(s.equity||0).toLocaleString()],
    ['Open Trades', s.open_trades||0],
    ['Mode', s.mode||'-'],
    ['Trading', (s.selected_pairs||[]).length+' pairs'],
  ];
  document.getElementById('stats').innerHTML = stats.map(
    x=>`<div class="card"><div class="lbl">${x[0]}</div><div class="val">${x[1]}</div></div>`).join('');

  const sel = new Set(s.selected_pairs||[]);
  const rows = (s.analyses||[]).map(a=>{
    if(a.error) return `<tr><td colspan=12>${a.symbol}: ${a.error}</td></tr>`;
    const checked = sel.has(a.symbol)?'checked':'';
    const status = a.blocked? `<span class="pill">🛡️ ${a.blocked}</span>`
                 : (a.trading? '<span class="trading">● trading</span>':'<span class="idle">○ idle</span>');
    return `<tr>
      <td><input type=checkbox ${checked} onchange="toggle('${a.symbol}',this.checked)"></td>
      <td><b>${a.symbol}</b></td>
      <td>${a.price}</td>
      <td class="${dirClass(a.direction)}">${a.direction}</td>
      <td><div class="prob"><div style="width:${a.probability}%"></div></div>${a.probability}%</td>
      <td>${a.horizon_hours}h</td>
      <td>±$${a.target_usd}<br><small style="color:#64748b">→${a.target_price}</small></td>
      <td>${a.signal}</td>
      <td>${a.rsi}</td>
      <td>${a.trend}</td>
      <td>${abk(a.alpha_breakdown)}</td>
      <td>${status}</td>
    </tr>`;
  }).join('');
  document.getElementById('rows').innerHTML = rows || '<tr><td colspan=12>engine চালু করুন (python engine.py)</td></tr>';
}
async function toggle(sym,on){ await fetch('/api/toggle?sym='+sym+'&on='+(on?1:0)); fetchStatus(); }
async function cmd(c){ await fetch('/api/cmd?c='+c); fetchStatus(); }
fetchStatus(); setInterval(fetchStatus, 5000);
</script>
</body></html>"""


class Handler(http.server.BaseHTTPRequestHandler):
    def log_message(self, *a):  # লগ চুপ
        pass

    def _send(self, content, ctype="text/html"):
        self.send_response(200)
        self.send_header("Content-Type", ctype + "; charset=utf-8")
        self.end_headers()
        self.wfile.write(content.encode("utf-8"))

    def do_GET(self):
        from urllib.parse import urlparse, parse_qs
        u = urlparse(self.path)
        q = parse_qs(u.query)

        if u.path == "/" or u.path == "/index.html":
            self._send(PAGE)
        elif u.path == "/api/status":
            self._send(json.dumps(rs.load_status()), "application/json")
        elif u.path == "/api/toggle":
            sym = q.get("sym", [""])[0]
            on = q.get("on", ["0"])[0] == "1"
            ctrl = rs.load_control()
            sel = set(ctrl.get("selected_pairs", []))
            if on:
                sel.add(sym)
            else:
                sel.discard(sym)
            rs.update_control(selected_pairs=sorted(sel))
            self._send('{"ok":true}', "application/json")
        elif u.path == "/api/cmd":
            c = q.get("c", [""])[0]
            if c == "pause":
                rs.update_control(paused=True)
            elif c == "resume":
                rs.update_control(paused=False)
            elif c == "closeall":
                rs.update_control(close_all=True)
            elif c == "selectall":
                rs.update_control(selected_pairs=list(CONFIG.data.symbols))
            elif c == "selectnone":
                rs.update_control(selected_pairs=[])
            self._send('{"ok":true}', "application/json")
        else:
            self.send_response(404)
            self.end_headers()


def main():
    rs.update_control()  # default control নিশ্চিত
    socketserver.TCPServer.allow_reuse_address = True
    with socketserver.TCPServer(("", PORT), Handler) as httpd:
        print("=" * 56)
        print("   📊 WEB DASHBOARD চালু!")
        print(f"   ব্রাউজারে খুলুন:  http://localhost:{PORT}")
        print("   (checkbox দিয়ে pair বাছুন → সেগুলোই trade হবে)")
        print("   বন্ধ করতে: Ctrl+C")
        print("=" * 56)
        try:
            httpd.serve_forever()
        except KeyboardInterrupt:
            print("\n⏹️ dashboard বন্ধ।")


if __name__ == "__main__":
    main()
