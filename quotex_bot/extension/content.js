/*
 * QX Recorder v3 — content script (isolated world)
 *
 * inject.js → ফ্রেম → core.js: tick/candle/payout → প্রতিটা অ্যাসেটে পূর্ণ বিশ্লেষণ
 *   (১০টা ক্যান্ডেল প্যাটার্ন + RSI/BB/EMA/Stoch/MACD + গবেষণা-মডেল) → "পরের ক্যান্ডেল" prediction
 *   + ৩-মিনিটের rsi_bb_rev সিগন্যাল → ভার্চুয়াল ফরওয়ার্ড-টেস্ট → প্যানেল
 *
 * "সব মার্কেট স্ক্যান" (ঐচ্ছিক, ডিফল্ট বন্ধ): প্রতি মিনিটে খোলা অ্যাসেটগুলোর ক্যান্ডেল-ইতিহাস চায়
 *   (শুধু history/load — inject.js-এর whitelist অন্য কিছু পাঠাতে দেয় না)।
 * কোনো Buy/Sell বাটনে হাত দেয় না, কোনো অর্ডার পাঠায় না।
 */
(function () {
  "use strict";
  const C = window.QXCore;
  const MODEL = window.QXModel;
  const FAST = window.QXModelFast; // গরম হওয়ার সময় (৬০–২৫৯ ক্যান্ডেল) v1 মডেল
  if (!C || window.__qxrContent) return;
  window.__qxrContent = true;

  const DEFAULTS = {
    minPayout: 90, manualPayout: 0, minLevel: "c1", beep: true, otcSignals: true,
    scanAll: false, scanMax: 25, scanMinPayout: 80, collapsed: false, onlySignals: false,
  };
  let cfg = Object.assign({}, DEFAULTS);
  const book = new C.CandleBook(3000);
  let fwd = new C.ForwardTester({ expiry: 3 });
  const parseState = {};
  const payouts = {}, openFlag = {}, lastPrice = {}, analysis = {}, lastSig = {};
  let frames = 0, tickCount = 0, clockOffset = 0, lastTickWall = 0, lastScanMinute = 0, scanSent = 0, histFrames = 0;
  const unknown = [];
  const eventCounts = {}, outSamples = [], replySamples = [];
  let lastReqAt = 0;
  const SENSITIVE = /email|token|session|ssid|password|auth|balance|profile|name|phone|uid|user|deal|order/i;
  const redact = (t) => t.slice(0, 400).replace(/[\w.+-]+@[\w-]+\.[\w.]+/g, "<email>");

  const nowS = () => Date.now() / 1000 + clockOffset;
  const isOtc = (s) => /_otc$/i.test(s);

  // ------------------------------------------------------------ storage
  const store = chrome.storage && chrome.storage.local;
  function load() {
    if (!store) return Promise.resolve();
    return store.get(["qxr_cfg", "qxr_candles", "qxr_done"]).then((s) => {
      if (s.qxr_cfg) cfg = Object.assign({}, DEFAULTS, s.qxr_cfg);
      if (s.qxr_candles) for (const sym of Object.keys(s.qxr_candles)) book.prefill(sym, s.qxr_candles[sym]);
      if (Array.isArray(s.qxr_done)) fwd.done = s.qxr_done.filter((t) => t.kind); // v1-এর পুরোনো ফল বাদ
    }).catch(() => {});
  }
  function save() {
    if (!store) return;
    const cs = {};
    for (const sym of Object.keys(book.closed)) cs[sym] = book.closed[sym].slice(-1500);
    store.set({ qxr_cfg: cfg, qxr_candles: cs, qxr_done: fwd.done.slice(-8000) }).catch(() => {});
  }

  // ------------------------------------------------------------ frames
  window.addEventListener("message", (ev) => {
    if (ev.source !== window || !ev.data) return;
    if (ev.data.__qxr_out === 1) {                       // ওয়েবসাইট নিজে যা চাইল (চার্ট/ইতিহাস ইভেন্ট)
      const t = String(ev.data.text || "");
      if (!SENSITIVE.test(t)) { outSamples.push(t); if (outSamples.length > 40) outSamples.shift(); }
      return;
    }
    if (ev.data.__qxr !== 1) return;
    frames++;
    {
      const t = ev.data.text;
      const m = typeof t === "string" && t.match(/^\d+-?\["([\w\/\-]+)"/);
      if (m) eventCounts[m[1]] = (eventCounts[m[1]] || 0) + 1;
      // আমাদের অনুরোধের পরের ৫ সেকেন্ডে আসা (tick নয় এমন) ফ্রেমের নমুনা — উত্তরের ফরম্যাট বোঝার জন্য
      if (lastReqAt && Date.now() - lastReqAt < 5000 && replySamples.length < 40 && typeof t === "string" &&
          !/quotes\/stream|depth\/change/.test(t) && !/^\u0004?\[\["/.test(t) && !SENSITIVE.test(t)) {
        replySamples.push(redact(t));
      }
    }
    const r = C.parseFrame(ev.data.text, parseState);
    Object.assign(payouts, r.payouts);
    if (r.open) Object.assign(openFlag, r.open);
    for (const h of r.history) { histFrames++; prefillHistory(h); }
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
    let candles = h.candles;
    if (!candles.length && h.ticks.length) {
      const tmp = new C.CandleBook(5000);
      for (const [ts, px] of h.ticks) tmp.addTick(h.asset, ts, px);
      candles = tmp.get(h.asset);
    }
    if (!candles.length) return;
    if (lastPrice[h.asset] == null) lastPrice[h.asset] = candles[candles.length - 1].c;
    const maxT = Math.floor(nowS() / 60) * 60 - 60; // শুধু বন্ধ ক্যান্ডেল
    const added = book.prefill(h.asset, candles, maxT);
    for (const c of added) onCandle(h.asset, c);
    if (!added.length && !analysis[h.asset]) refreshAnalysis(h.asset); // প্রথমবার: শুধু বিশ্লেষণ দেখাও
  }

  setInterval(() => {
    for (const [sym, c] of book.closeStale(nowS())) onCandle(sym, c);
    scanTick();
    render();
  }, 1000);
  setInterval(save, 30000);

  // ------------------------------------------------------------ analysis + signals
  function payoutFor(sym) {
    if (cfg.manualPayout > 0) return cfg.manualPayout / 100;
    return payouts[sym] != null ? payouts[sym] : null;
  }

  function contiguousTail(cs) {
    let i = cs.length - 1;
    while (i > 0 && cs[i].t - cs[i - 1].t === 60) i--;
    return cs.slice(i);
  }

  function refreshAnalysis(sym) {
    const cs = contiguousTail(book.get(sym));
    let a = C.analyze(cs, MODEL, { minLevel: cfg.minLevel });
    if (!a && FAST) {
      a = C.analyze(cs, FAST, { minLevel: cfg.minLevel });
      if (a) a.fast = true;
    }
    analysis[sym] = a;
    return a;
  }

  function onCandle(sym, candle) {
    for (const t of fwd.onClosed(sym, candle)) {
      const key = sym + "|" + (t.kind === "next1f" ? "next1" : t.kind);
      if (t.res !== null && lastSig[key] && lastSig[key].S === t.S) lastSig[key].result = t.res;
    }
    if (candle.t < nowS() - 150) return; // পুরোনো ব্যাকফিল ক্যান্ডেলে সিগন্যাল নয়
    const a = refreshAnalysis(sym);
    if (!a || a.t !== candle.t) return;
    if (isOtc(sym) && !cfg.otcSignals) return;
    const p = payoutFor(sym);
    if (p == null) return;
    // ভার্চুয়াল হিসাব সব payout-এ রাখা হয় (নির্ভুলতা payout-এর ওপর নির্ভর করে না; লাভ/ক্ষতি আসল payout দিয়ে),
    // কিন্তু ব্যানার/শব্দ শুধু payout ≥ ন্যূনতম হলে
    const alert = p * 100 >= cfg.minPayout;
    let fired = false;
    const kind = a.fast ? "next1f" : "next1";
    if (a.strong && fwd.add(sym, candle.t, a.dir, p, kind, 1)) {
      lastSig[sym + "|next1"] = { dir: a.dir, S: candle.t, payout: p, prob: a.dir > 0 ? a.pUp : 1 - a.pUp, alert, fast: !!a.fast };
      fired = fired || alert;
    }
    if (a.rsibb && fwd.add(sym, candle.t, a.rsibb, p, "rsibb", 3)) {
      lastSig[sym + "|rsibb"] = { dir: a.rsibb, S: candle.t, payout: p, alert };
      fired = fired || alert;
    }
    if (fired && cfg.beep) beep(a.dir > 0 ? 880 : 440);
  }

  function beep(freq) {
    try {
      const ac = new (window.AudioContext || window.webkitAudioContext)();
      const o = ac.createOscillator(), g = ac.createGain();
      o.frequency.value = freq; g.gain.value = 0.05;
      o.connect(g); g.connect(ac.destination); o.start(); o.stop(ac.currentTime + 0.25);
    } catch (e) { /* ignore */ }
  }

  // ------------------------------------------------------------ all-markets scanner (opt-in)
  let scanQueue = [];
  const manualQueue = [];
  function requestHistory(sym, n, big) {
    const have = contiguousTail(book.get(sym)).length;
    const t = Math.floor(n);
    // offset = সেকেন্ড (pyquotex: period*200)। প্রথমবার ৬০০ ক্যান্ডেল, পরে শুধু শেষ ১০টা
    // pyquotex-এর মতো ২০০ ক্যান্ডেলের টুকরো (offset 12000s); বড় অনুরোধ সার্ভার উপেক্ষা করতে পারে
    const payload = { asset: sym, index: t, time: t, offset: big || have < 150 ? 12000 : 600, period: 60 };
    window.postMessage({ __qxr_cmd: 1, text: '42["history/load",' + JSON.stringify(payload) + "]" }, window.location.origin);
    scanSent++;
    lastReqAt = Date.now();
  }
  function scanTick() {
    const n = nowS();
    for (let k = 0; k < 2 && manualQueue.length; k++) requestHistory(manualQueue.shift(), n, true);
    if (!cfg.scanAll) { scanQueue = []; return; }
    const minute = Math.floor(n / 60);
    if (n - minute * 60 >= 2 && minute !== lastScanMinute) {
      lastScanMinute = minute;
      const syms = Object.keys(payouts)
        .filter((s) => openFlag[s] !== false && payouts[s] * 100 >= cfg.scanMinPayout)
        .sort((a, b) => payouts[b] - payouts[a])
        .slice(0, Math.max(1, Math.min(60, cfg.scanMax)));
      scanQueue = syms.slice();
    }
    // প্রতি সেকেন্ডে ৩টা অনুরোধ (ধীরে, যাতে ওয়েবসাইটে চাপ না পড়ে)
    for (let k = 0; k < 3 && scanQueue.length; k++) requestHistory(scanQueue.shift(), n, false);
  }

  // ------------------------------------------------------------ UI
  const box = document.createElement("div");
  box.id = "qxr-panel";
  box.innerHTML = '<div id="qxr-head">📊 QX Recorder v3.2 <span id="qxr-tog">–</span></div>' +
    '<div id="qxr-body"><div id="qxr-live"></div><div id="qxr-ctl"></div></div>';
  function mount() {
    if (!document.body) return setTimeout(mount, 300);
    document.body.appendChild(box);
    if (cfg.pos && cfg.pos.left) {
      box.style.left = cfg.pos.left; box.style.top = cfg.pos.top; box.style.right = "auto";
    }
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
    window.addEventListener("mouseup", () => {
      if (on && el.style.left) { cfg.pos = { left: el.style.left, top: el.style.top }; save(); }
      on = false;
    });
  }

  const pct = (x) => (isFinite(x) ? (x * 100).toFixed(1) + "%" : "–");
  const esc = (s) => String(s).replace(/[&<>"]/g, (ch) => ({ "&": "&amp;", "<": "&lt;", ">": "&gt;", '"': "&quot;" }[ch]));
  const arrow = (d) => (d > 0 ? '<span class="up">▲ CALL</span>' : '<span class="dn">▼ PUT</span>');
  const vote = (v) => (v > 0 ? '<span class="up">↑</span>' : v < 0 ? '<span class="dn">↓</span>' : "·");

  function statLine(label, st) {
    return `<div class="qxr-stat"><b>${label}</b>: ${st.n} ট্রেড, জয় ${pct(st.wr)} (BE ${pct(st.be)})` +
      (st.n ? `, 95%: ${pct(st.lo)}–${pct(st.hi)}, ${st.pnl >= 0 ? "+" : ""}${st.pnl.toFixed(1)}$/১$` : "") +
      ` — <i>${st.verdict}</i></div>`;
  }

  function sigCell(key, expiry, n) {
    const ls = lastSig[key];
    if (!ls) return "";
    const entryAt = ls.S + 60, expAt = ls.S + 60 * (expiry + 1);
    if (ls.result === undefined && n < expAt + 10) {
      if (!ls.alert) return `<span class="virt" title="payout কম — শুধু ভার্চুয়াল হিসাবের জন্য">${ls.dir > 0 ? "▲" : "▼"} ভার্চুয়াল</span>`;
      return `${arrow(ls.dir)}` + (n < entryAt + 8 ? " <b class='now'>এখন!</b>" : ` <small>${Math.max(0, Math.round(expAt - n))}s</small>`);
    }
    if (ls.result !== undefined && n < expAt + 120) {
      return `${arrow(ls.dir)} ${ls.result === 1 ? "✅" : ls.result === -1 ? "❌" : "＝"}`;
    }
    return "";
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
    const n = nowS();
    const live = Date.now() - lastTickWall < 10000;
    const secLeft = 60 - Math.floor(n % 60);
    let html = `<div class="qxr-status ${live ? "ok" : "bad"}">${live ? "● লাইভ" : "○ ডাটা নেই — চার্ট খোলা? রিফ্রেশ দাও"}` +
      ` | ফ্রেম ${frames} | tick ${tickCount}` + ` | ইতিহাস ${histFrames}` + (scanSent ? ` (অনুরোধ ${scanSent})` : "") +
      ` | পরের ক্যান্ডেল ${secLeft}s</div>`;

    // সক্রিয় "পরের ক্যান্ডেল" সিগন্যাল ব্যানার
    const act = Object.keys(lastSig).filter((k) => k.endsWith("|next1")).map((k) => [k.split("|")[0], lastSig[k]])
      .filter(([, s]) => s.alert && s.result === undefined && n < s.S + 60 + 8).sort((a, b) => b[1].prob - a[1].prob);
    if (act.length) {
      html += act.slice(0, 3).map(([sym, s]) => `<div class="qxr-banner ${s.dir > 0 ? "bup" : "bdn"}">🔔 ${esc(sym)} ${arrow(s.dir)}` +
        ` — পরের ক্যান্ডেল (১ মিনিট), মডেল-সম্ভাবনা ${pct(s.prob)}, payout ${Math.round(s.payout * 100)}%</div>`).join("");
    }

    const best = Object.keys(payouts).filter((s) => openFlag[s] !== false && payouts[s] * 100 >= cfg.minPayout)
      .sort((a, b) => payouts[b] - payouts[a]).slice(0, 8);
    if (best.length) {
      html += `<div class="qxr-best">💡 এখন সবচেয়ে বেশি payout (খোলা): ` +
        best.map((s) => `<b>${esc(s.replace("_otc", " OTC"))}</b> ${Math.round(payouts[s] * 100)}%`).join(", ") +
        ` — এগুলোর ট্যাব খুলে রাখো</div>`;
    }
    const syms = Array.from(new Set(Object.keys(lastPrice).concat(Object.keys(analysis)))).filter((s) => analysis[s] || lastPrice[s] != null);
    syms.sort((a, b) => ((analysis[b] && analysis[b].conf) || -1) - ((analysis[a] && analysis[a].conf) || -1));
    html += '<table class="qxr-tab"><tr><th>অ্যাসেট</th><th>payout</th><th>পরের ক্যান্ডেল</th><th>প্যাটার্ন</th>' +
      '<th title="RSI · Bollinger · EMA ট্রেন্ড · Stochastic · MACD">R B E S M</th><th>১মি</th><th>৩মি</th></tr>';
    let shown = 0;
    for (const sym of syms) {
      const a = analysis[sym];
      const p = payoutFor(sym);
      const s1 = sigCell(sym + "|next1", 1, n), s3 = sigCell(sym + "|rsibb", 3, n);
      if (cfg.onlySignals && !s1 && !s3 && !(a && a.strong)) continue;
      if (++shown > 40) break;
      const otc = isOtc(sym) ? ' <span class="otc">OTC</span>' : "";
      const have = contiguousTail(book.get(sym)).length;
      let pred = `<small>গরম হচ্ছে ${have}/60 (~${Math.max(1, 60 - have)} মিনিট, বা 📥)</small>`, pats = "", votes = "";
      if (a) {
        const prob = a.dir > 0 ? a.pUp : 1 - a.pUp;
        pred = `${a.dir > 0 ? '<span class="up">▲</span>' : '<span class="dn">▼</span>'} ${pct(prob)} <small class="lv${a.strong ? " strong" : ""}">${a.level}</small>` +
          (a.fast ? ` <small class="fast" title="পূর্ণ মডেলের জন্য ১৫০ ক্যান্ডেল লাগে; ততক্ষণ দ্রুত v1 মডেল">দ্রুত ${have}/150</small>` : "");
        pats = a.patterns.map((x) => `<span class="${x.dir > 0 ? "up" : "dn"}">${esc(x.name)}</span>`).join(", ") || "<small>—</small>";
        votes = ["RSI", "BB", "EMA", "Stoch", "MACD"].map((k) => vote(a.votes[k])).join(" ");
      }
      const low = p != null && p * 100 < cfg.minPayout;
      const payCell = p == null ? "?" : `<span class="${low ? "low" : ""}" title="${low ? "ন্যূনতম payout-এর নিচে: সিগন্যাল শুধু ভার্চুয়াল হিসাবে, শব্দ/ব্যানার নেই" : ""}">${Math.round(p * 100)}%${low ? " ⛔" : ""}</span>`;
      html += `<tr><td>${esc(sym)}${otc}</td><td>${payCell}</td><td>${pred}</td>` +
        `<td class="pats">${pats}</td><td>${votes}</td><td>${s1}</td><td>${s3}</td></tr>`;
    }
    html += "</table>";
    html += statLine("পরের ক্যান্ডেল · আসল মার্কেট", fwd.stats((t) => t.kind === "next1" && !t.otc));
    html += statLine("পরের ক্যান্ডেল · OTC (যাচাইহীন)", fwd.stats((t) => t.kind === "next1" && t.otc));
    const fs_ = fwd.stats((t) => t.kind === "next1f");
    if (fs_.n) html += statLine("দ্রুত মডেল (গরম হওয়ার সময়)", fs_);
    html += statLine("৩মি RSI+BB · আসল", fwd.stats((t) => t.kind === "rsibb" && !t.otc));
    html += statLine("৩মি RSI+BB · OTC", fwd.stats((t) => t.kind === "rsibb" && t.otc));
    box.querySelector("#qxr-live").innerHTML = html;
  }

  function renderCtl() {
    box.querySelector("#qxr-ctl").innerHTML = `<div class="qxr-cfg">
        ন্যূনতম payout <input id="qxr-min" type="number" value="${cfg.minPayout}">%
        ম্যানুয়াল payout <input id="qxr-man" type="number" value="${cfg.manualPayout}" title="0 = ওয়েবসাইট থেকে পড়া">%
        সিগন্যাল লেভেল <select id="qxr-lv">${[["c2", "মাঝারি+ (সেরা ২%)"], ["c1", "শক্ত+ (সেরা ১%)"], ["c05", "খুব শক্ত (সেরা ০.৫%)"]]
    .map(([k, t]) => `<option value="${k}"${cfg.minLevel === k ? " selected" : ""}>${t}</option>`).join("")}</select><br>
        <label><input id="qxr-scan" type="checkbox" ${cfg.scanAll ? "checked" : ""}>সব মার্কেট স্ক্যান</label>
        সর্বোচ্চ <input id="qxr-smax" type="number" value="${cfg.scanMax}">টা, payout ≥ <input id="qxr-smin" type="number" value="${cfg.scanMinPayout}">%<br>
        <label><input id="qxr-beep" type="checkbox" ${cfg.beep ? "checked" : ""}>শব্দ</label>
        <label><input id="qxr-otc" type="checkbox" ${cfg.otcSignals ? "checked" : ""}>OTC সিগন্যাল</label>
        <label><input id="qxr-only" type="checkbox" ${cfg.onlySignals ? "checked" : ""}>শুধু সিগন্যাল-ওয়ালা সারি</label>
      </div>
      <div class="qxr-btns"><button id="qxr-hist" title="খোলা অ্যাসেটগুলোর শেষ ৬০০ ক্যান্ডেল একবার আনে — সাথে সাথে বিশ্লেষণ শুরু">📥 ইতিহাস আনো</button><button id="qxr-csv">ক্যান্ডেল CSV</button><button id="qxr-sig">সিগন্যাল CSV</button>
      <button id="qxr-dbg">ডিবাগ</button><button id="qxr-reset">রিসেট</button></div>
      <div class="qxr-warn">⚠️ শিক্ষা/ডেমো টুল — কোনো ট্রেড করে না। "পরের ক্যান্ডেল" মডেল v3.2 (না-দেখা গোল্ড ২০২৪–২৫):
      শক্ত ≈ ৫৭.৬%, খুব শক্ত ≈ ৬০.৪% ঠিক — কিন্তু মাত্র ০.২–০.৫% ক্যান্ডেলে। payout ৮৬%-এ break-even ৫৩.৮%, ৮০%-এ ৫৫.৬%।
      OTC-তে যাচাই হয়নি — নিচের হিসাবে ৩০০+ ট্রেড না হওয়া পর্যন্ত বিশ্বাস কোরো না।</div>`;
    wire();
  }

  function wire() {
    const num = (id, key, lo, hi) => {
      const el = box.querySelector(id);
      if (el) el.onchange = () => { cfg[key] = Math.min(hi, Math.max(lo, Number(el.value) || 0)); el.value = cfg[key]; save(); render(true); };
    };
    num("#qxr-min", "minPayout", 0, 100); num("#qxr-man", "manualPayout", 0, 100);
    const lv = box.querySelector("#qxr-lv");
    if (lv) lv.onchange = () => { if (["c2", "c1", "c05"].includes(lv.value)) cfg.minLevel = lv.value; save(); render(true); };
    num("#qxr-smax", "scanMax", 1, 60); num("#qxr-smin", "scanMinPayout", 0, 100);
    const chk = (id, key, confirmMsg) => {
      const el = box.querySelector(id);
      if (el) el.onchange = () => {
        if (el.checked && confirmMsg && !confirm(confirmMsg)) { el.checked = false; return; }
        cfg[key] = el.checked; save(); render(true);
      };
    };
    chk("#qxr-beep", "beep"); chk("#qxr-otc", "otcSignals"); chk("#qxr-only", "onlySignals");
    chk("#qxr-scan", "scanAll", "সব মার্কেট স্ক্যান: প্রতি মিনিটে খোলা অ্যাসেটগুলোর ক্যান্ডেল-ইতিহাস ওয়েবসাইটের কাছে চাওয়া হবে " +
      "(চার্টে অ্যাসেট বদলালে ওয়েবসাইট নিজেও এটাই চায়)। কোনো ট্রেড/অর্ডার পাঠানো হয় না। তবু Quotex এটাকে অস্বাভাবিক " +
      "কার্যকলাপ ভাবতে পারে — শুধু ডেমো অ্যাকাউন্টে চালাও। চালু করবে?");
    box.querySelector("#qxr-hist").onclick = () => {
      if (!cfg.histOk && !confirm("খোলা অ্যাসেটগুলোর শেষ ৬০০টা ক্যান্ডেল ওয়েবসাইটের কাছে একবার চাওয়া হবে " +
        "(চার্টে অ্যাসেট বদলালে ওয়েবসাইট নিজেও এটাই চায়)। কোনো ট্রেড/অর্ডার পাঠানো হয় না। শুধু ডেমোতে ব্যবহার করো। চালাবে?")) return;
      cfg.histOk = true; save();
      const syms = Array.from(new Set(Object.keys(lastPrice).concat(Object.keys(analysis))));
      for (const sym of syms) if (!manualQueue.includes(sym)) manualQueue.push(sym);
    };
    box.querySelector("#qxr-csv").onclick = () => download("qx_candles.csv", C.toCSV(book));
    box.querySelector("#qxr-sig").onclick = () => {
      const rows = ["signal_candle_utc,symbol,kind,expiry_min,direction,payout,entry,result"].concat(fwd.done.map((t) =>
        [new Date(t.S * 1000).toISOString().slice(0, 19).replace("T", " "), t.sym, t.kind, t.expiry, t.dir > 0 ? "CALL" : "PUT",
          t.payout, t.entry, t.res === 1 ? "WIN" : t.res === -1 ? "LOSS" : "DRAW"].join(",")));
      download("qx_signals.csv", rows.join("\n") + "\n");
    };
    box.querySelector("#qxr-dbg").onclick = () => download("qx_debug.json", JSON.stringify(
      { version: 3, frames, tickCount, histFrames, scanSent, eventCounts, outSamples, replySamples,
        payouts, open: openFlag, symbols: Object.keys(lastPrice),
        candles: Object.fromEntries(Object.keys(book.closed).map((k) => [k, book.closed[k].length])), unknownSamples: unknown }, null, 1));
    box.querySelector("#qxr-reset").onclick = () => {
      if (!confirm("সব জমানো ক্যান্ডেল আর ফলাফল মুছবে?")) return;
      book.closed = {}; fwd = new C.ForwardTester({ expiry: 3 });
      for (const k of Object.keys(lastSig)) delete lastSig[k];
      for (const k of Object.keys(analysis)) delete analysis[k];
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
