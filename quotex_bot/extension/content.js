/*
 * QX Recorder — content script (isolated world)
 * inject.js → ফ্রেম → core.js দিয়ে tick/candle/payout → সিগন্যাল + ভার্চুয়াল ফরওয়ার্ড-টেস্ট → প্যানেল
 * কোনো Buy/Sell বাটনে হাত দেয় না।
 */
(function () {
  "use strict";
  const C = window.QXCore;
  if (!C || window.__qxrContent) return;
  window.__qxrContent = true;

  const DEFAULTS = { minPayout: 90, manualPayout: 0, expiry: 3, beep: true, otcSignals: true, collapsed: false };
  let cfg = Object.assign({}, DEFAULTS);
  const book = new C.CandleBook(3000);
  let fwd = new C.ForwardTester({ expiry: cfg.expiry });
  const parseState = {};
  const payouts = {};
  const lastSig = {};
  const lastPrice = {};
  let frames = 0, tickCount = 0, clockOffset = 0, lastTickWall = 0;
  const unknown = []; // ডিবাগ: চেনা যায়নি এমন ফ্রেমের নমুনা

  // ------------------------------------------------------------ storage
  const store = chrome.storage && chrome.storage.local;
  function load() {
    if (!store) return Promise.resolve();
    return store.get(["qxr_cfg", "qxr_candles", "qxr_done"]).then((s) => {
      if (s.qxr_cfg) cfg = Object.assign({}, DEFAULTS, s.qxr_cfg);
      fwd = new C.ForwardTester({ expiry: cfg.expiry });
      if (s.qxr_candles) for (const sym of Object.keys(s.qxr_candles)) book.prefill(sym, s.qxr_candles[sym]);
      if (Array.isArray(s.qxr_done)) fwd.done = s.qxr_done;
    }).catch(() => {});
  }
  function save() {
    if (!store) return;
    const cs = {};
    for (const sym of Object.keys(book.closed)) cs[sym] = book.closed[sym].slice(-3000);
    store.set({ qxr_cfg: cfg, qxr_candles: cs, qxr_done: fwd.done.slice(-5000) }).catch(() => {});
  }

  // ------------------------------------------------------------ frames
  window.addEventListener("message", (ev) => {
    if (ev.source !== window || !ev.data || ev.data.__qxr !== 1) return;
    frames++;
    const r = C.parseFrame(ev.data.text, parseState);
    Object.assign(payouts, r.payouts);
    for (const h of r.history) prefillHistory(h);
    for (const [sym, ts, px] of r.ticks) {
      tickCount++;
      lastPrice[sym] = px;
      clockOffset = ts - Date.now() / 1000;
      lastTickWall = Date.now();
      for (const c of book.addTick(sym, ts, px)) onCandle(sym, c);
    }
    if (!r.ticks.length && !r.history.length && !Object.keys(r.payouts).length && unknown.length < 30) {
      const t = ev.data.text;
      // ব্যক্তিগত তথ্য থাকতে পারে এমন ফ্রেম কখনো রাখা হয় না; ইমেইল/লম্বা সংখ্যা মুছে ফেলা হয়
      const sensitive = /email|token|session|ssid|password|auth|balance|profile|name|phone|uid|user|deal|order/i;
      if (t.length > 4 && !/^[23]$|^40$|^42\["ping|^2probe|^3probe/.test(t) && !sensitive.test(t)) {
        unknown.push(t.slice(0, 400).replace(/[\w.+-]+@[\w-]+\.[\w.]+/g, "<email>").replace(/\b\d{6,}\b(?![.]\d)/g, "<num>"));
      }
    }
  });

  function prefillHistory(h) {
    if (h.period && h.period !== 60) return;
    if (h.candles.length) book.prefill(h.asset, h.candles);
    else if (h.ticks.length) {
      const tmp = new C.CandleBook(5000);
      for (const [ts, px] of h.ticks) tmp.addTick(h.asset, ts, px);
      book.prefill(h.asset, tmp.get(h.asset));
    }
  }

  setInterval(() => {
    const now = Date.now() / 1000 + clockOffset;
    for (const [sym, c] of book.closeStale(now)) onCandle(sym, c);
    render();
  }, 1000);
  setInterval(save, 30000);

  // ------------------------------------------------------------ signal
  function payoutFor(sym) {
    if (cfg.manualPayout > 0) return cfg.manualPayout / 100;
    return payouts[sym] != null ? payouts[sym] : null;
  }

  function onCandle(sym, candle) {
    for (const t of fwd.onClosed(sym, candle, book)) {
      if (t.res !== null) lastSig[sym] = Object.assign({}, lastSig[sym] || {}, { result: t.res });
    }
    const cs = contiguousTail(book.get(sym));
    if (cs.length < 40) return;
    const closes = cs.slice(-200).map((c) => c.c);
    const s = C.rsiBbRev(closes);
    const dir = s[s.length - 1];
    if (!dir) return;
    const otc = /_otc$/i.test(sym);
    if (otc && !cfg.otcSignals) return;
    const p = payoutFor(sym);
    if (p == null || p * 100 < cfg.minPayout) return;
    const t = fwd.add(sym, candle.t, dir, p);
    if (!t) return;
    lastSig[sym] = { dir, at: Date.now(), S: candle.t, payout: p, result: undefined };
    if (cfg.beep) beep(dir > 0 ? 880 : 440);
  }

  /** শেষের দিকের গ্যাপহীন অংশ (ব্রাউজার বন্ধ থাকলে/উইকেন্ডে ফাঁক থাকে — ফাঁক জুড়ে RSI/BB হিসাব ভুল হবে) */
  function contiguousTail(cs) {
    let i = cs.length - 1;
    while (i > 0 && cs[i].t - cs[i - 1].t === 60) i--;
    return cs.slice(i);
  }

  function beep(freq) {
    try {
      const ac = new (window.AudioContext || window.webkitAudioContext)();
      const o = ac.createOscillator(), g = ac.createGain();
      o.frequency.value = freq; g.gain.value = 0.05;
      o.connect(g); g.connect(ac.destination); o.start(); o.stop(ac.currentTime + 0.25);
    } catch (e) { /* ignore */ }
  }

  // ------------------------------------------------------------ UI
  const box = document.createElement("div");
  box.id = "qxr-panel";
  box.innerHTML = '<div id="qxr-head">📊 QX Recorder <span id="qxr-tog">–</span></div>' +
    '<div id="qxr-body"><div id="qxr-live"></div><div id="qxr-ctl"></div></div>';
  function mount() {
    if (!document.body) return setTimeout(mount, 300);
    document.body.appendChild(box);
    box.querySelector("#qxr-tog").onclick = () => { cfg.collapsed = !cfg.collapsed; save(); render(true); };
    makeDraggable(box, box.querySelector("#qxr-head"));
    renderCtl();
    render(true);
  }

  function makeDraggable(el, handle) {
    let sx, sy, ox, oy, on = false;
    handle.addEventListener("mousedown", (e) => {
      if (e.target.id === "qxr-tog") return;
      on = true; sx = e.clientX; sy = e.clientY;
      const r = el.getBoundingClientRect(); ox = r.left; oy = r.top; e.preventDefault();
    });
    window.addEventListener("mousemove", (e) => {
      if (!on) return;
      el.style.left = ox + e.clientX - sx + "px"; el.style.top = oy + e.clientY - sy + "px"; el.style.right = "auto";
    });
    window.addEventListener("mouseup", () => { on = false; });
  }

  const pct = (x) => (isFinite(x) ? (x * 100).toFixed(1) + "%" : "–");
  function statLine(label, st) {
    return `<div class="qxr-stat"><b>${label}</b>: ${st.n} ট্রেড, জয় ${pct(st.wr)} (BE ${pct(st.be)})` +
      (st.n ? `, 95%: ${pct(st.lo)}–${pct(st.hi)}, ভার্চুয়াল ${st.pnl >= 0 ? "+" : ""}${st.pnl.toFixed(2)}$/১$` : "") +
      ` — <i>${st.verdict}</i></div>`;
  }

  let lastRender = 0;
  function render(force) {
    const body = box.querySelector("#qxr-body");
    if (!body) return;
    box.querySelector("#qxr-tog").textContent = cfg.collapsed ? "+" : "–";
    body.style.display = cfg.collapsed ? "none" : "block";
    if (cfg.collapsed) return;
    if (!force && Date.now() - lastRender < 900) return;
    lastRender = Date.now();
    const nowS = Date.now() / 1000 + clockOffset;
    const syms = Object.keys(lastPrice).sort();
    const live = Date.now() - lastTickWall < 10000;
    let html = `<div class="qxr-status ${live ? "ok" : "bad"}">${live ? "● লাইভ ডাটা আসছে" : "○ ডাটা নেই — চার্ট খোলা আছে? পেজ রিফ্রেশ করো"}` +
      ` | ফ্রেম ${frames} | tick ${tickCount}</div>`;
    html += '<table class="qxr-tab"><tr><th>অ্যাসেট</th><th>দাম</th><th>payout</th><th>ক্যান্ডেল</th><th>সিগন্যাল</th></tr>';
    for (const sym of syms) {
      const p = payoutFor(sym);
      const n = contiguousTail(book.get(sym)).length;
      const ls = lastSig[sym];
      let sig = n < 40 ? `গরম হচ্ছে (${n}/40)` : "অপেক্ষা";
      if (ls) {
        const entryAt = ls.S + 60, expAt = ls.S + 60 * (cfg.expiry + 1);
        const arrow = ls.dir > 0 ? '<span class="up">▲ CALL</span>' : '<span class="dn">▼ PUT</span>';
        if (ls.result === undefined && nowS < expAt + 10) {
          sig = `${arrow} ${cfg.expiry}মি` + (nowS < entryAt + 5 ? " <b>এখন</b>" : ` (বাকি ${Math.max(0, Math.round(expAt - nowS))}s)`);
        } else if (ls.result !== undefined) {
          sig = `${arrow} → ${ls.result === 1 ? "✅" : ls.result === -1 ? "❌" : "＝"}`;
        }
      }
      const otc = /_otc$/i.test(sym) ? ' <span class="otc">OTC</span>' : "";
      html += `<tr><td>${esc(sym)}${otc}</td><td>${lastPrice[sym]}</td><td>${p == null ? "?" : Math.round(p * 100) + "%"}</td>` +
        `<td>${n}</td><td>${sig}</td></tr>`;
    }
    html += "</table>";
    html += statLine("আসল মার্কেট", fwd.stats((t) => !t.otc));
    html += statLine("OTC (যাচাইহীন)", fwd.stats((t) => t.otc));
    box.querySelector("#qxr-live").innerHTML = html;
  }

  function esc(s) {
    return String(s).replace(/[&<>"]/g, (ch) => ({ "&": "&amp;", "<": "&lt;", ">": "&gt;", '"': "&quot;" }[ch]));
  }

  function renderCtl() {
    box.querySelector("#qxr-ctl").innerHTML = `<div class="qxr-cfg">
        ন্যূনতম payout <input id="qxr-min" type="number" value="${cfg.minPayout}">%
        ম্যানুয়াল payout <input id="qxr-man" type="number" value="${cfg.manualPayout}" title="0 = ওয়েবসাইট থেকে পড়া">%
        এক্সপায়ারি <input id="qxr-exp" type="number" value="${cfg.expiry}">মি
        <label><input id="qxr-beep" type="checkbox" ${cfg.beep ? "checked" : ""}>শব্দ</label>
        <label><input id="qxr-otc" type="checkbox" ${cfg.otcSignals ? "checked" : ""}>OTC সিগন্যাল</label>
      </div>
      <div class="qxr-btns"><button id="qxr-csv">ক্যান্ডেল CSV</button><button id="qxr-sig">সিগন্যাল CSV</button>
      <button id="qxr-dbg">ডিবাগ</button><button id="qxr-reset">রিসেট</button></div>
      <div class="qxr-warn">⚠️ শুধু শিক্ষা/ডেমো। এই টুল কোনো ট্রেড করে না। OTC দাম Quotex নিজে বানায় — কমপক্ষে ৩০০+ সিগন্যালের ফল না দেখে বিশ্বাস কোরো না।</div>`;
    wire();
  }

  function wire() {
    const num = (id, key) => {
      const el = box.querySelector(id);
      if (el) el.onchange = () => { cfg[key] = Math.max(0, Number(el.value) || 0); if (key === "expiry") { cfg.expiry = Math.min(15, Math.max(1, cfg.expiry)); fwd.expiry = cfg.expiry; } save(); render(true); };
    };
    num("#qxr-min", "minPayout"); num("#qxr-man", "manualPayout"); num("#qxr-exp", "expiry");
    const chk = (id, key) => { const el = box.querySelector(id); if (el) el.onchange = () => { cfg[key] = el.checked; save(); }; };
    chk("#qxr-beep", "beep"); chk("#qxr-otc", "otcSignals");
    box.querySelector("#qxr-csv").onclick = () => download("qx_candles.csv", C.toCSV(book));
    box.querySelector("#qxr-sig").onclick = () => {
      const rows = ["signal_candle_utc,symbol,direction,payout,entry,result"].concat(fwd.done.map((t) =>
        [new Date(t.S * 1000).toISOString().slice(0, 19).replace("T", " "), t.sym, t.dir > 0 ? "CALL" : "PUT",
          t.payout, t.entry, t.res === 1 ? "WIN" : t.res === -1 ? "LOSS" : "DRAW"].join(",")));
      download("qx_signals.csv", rows.join("\n") + "\n");
    };
    box.querySelector("#qxr-dbg").onclick = () => download("qx_debug.json", JSON.stringify(
      { frames, tickCount, payouts, symbols: Object.keys(lastPrice), unknownSamples: unknown }, null, 1));
    box.querySelector("#qxr-reset").onclick = () => {
      if (!confirm("সব জমানো ক্যান্ডেল আর ফলাফল মুছবে?")) return;
      book.closed = {}; fwd = new C.ForwardTester({ expiry: cfg.expiry });
      for (const k of Object.keys(lastSig)) delete lastSig[k];
      save(); renderCtl(); render(true);
    };
  }

  function download(name, text) {
    const url = URL.createObjectURL(new Blob([text], { type: "text/plain" }));
    const a = document.createElement("a");
    a.href = url; a.download = name; document.body.appendChild(a); a.click();
    setTimeout(() => { URL.revokeObjectURL(url); a.remove(); }, 1000);
  }

  load().then(mount);
})();
