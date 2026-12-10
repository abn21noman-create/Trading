/*
 * QX Recorder v3.7.1 — content script (isolated world)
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
    minPayout: 80, manualPayout: 0, minLevel: "c1", beep: true, otcSignals: true,
    scanAll: false, scanMax: 25, scanMinPayout: 80, collapsed: false, onlySignals: false,
    tab: "sig", mini: false, voice: false, histOk: false, deepHist: true, deepMax: 3000,
    bridge: false, bridgeCode: "", device: "", archOn: false, archDays: 30,
  };
  let cfg = Object.assign({}, DEFAULTS);
  const book = new C.CandleBook(3000);
  let fwd = new C.ForwardTester({ expiry: 3 });
  const parseState = {};
  const payouts = {}, openFlag = {}, lastPrice = {}, analysis = {}, lastSig = {}, lastTickAt = {}, lastRepair = {};
  let frames = 0, tickCount = 0, clockOffset = 0, lastTickWall = 0, lastScanMinute = 0, scanSent = 0, histFrames = 0;
  const unknown = [];
  const eventCounts = {}, outSamples = [], replySamples = [];
  let lastReqAt = 0, deepReq = 0;
  const deep = {};                       // sym -> {reqAt, lastOldest, stalls, start}
  // 🧪 স্ব-পরীক্ষা: জমা প্রতিটা ক্যান্ডেলে "মডেল তখন কী বলত, আর পরের ক্যান্ডেলে কী হলো"
  const newAgg = () => ({ all: [0, 0], c5: [0, 0], c2: [0, 0], c1: [0, 0], c05: [0, 0] });
  const newBand = () => ({ p90: newAgg(), p80: newAgg(), plow: newAgg(), pna: newAgg() });
  let evalSt = { done: {}, agg: { otc: newAgg(), real: newAgg() }, band: newBand(), rows: [] };
  // 🛰 লাইভ ব্রিজ: বন্ধ ক্যান্ডেল + স্ট্যাটাস ব্যবহারকারীর নিজের Supabase-এ (background.js হয়ে)
  const bridgeSent = {};                 // sym -> Set(t)
  const bridgeEvents = [];
  const bridge = { busy: false, sent: 0, lastOk: 0, lastErr: "", lastTry: 0, lastStatus: 0 };
  // 📦 v3.7 আর্কাইভ: খোলা চার্টের অনেক পুরোনো ইতিহাস (দিন/মাস/বছর) → সরাসরি ব্রিজে, ব্রাউজারে জমা না রেখে।
  // পথে প্রতিটা ক্যান্ডেলে মডেলের স্ব-পরীক্ষাও হয় (archAgg) — এক বছরের ডাটায় মডেল আসলে কেমন, সেটা জানা যায়।
  const arch = {};                       // sym -> {cur, target, got, state, reqAt, stalls, lastCur, buf, evalHi, ev, from}
  const archQueue = [];                  // ব্রিজে যাওয়ার অপেক্ষায় থাকা আর্কাইভ ক্যান্ডেল
  let archAgg = newAgg(), archReq = 0, archUp = 0;
  const ARCH_GAP_MS = 2500, ARCH_QMAX = 8000, ARCH_BUFMAX = 2600;
  const SENSITIVE = /email|token|session|ssid|password|auth|balance|profile|name|phone|uid|user|deal|order/i;
  const redact = (t) => t.slice(0, 400).replace(/[\w.+-]+@[\w-]+\.[\w.]+/g, "<email>");

  const nowS = () => Date.now() / 1000 + clockOffset;
  const isOtc = (s) => /_otc$/i.test(s);

  // ------------------------------------------------------------ storage
  const store = chrome.storage && chrome.storage.local;
  function load() {
    if (!store) return Promise.resolve();
    return store.get(["qxr_cfg", "qxr_candles", "qxr_done", "qxr_eval", "qxr_arch"]).then((s) => {
      if (s.qxr_arch && s.qxr_arch.syms) {
        if (s.qxr_arch.agg) archAgg = s.qxr_arch.agg;
        archUp = s.qxr_arch.up || 0;
        for (const [k, a] of Object.entries(s.qxr_arch.syms)) {
          arch[k] = Object.assign({ reqAt: 0, stalls: 0, lastCur: null, buf: [] }, a);
          arch[k].evalHi = Math.min(a.evalHi || a.cur, a.cur);   // বাফার হারিয়েছে → cur থেকে আবার
        }
      }
      if (s.qxr_eval && s.qxr_eval.agg) {
        evalSt.agg = s.qxr_eval.agg; evalSt.rows = s.qxr_eval.rows || [];
        if (s.qxr_eval.band) evalSt.band = s.qxr_eval.band;
        for (const k of Object.keys(s.qxr_eval.done || {})) evalSt.done[k] = new Set(s.qxr_eval.done[k]);
      }
      if (s.qxr_cfg) cfg = Object.assign({}, DEFAULTS, s.qxr_cfg);
      if (!/^[a-z0-9]{16}$/.test(cfg.device || "")) {
        const a = "abcdefghijklmnopqrstuvwxyz0123456789";
        cfg.device = Array.from({ length: 16 }, () => a[Math.floor(Math.random() * 36)]).join("");
      }
      if (!cfg.v34) {
        // v3.4: লাইভ ডাটা দেখাল Quotex শুধু খোলা চার্টের history/load-এর উত্তর দেয় → সব-মার্কেট স্ক্যান অপচয়।
        // আগে স্ক্যানে সম্মতি দিয়ে থাকলে সেটা "খোলা চার্টের ফাঁক ভরা"-র সম্মতি হিসেবে ধরা হয়।
        if (cfg.scanAll) cfg.histOk = true;
        cfg.scanAll = false; cfg.v34 = true;
      }
      if (s.qxr_candles) for (const sym of Object.keys(s.qxr_candles)) book.prefill(sym, s.qxr_candles[sym]);
      if (Array.isArray(s.qxr_done)) fwd.done = s.qxr_done.filter((t) => t.kind); // v1-এর পুরোনো ফল বাদ
    }).catch(() => {});
  }
  function save() {
    if (!store) return;
    const cs = {};
    // সাম্প্রতিক ১৫টা অ্যাসেটের ৩০০০টা পর্যন্ত ক্যান্ডেল রাখা হয় (স্ব-পরীক্ষা আর ভবিষ্যতের OTC ট্রেনিংয়ের ডাটা), বাকিগুলোর ৪০০টা
    const syms = Object.keys(book.closed).filter((s) => book.closed[s].length)
      .sort((a, b) => book.closed[b][book.closed[b].length - 1].t - book.closed[a][book.closed[a].length - 1].t);
    syms.forEach((sym, i) => { cs[sym] = book.closed[sym].slice(i < 15 ? -3000 : -400); });
    const done = {};
    for (const k of Object.keys(evalSt.done)) if (cs[k]) done[k] = Array.from(evalSt.done[k]).slice(-4000);
    const asyms = {};
    for (const [k, a] of Object.entries(arch)) {
      asyms[k] = { cur: a.cur, target: a.target, got: a.got, state: a.state, evalHi: a.evalHi, ev: a.ev, from: a.from, limitAt: a.limitAt || 0 };
    }
    store.set({ qxr_cfg: cfg, qxr_candles: cs, qxr_done: fwd.done.slice(-8000), qxr_arch: { syms: asyms, agg: archAgg, up: archUp },
      qxr_eval: { agg: evalSt.agg, band: evalSt.band, rows: evalSt.rows.slice(-10000), done } }).catch(() => {});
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
      lastTickAt[sym] = Date.now();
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

  /** history ফ্রেম → ক্যান্ডেল। candles আর ticks দুটোই ব্যবহার হয়: candles সাধারণত কয়েক মিনিট আগে শেষ হয়,
   *  বাকি মিনিটগুলো আসে কাঁচা tick (history: [[ts, price, dir]]) হিসেবে — আগে এগুলো বাদ পড়ত, তাই ফাঁক হতো। */
  function historyCandles(h) {
    const byT = new Map();
    if (h.ticks.length) {
      const tmp = new C.CandleBook(5000);
      const ticks = h.ticks.slice().sort((a, b) => a[0] - b[0]);
      for (const [ts, px] of ticks) tmp.addTick(h.asset, ts, px);
      const firstMin = Math.floor(ticks[0][0] / 60) * 60;
      for (const c of tmp.get(h.asset)) {
        if (c.t === firstMin && ticks[0][0] - firstMin > 3) continue;   // মিনিটের মাঝখান থেকে শুরু → আধা ক্যান্ডেল, বাদ
        byT.set(c.t, c);
      }
      const lv = tmp.live[h.asset], cur = book.live[h.asset];
      // চলমান ক্যান্ডেল ট্যাব বদলের পর মাঝখান থেকে শুরু হলে: ইতিহাসের tick দিয়ে আসল open/high/low বসাও
      if (lv && cur && lv.t === cur.t && !(lv.t === firstMin && ticks[0][0] - firstMin > 3) && lv.n > 0) {
        cur.o = lv.o; cur.h = Math.max(cur.h, lv.h); cur.l = Math.min(cur.l, lv.l); cur.n = (cur.n || 0) + lv.n;
      }
    }
    for (const c of h.candles) byT.set(c.t, Object.assign({ n: 1000 }, c));   // সার্ভারের ক্যান্ডেলই আসল
    return Array.from(byT.values()).sort((a, b) => a.t - b.t);
  }

  function prefillHistory(h) {
    if (h.period && h.period !== 60) return;
    let candles = historyCandles(h);
    const ar = arch[h.asset];
    if (ar && candles.length && candles[0].t < ar.cur) {
      // আর্কাইভের উত্তর: cur-এর আগের ক্যান্ডেল বইয়ে নয়, সরাসরি আর্কাইভে (বই ৩০০০-এ সীমিত)
      archAdd(h.asset, ar, candles.filter((c) => c.t < ar.cur));
      candles = candles.filter((c) => c.t >= ar.cur);
    }
    if (!candles.length) return;
    if (lastPrice[h.asset] == null) lastPrice[h.asset] = candles[candles.length - 1].c;
    const maxT = Math.floor(nowS() / 60) * 60 - 60; // শুধু বন্ধ ক্যান্ডেল
    const added = book.prefill(h.asset, candles, maxT);
    for (const c of added) onCandle(h.asset, c);
    refreshAnalysis(h.asset);          // ফাঁক ভরলে / পুরোনো ক্যান্ডেল ঠিক হলে সাথে সাথে নতুন বিশ্লেষণ
  }

  /** শেষ বন্ধ ক্যান্ডেল কত মিনিট পুরোনো (চলমান ক্যান্ডেল থাকলে 0) */
  function staleMin(sym) {
    if (book.live[sym]) return 0;
    const cs = book.get(sym);
    if (!cs.length) return 0;
    const m = Math.floor((nowS() - (cs[cs.length - 1].t + 60)) / 60);
    return m >= 2 ? m : 0;
  }
  /** এখন চার্টে খোলা অ্যাসেট (Quotex শুধু এটারই লাইভ দাম পাঠায়) */
  function activeSym() {
    let best = null, bt = Date.now() - 15000;
    for (const s of Object.keys(lastTickAt)) if (lastTickAt[s] > bt) { bt = lastTickAt[s]; best = s; }
    return best;
  }

  setInterval(() => {
    for (const [sym, c] of book.closeStale(nowS())) onCandle(sym, c);
    scanTick();
    evalTick();
    archEval(120);
    bridgeTick();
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
      if (t.res !== null && cfg.bridge && bridgeEvents.length < 200) bridgeEvents.push(["signal", Object.assign({}, t)]);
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
    const prob = a.dir > 0 ? a.pUp : 1 - a.pUp;
    let t1 = null;
    if (a.strong && (t1 = fwd.add(sym, candle.t, a.dir, p, kind, 1))) {
      Object.assign(t1, { alert, prob, level: a.level });
      lastSig[sym + "|next1"] = { dir: a.dir, S: candle.t, payout: p, prob, alert, fast: !!a.fast, level: a.level };
      fired = fired || alert;
    }
    let t3 = null;
    if (a.rsibb && (t3 = fwd.add(sym, candle.t, a.rsibb, p, "rsibb", 3))) {
      t3.alert = alert;
      lastSig[sym + "|rsibb"] = { dir: a.rsibb, S: candle.t, payout: p, alert };
      fired = fired || alert;
    }
    if (fired && cfg.beep) beep(a.dir > 0 ? 880 : 440);
    if (fired && cfg.voice && t1 && alert) speak(sym, a.dir);
  }

  function speak(sym, dir) {
    try {
      const u = new SpeechSynthesisUtterance(sym.replace("_otc", " O T C").replace(/^(\w{3})(\w{3})/, "$1 $2") + (dir > 0 ? ", call" : ", put"));
      u.lang = "en-US"; u.rate = 1.05;
      window.speechSynthesis.speak(u);
    } catch (e) { /* ignore */ }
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
  function requestHistory(sym, n, big, endT) {
    const have = contiguousTail(book.get(sym)).length;
    const t = Math.floor(endT || n);
    // offset = সেকেন্ড (pyquotex: period*200)। প্রথমবার ৬০০ ক্যান্ডেল, পরে শুধু শেষ ১০টা
    // pyquotex-এর মতো ২০০ ক্যান্ডেলের টুকরো (offset 12000s); বড় অনুরোধ সার্ভার উপেক্ষা করতে পারে
    const payload = { asset: sym, index: t, time: t, offset: big || have < 150 ? 12000 : 600, period: 60 };
    window.postMessage({ __qxr_cmd: 1, text: '42["history/load",' + JSON.stringify(payload) + "]" }, window.location.origin);
    scanSent++;
    lastReqAt = Date.now();
    lastRepair[sym] = Date.now();        // একই অ্যাসেটে ৬০ সেকেন্ডের মধ্যে দ্বিতীয় "ফাঁক ভরা" অনুরোধ নয়
  }
  /** 📚 গভীর ইতিহাস: খোলা চার্টের অ্যাসেটের আরো পুরোনো ক্যান্ডেল, ২০০-র টুকরোয়, ৪ সেকেন্ডে একটা অনুরোধ।
   *  (Quotex শুধু খোলা চার্টের history/load-এর উত্তর দেয়।) পরপর ৩বার নতুন কিছু না এলে ওই অ্যাসেটে থামে। */
  function deepTick(sym, n) {
    const cs = book.get(sym);
    if (cs.length < 150 || cs.length >= Math.min(3000, cfg.deepMax || 3000)) return;
    const d = deep[sym] || (deep[sym] = { reqAt: 0, lastOldest: null, stalls: 0, start: cs.length });
    if (d.stalls >= 3 || Date.now() - d.reqAt < 4000) return;
    const oldest = cs[0].t;
    d.stalls = d.lastOldest === oldest ? d.stalls + 1 : 0;
    if (d.stalls >= 3) return;
    d.lastOldest = oldest; d.reqAt = Date.now();
    deepReq++;
    requestHistory(sym, n, true, oldest);
  }

  /** 📦 আর্কাইভ: খোলা চার্টের অ্যাসেটের আরো পুরোনো ইতিহাস, cfg.archDays দিন পর্যন্ত, ২.৫ সেকেন্ডে একটা ২০০-ক্যান্ডেলের অনুরোধ।
   *  📚 গভীর ইতিহাস (৩০০০) শেষ হলে শুরু হয়। ক্যান্ডেল ব্রিজে যায়, ব্রাউজারে জমে না। ব্রিজ ধীর হলে থামে (archQueue)।
   *  পরপর ৪টা অনুরোধে আরো পুরোনো কিছু না এলে ধরা হয় সার্ভার এর বেশি পুরোনো ইতিহাস দেয় না ("সীমা")। */
  function archTick(sym, n) {
    const cs = book.get(sym);
    if (cs.length < 150) return false;
    const d = deep[sym];
    const full = cs.length >= Math.min(3000, cfg.deepMax || 3000);
    if (!full && cfg.deepHist && !(d && d.stalls >= 3)) return false;     // আগে 📚 শেষ হোক
    const target = Math.floor(n) - Math.max(1, Math.min(365, cfg.archDays || 30)) * 86400;
    let a = arch[sym];
    if (!a) {
      a = arch[sym] = { cur: cs[0].t, from: cs[0].t, target, got: 0, state: "run", reqAt: 0, stalls: 0, lastCur: null,
        buf: cs.slice(0, 600).map((c) => Object.assign({}, c)), evalHi: cs[Math.min(149, cs.length - 1)].t, ev: newAgg() };
    }
    a.target = target;
    if (a.state === "done" && a.cur > target + 60) a.state = "run";      // দিন বাড়ানো হলে আবার চলবে
    if (a.state !== "run") return true;
    if (a.cur <= a.target) { a.state = "done"; return true; }
    if (archQueue.length > ARCH_QMAX || a.buf.length > ARCH_BUFMAX) return true;   // ব্রিজ/পরীক্ষা পিছিয়ে আছে
    if (Date.now() - a.reqAt < ARCH_GAP_MS) return true;
    if (a.lastCur !== a.cur) { a.stalls = 0; a.probe = 0; } else a.stalls++;
    // v3.7.1: একই জায়গায় ৩বার খালি → ফাঁক হতে পারে (সার্ভার বন্ধ ছিল ইত্যাদি) → ২০০ মিনিট করে আরো পেছনে খোঁজো,
    // মোট ২৪টা ধাপ (৮০ ঘণ্টা)। তাতেও কিছু না এলে ধরা হয় এটাই সার্ভারের সবচেয়ে পুরোনো ইতিহাস।
    if (a.stalls >= 3) a.probe = (a.probe || 0) + 1;
    if ((a.probe || 0) > 24) { a.state = "limit"; a.limitAt = a.cur; return true; }
    a.lastCur = a.cur; a.reqAt = Date.now(); archReq++;
    requestHistory(sym, n, true, a.cur - (a.probe || 0) * 12000);
    return true;
  }
  function archAdd(sym, a, old) {
    const first = a.buf.length ? Math.min(a.buf[0].t, a.cur) : a.cur;
    const m = new Map();
    for (const c of old) if (c.t < first && c.t % 60 === 0 && isFinite(c.o) && isFinite(c.c)) m.set(c.t, c);
    if (!m.size) return;
    const add = Array.from(m.values()).sort((x, y) => x.t - y.t)
      .map((c) => ({ t: c.t, o: c.o, h: c.h, l: c.l, c: c.c, n: c.n != null ? c.n : 1000 }));
    a.buf = add.concat(a.buf);
    a.cur = add[0].t; a.got += add.length;
    if (cfg.bridge) for (const c of add) archQueue.push({ s: sym, t: c.t, o: c.o, h: c.h, l: c.l, c: c.c, n: c.n | 0, p: "" });
  }
  /** 📦 আর্কাইভ ক্যান্ডেলে স্ব-পরীক্ষা (নতুন থেকে পুরোনোর দিকে), প্রতি সেকেন্ডে সর্বোচ্চ budget ms */
  function archEval(budget) {
    if (!MODEL || !MODEL.levels) return;
    const t0 = Date.now(), L = MODEL.levels;
    for (const sym of Object.keys(arch)) {
      const a = arch[sym], B = a.buf;
      if (!B || B.length < 151) continue;
      let j = B.length - 1;
      while (j >= 0 && B[j].t >= a.evalHi) j--;
      for (; j >= 149; j--) {
        if (Date.now() - t0 > budget) break;
        const c = B[j], nx = B[j + 1];
        a.evalHi = c.t;
        if (!nx || nx.t !== c.t + 60 || nx.c === nx.o || (nx.n > 0 && nx.n < 20)) continue;
        let st = j;
        while (st > 0 && j - st < 599 && B[st].t - B[st - 1].t === 60) st--;
        if (j - st < 149) continue;
        const r = C.analyze(B.slice(st, j + 1), MODEL, {});
        if (!r) continue;
        const hit = (nx.c > nx.o) === (r.dir > 0) ? 1 : 0;
        for (const g of [a.ev, archAgg]) {
          g.all[0]++; g.all[1] += hit;
          for (const k of ["c5", "c2", "c1", "c05"]) if (r.conf >= L[k]) { g[k][0]++; g[k][1] += hit; }
        }
      }
      // যাচাই শেষ হওয়া নতুন দিকের ক্যান্ডেল ফেলে দাও (evalHi-এর ক্যান্ডেলটা রাখো — আগেরটার "পরের ক্যান্ডেল")
      const k = B.findIndex((x) => x.t >= a.evalHi);
      if (k >= 0 && k + 1 < B.length) a.buf = B.slice(0, k + 1);
      if (Date.now() - t0 > budget) return;
    }
  }
  function archStartStop() {
    if (cfg.archOn) { cfg.archOn = false; save(); renderCtl(); render(true); return; }
    if (!cfg.bridge || !cfg.bridgeCode) { alert("আগে 🛰 লাইভ ব্রিজ চালু করো — আর্কাইভ ক্যান্ডেল ব্রাউজারে নয়, ব্রিজে জমা হয়।"); return; }
    if (!confirm(`📦 আর্কাইভ: খোলা চার্টের অ্যাসেটের গত ${cfg.archDays} দিনের ১-মিনিট ক্যান্ডেল ওয়েবসাইটের কাছে ২০০-র টুকরোয় চাওয়া হবে ` +
      "(২.৫ সেকেন্ডে একটা অনুরোধ — চার্ট পেছনে স্ক্রল করলে ওয়েবসাইট নিজেও এটাই চায়), আর তোমার Supabase-এ পাঠানো হবে। " +
      "কোনো ট্রেড/অর্ডার পাঠানো হয় না। শুধু ডেমোতে চালাও। চালু করবে?")) return;
    cfg.histOk = true; cfg.archOn = true;
    for (const a of Object.values(arch)) if (a.state === "limit" || a.state === "stop") { a.state = "run"; a.stalls = 0; a.probe = 0; a.lastCur = null; }
    save(); renderCtl(); render(true);
  }
  const fmtD = (t) => new Date(t * 1000).toISOString().slice(0, 10);
  function archLine(sym) {
    const a = arch[sym];
    if (!a) return "";
    const span = Math.max(1, a.from - a.target), doneP = Math.min(1, (a.from - a.cur) / span);
    const st = { run: "চলছে", done: "✅ শেষ", limit: "⛔ সার্ভার এর আগের ইতিহাস দিল না", stop: "থামানো" }[a.state] || a.state;
    return `${nice(sym)}: ${fmtD(a.cur)} পর্যন্ত · ${a.got.toLocaleString()} ক্যান্ডেল · ${Math.round(doneP * 100)}% · ${st}`;
  }

  /** 🧪 প্রতি সেকেন্ডে ~৪০ms: এখনো যাচাই না হওয়া ক্যান্ডেলগুলোতে মডেল চালাও (শুধু ওই সময় পর্যন্ত ডাটা দিয়ে) */
  function evalTick() {
    if (!MODEL || !MODEL.levels) return;
    const t0 = Date.now(), L = MODEL.levels;
    for (const sym of Object.keys(book.closed)) {
      const cs = book.closed[sym];
      const done = evalSt.done[sym] || (evalSt.done[sym] = new Set());
      let start = 0;
      for (let i = 1; i <= cs.length; i++) {
        if (i < cs.length && cs[i].t - cs[i - 1].t === 60) continue;
        for (let j = start + 149; j < i - 1; j++) {
          if (done.has(cs[j].t)) continue;
          done.add(cs[j].t);
          const nx = cs[j + 1];
          if (nx.n > 0 && nx.n < 20) continue;                 // আধা ক্যান্ডেল (ট্যাব বদলের মাঝখানে) — বাদ
          if (nx.c === nx.o) continue;                          // ড্র
          const a = C.analyze(cs.slice(Math.max(start, j - 599), j + 1), MODEL, {});
          if (!a) continue;
          const hit = (nx.c > nx.o) === (a.dir > 0) ? 1 : 0;
          const pay = payoutFor(sym);
          const bk = pay == null ? "pna" : pay >= 0.895 ? "p90" : pay >= 0.795 ? "p80" : "plow";
          for (const g of [evalSt.agg[isOtc(sym) ? "otc" : "real"], evalSt.band[bk]]) {
            g.all[0]++; g.all[1] += hit;
            for (const k of ["c5", "c2", "c1", "c05"]) if (a.conf >= L[k]) { g[k][0]++; g[k][1] += hit; }
          }
          evalSt.rows.push([sym, cs[j].t, a.dir, +a.conf.toFixed(4), hit, pay == null ? "" : pay]);
          if (evalSt.rows.length > 12000) evalSt.rows.splice(0, 2000);
          if (Date.now() - t0 > 40) return;
        }
        start = i;
      }
    }
  }

  /** 🛰 প্রতি ১৫ সেকেন্ডে: এখনো না-পাঠানো বন্ধ ক্যান্ডেল (সর্বোচ্চ ১৫০০টা); প্রতি ৬০ সেকেন্ডে স্ট্যাটাস */
  function bridgeSend(fn, body) {
    return new Promise((res) => {
      try {
        if (typeof chrome === "undefined" || !chrome.runtime || !chrome.runtime.sendMessage) return res({ ok: false, err: "runtime নেই" });
        chrome.runtime.sendMessage({ type: "qxr_bridge", code: cfg.bridgeCode, fn, body }, (r) => {
          const le = chrome.runtime.lastError;
          res(r || { ok: false, err: (le && le.message) || "উত্তর নেই" });
        });
      } catch (e) { res({ ok: false, err: String(e).slice(0, 120) }); }
    });
  }
  function statusPayload() {
    const act = activeSym(), a = act && analysis[act];
    const top = Object.keys(payouts).filter((s) => openFlag[s] !== false).sort((x, y) => payouts[y] - payouts[x]).slice(0, 20);
    const ar = {};
    for (const [k, a] of Object.entries(arch)) ar[k] = { cur: a.cur, from: a.from, target: a.target, got: a.got, state: a.state, ev: a.ev };
    return { v: "3.7.1", at: Math.floor(nowS()), active: act, arch: { on: cfg.archOn, days: cfg.archDays, req: archReq, up: archUp, queue: archQueue.length, agg: archAgg, syms: ar }, live: act && book.live[act] ? book.live[act] : null,
      pred: a ? { pUp: +a.pUp.toFixed(4), level: a.level, fast: !!a.fast, t: a.t } : null,
      payouts: Object.fromEntries(top.map((s) => [s, payouts[s]])), selftest: evalSt.agg, band: evalSt.band,
      frames, tickCount, histFrames, deepReq, minPayout: cfg.minPayout, minLevel: cfg.minLevel,
      candles: Object.fromEntries(Object.keys(book.closed).map((k) => [k, book.closed[k].length])) };
  }
  async function bridgeTick() {
    if (!cfg.bridge || !cfg.bridgeCode || bridge.busy || Date.now() - bridge.lastTry < 15000) return;
    bridge.busy = true; bridge.lastTry = Date.now();
    try {
      const rows = [], marks = [];
      for (const sym of Object.keys(book.closed)) {
        const sent = bridgeSent[sym] || (bridgeSent[sym] = new Set());
        const p = payoutFor(sym);
        for (const c of book.closed[sym]) {
          if (sent.has(c.t)) continue;
          rows.push({ s: sym, t: c.t, o: c.o, h: c.h, l: c.l, c: c.c, n: c.n | 0, p: p == null ? "" : p });
          marks.push([sent, c.t]);
          if (rows.length >= 1500) break;
        }
        if (rows.length >= 1500) break;
      }
      if (rows.length) {
        const r = await bridgeSend("qx_candles", { p_device: cfg.device, p_rows: rows });
        if (r.ok) { for (const [s, t] of marks) s.add(t); bridge.sent += rows.length; bridge.lastOk = Date.now(); bridge.lastErr = ""; }
        else { bridge.lastErr = r.err || "ত্রুটি"; return; }
      }
      if (archQueue.length) {
        const batch = archQueue.slice(0, 1900);
        const r = await bridgeSend("qx_candles", { p_device: cfg.device, p_rows: batch });
        if (r.ok) { archQueue.splice(0, batch.length); archUp += batch.length; bridge.lastOk = Date.now(); bridge.lastErr = ""; }
        else {
          bridge.lastErr = r.err || "ত্রুটি";
          if (/storage full/.test(bridge.lastErr)) { cfg.archOn = false; archQueue.length = 0; bridge.lastErr = "ডাটাবেস প্রায় ভর্তি (৪০০MB) — আর্কাইভ বন্ধ"; }
          return;
        }
        if (archQueue.length > 2000) bridge.lastTry = Date.now() - 12000;   // জমে থাকলে ৩ সেকেন্ড পর আবার
      }
      if (Date.now() - bridge.lastStatus > 60000) {
        bridge.lastStatus = Date.now();
        bridgeEvents.push(["status", statusPayload()]);
      }
      while (bridgeEvents.length) {
        const [kind, data] = bridgeEvents[0];
        const r = await bridgeSend("qx_event", { p_device: cfg.device, p_kind: kind, p_data: data });
        if (!r.ok) { bridge.lastErr = r.err || "ত্রুটি"; break; }
        bridgeEvents.shift(); bridge.lastOk = Date.now(); bridge.lastErr = "";
      }
    } finally { bridge.busy = false; }
  }

  function scanTick() {
    const n = nowS();
    for (let k = 0; k < 2 && manualQueue.length; k++) requestHistory(manualQueue.shift(), n, true);
    // খোলা চার্টের অ্যাসেটে ফাঁক থাকলে (১৫০-এর কম টানা ক্যান্ডেল) মিনিটে সর্বোচ্চ একবার ইতিহাস চাও —
    // ব্যবহারকারী আগে "ইতিহাস আনো"-তে সম্মতি দিয়ে থাকলে
    const act = activeSym();
    if (cfg.histOk && act && contiguousTail(book.get(act)).length < 150 && Date.now() - (lastRepair[act] || 0) > 60000) {
      lastRepair[act] = Date.now();
      requestHistory(act, n, true);
    } else if (cfg.histOk && act && !(cfg.archOn && cfg.bridge && archTick(act, n)) && cfg.deepHist) deepTick(act, n);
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

  // ------------------------------------------------------------ UI (v3.3)
  const box = document.createElement("div");
  box.id = "qxr-panel";
  box.innerHTML =
    '<div id="qxr-head"><span class="qxr-logo">◆</span><b>QX AI সিগন্যাল</b><small class="ver">v3.7.1</small><span id="qxr-dot" class="dot"></span><span id="qxr-br" class="br"></span>' +
    '<span id="qxr-timer" class="pill">--s</span><span class="sp"></span>' +
    '<span id="qxr-mini" class="hbtn" title="ছোট/বড় ভিউ">◱</span><span id="qxr-tog" class="hbtn" title="লুকাও/দেখাও">–</span></div>' +
    '<div id="qxr-prog"><i></i></div>' +
    '<div id="qxr-body"><div id="qxr-tabs"></div><div id="qxr-live"></div><div id="qxr-ctl"></div></div>';

  const TABS = [["sig", "🎯 সিগন্যাল"], ["all", "📋 সব অ্যাসেট"], ["stats", "📊 ফলাফল"], ["set", "⚙️ সেটিংস"]];

  function mount() {
    if (!document.body) return setTimeout(mount, 300);
    document.body.appendChild(box);
    if (cfg.pos && cfg.pos.left) {
      box.style.left = cfg.pos.left; box.style.top = cfg.pos.top; box.style.right = "auto";
    }
    box.querySelector("#qxr-tog").onclick = () => { cfg.collapsed = !cfg.collapsed; save(); render(true); };
    box.querySelector("#qxr-mini").onclick = () => { cfg.mini = !cfg.mini; save(); render(true); };
    // বাটন/ট্যাব: event delegation (প্রতি সেকেন্ডে HTML নতুন হলেও কাজ করে)
    box.addEventListener("click", (e) => {
      const el = e.target && e.target.closest ? e.target.closest("[data-act]") : null;
      if (!el) return;
      const act = el.getAttribute("data-act");
      if (act === "tab") { cfg.tab = el.getAttribute("data-tab"); save(); render(true); }
      else if (act === "hist") askHistory();
    });
    makeDraggable(box, box.querySelector("#qxr-head"));
    renderCtl();
    render(true);
  }
  window.__qxrTest = { setTab: (t) => { cfg.tab = t; render(true); } };   // শুধু টেস্টের জন্য

  function makeDraggable(el, handle) {
    let sx, sy, ox, oy, on = false;
    handle.addEventListener("mousedown", (e) => {
      if (e.target.classList && e.target.classList.contains("hbtn")) return;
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
  const nice = (s) => esc(s.replace(/_otc$/i, "").replace(/^([A-Z]{3})([A-Z]{3})$/, "$1/$2"));
  const otcTag = (s) => (isOtc(s) ? ' <span class="otc">OTC</span>' : "");
  const arrow = (d) => (d > 0 ? '<span class="up">▲ CALL</span>' : '<span class="dn">▼ PUT</span>');
  const vote = (v) => (v > 0 ? '<span class="up">↑</span>' : v < 0 ? '<span class="dn">↓</span>' : '<span class="mut">·</span>');
  const hhmm = (S) => { const d = new Date((S + 60 - clockOffset) * 1000); return String(d.getHours()).padStart(2, "0") + ":" + String(d.getMinutes()).padStart(2, "0"); };
  const LVCLS = { "খুব শক্ত": "lv4", "শক্ত": "lv3", "মাঝারি": "lv2", "হালকা": "lvh", "দুর্বল": "lv1" };
  const badge = (lv) => `<span class="badge ${LVCLS[lv] || "lv1"}">${lv}</span>`;
  function probBar(a) {
    const prob = a.dir > 0 ? a.pUp : 1 - a.pUp;
    const w = Math.min(100, Math.max(4, (prob - 0.5) / 0.12 * 100));     // ৫০% → খালি, ৬২%+ → পূর্ণ
    return `<span class="pbar ${a.dir > 0 ? "pu" : "pd"}"><i style="width:${w.toFixed(0)}%"></i></span>` +
      `<span class="pnum">${a.dir > 0 ? '<span class="up">▲</span>' : '<span class="dn">▼</span>'} ${pct(prob)}</span>`;
  }
  function wrBar(st) {
    if (!st.n) return '<div class="wr"><i style="width:0"></i></div>';
    const w = Math.max(0, Math.min(100, (st.wr - 0.4) / 0.3 * 100)), be = Math.max(0, Math.min(100, (st.be - 0.4) / 0.3 * 100));
    return `<div class="wr"><i class="${st.wr >= st.be ? "g" : "r"}" style="width:${w.toFixed(0)}%"></i><b style="left:${be.toFixed(0)}%" title="break-even ${pct(st.be)}"></b></div>`;
  }
  const VERD = { "প্রমাণিত লাভজনক": "vg", "প্রমাণিত লোকসান": "vr", "এখনো অনিশ্চিত": "vy" };
  function statCard(label, st) {
    return `<div class="card stat"><div class="row"><b>${label}</b><span class="verd ${VERD[st.verdict] || "vn"}">${st.verdict}</span></div>` +
      wrBar(st) +
      `<div class="mut">${st.n} ট্রেড · জয় <b class="${st.n && st.wr >= st.be ? "up" : st.n ? "dn" : ""}">${pct(st.wr)}</b> · BE ${pct(st.be)}</div>` +
      (st.n ? `<div class="mut small">লাভ/ক্ষতি <b class="${st.pnl >= 0 ? "up" : "dn"}">${(st.pnl >= 0 ? "+" : "") + st.pnl.toFixed(1)}$</b> (প্রতি ট্রেডে $১) · 95%: ${pct(st.lo)}–${pct(st.hi)}</div>` : "") + "</div>";
  }
  // পুরোনো টেক্সট-লাইন (সারাংশে ব্যবহার)
  function statLine(label, st) {
    return `<div class="qxr-stat"><b>${label}</b>: ${st.n} ট্রেড, জয় ${pct(st.wr)} (BE ${pct(st.be)})` +
      (st.n ? `, ${st.pnl >= 0 ? "+" : ""}${st.pnl.toFixed(1)}$/১$` : "") + ` — <i>${st.verdict}</i></div>`;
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

  function symsList() {
    const syms = Array.from(new Set(Object.keys(lastPrice).concat(Object.keys(analysis)))).filter((s) => analysis[s] || lastPrice[s] != null);
    const act = activeSym();
    const key = (s) => (s === act ? 10 : staleMin(s) ? -2 + 1 / (1 + staleMin(s)) : (analysis[s] && analysis[s].conf) || -1);
    syms.sort((a, b) => key(b) - key(a));   // চার্টের অ্যাসেট আগে, তারপর টাটকা (আত্মবিশ্বাস অনুযায়ী), পুরোনোগুলো শেষে
    return syms;
  }
  function bestPayouts(k) {
    return Object.keys(payouts).filter((s) => openFlag[s] !== false && payouts[s] * 100 >= cfg.minPayout)
      .sort((a, b) => payouts[b] - payouts[a]).slice(0, k);
  }
  function lowPay(sym) { const p = payoutFor(sym); return p != null && p * 100 < cfg.minPayout; }
  function payCell(sym) {
    const p = payoutFor(sym);
    if (p == null) return "?";
    const low = p * 100 < cfg.minPayout;
    return `<span class="${low ? "low" : "payok"}" title="${low ? "ন্যূনতম payout-এর নিচে: সিগন্যাল শুধু ভার্চুয়াল, শব্দ/ব্যানার নেই" : ""}">${Math.round(p * 100)}%${low ? " ⛔" : ""}</span>`;
  }
  function warmText(sym) {
    const have = contiguousTail(book.get(sym)).length;
    return `<small class="mut" title="টানা ক্যান্ডেল কম। ট্যাবটায় ক্লিক করো বা 📥 চাপো">⏳ গরম হচ্ছে ${have}/60 <a data-act="hist">📥</a></small>`;
  }
  function staleText(m) {
    return `<small class="stale" title="Quotex শুধু খোলা চার্টের লাইভ দাম পাঠায়। এই ট্যাবে একবার ক্লিক করলেই নতুন ক্যান্ডেল আসবে">⏸ ${m} মিনিট পুরোনো — ট্যাবে ক্লিক করো</small>`;
  }

  function activeCard() {
    const s = activeSym();
    if (!s) return '<div class="card act"><b>📈 চার্টে এখন:</b> <span class="mut">লাইভ দাম আসছে না — Quotex-এ একটা চার্ট খোলো</span></div>';
    const a = analysis[s], have = contiguousTail(book.get(s)).length;
    let body;
    if (!a) body = warmText(s);
    else body = `${probBar(a)} ${badge(a.level)}` + (a.fast ? ` <small class="fast" title="পূর্ণ মডেলের জন্য ১৫০ টানা ক্যান্ডেল লাগে">দ্রুত ${have}/150</small>` : "");
    return `<div class="card act"><div class="row"><span><b>📈 চার্টে এখন:</b> <b>${nice(s)}</b>${otcTag(s)} ${payCell(s)}</span>` +
      `<span class="mut small">${have} টানা ক্যান্ডেল</span></div><div class="arow">${body}</div></div>`;
  }

  // ---------- 🎯 সিগন্যাল ট্যাব
  function tabSignals(n) {
    let h = "";
    const act = Object.keys(lastSig).filter((k) => k.endsWith("|next1")).map((k) => [k.split("|")[0], lastSig[k]])
      .filter(([, s]) => s.alert && s.result === undefined && n < s.S + 60 + 8).sort((a, b) => b[1].prob - a[1].prob);
    if (act.length) {
      for (const [sym, s] of act.slice(0, 2)) {
        const left = Math.max(0, Math.round(s.S + 60 + 8 - n));
        h += `<div class="hero ${s.dir > 0 ? "hup" : "hdn"}">` +
          `<div class="hrow"><span class="hsym">🔔 ${nice(sym)}${otcTag(sym)}</span>${badge(s.level || "শক্ত")}</div>` +
          `<div class="hdir">${s.dir > 0 ? "▲ CALL (উপরে)" : "▼ PUT (নিচে)"}</div>` +
          `<div class="hrow"><span>সম্ভাবনা <b>${pct(s.prob)}</b> · payout <b>${Math.round(s.payout * 100)}%</b> · মেয়াদ <b>১ মিনিট</b></span>` +
          `<span class="hleft">${left > 0 ? "এখনই · " + left + "s" : "শুরু হয়ে গেছে"}</span></div>` +
          (s.fast ? '<div class="mut small">দ্রুত মডেল (ইতিহাস কম) — কম নির্ভরযোগ্য</div>' : "") + "</div>";
      }
    }
    h += activeCard();
    if (!act.length) {
      const cand = symsList().filter((s) => analysis[s] && !staleMin(s) && s !== activeSym()).slice(0, 4);
      const L = (MODEL && MODEL.levels) || {};
      const need = L[cfg.minLevel] || 0.044;
      h += `<div class="card wait"><div class="row"><b>⏳ শক্ত সিগন্যালের অপেক্ষা</b><span class="mut">পরের হিসাব ${60 - Math.floor(n % 60)}s পরে</span></div>`;
      if (!cand.length) {
        h += `<div class="mut small">অন্য কোনো অ্যাসেটে এখন টাটকা ডাটা নেই।</div>`;
      }
      for (const sym of cand) {
        const a = analysis[sym];
        const fill = Math.min(100, a.conf / need * 100);
        h += `<div class="cand"><span class="csym">${nice(sym)}${otcTag(sym)}</span>${probBar(a)}` +
          `<span class="near" title="শক্ত সিগন্যালের সীমার কত কাছে"><i style="width:${fill.toFixed(0)}%"></i></span>${badge(a.level)}` +
          `${lowPay(sym) ? '<span class="low small">⛔</span>' : ""}</div>`;
      }
      const stale = symsList().filter((s) => staleMin(s) > 0);
      if (stale.length) {
        h += `<div class="mut small">⏸ পুরোনো ডাটা: ${stale.slice(0, 6).map((s) => nice(s) + " " + staleMin(s) + "মি").join(", ")}${stale.length > 6 ? " …" : ""}</div>`;
      }
      h += `<div class="mut small">Quotex শুধু <b>খোলা চার্টের</b> লাইভ দাম পাঠায়। অন্য ট্যাবে ক্লিক করলে সাথে সাথে সেটার ক্যান্ডেল আসে আর ১–২ সেকেন্ডে পূর্বাভাস দেখায়। ` +
        `শক্ত সিগন্যাল কম আসে (প্রতি অ্যাসেটে গড়ে ২–৩ ঘণ্টায় একটা), তাই বেশি payout-এর ট্যাবগুলোতে ঘুরে ঘুরে দেখো।</div></div>`;
    }
    const best = bestPayouts(6);
    if (best.length) {
      h += `<div class="chips"><span class="mut">💡 বেশি payout:</span> ` +
        best.map((s) => `<span class="chip${lastPrice[s] != null ? " on" : ""}" title="${lastPrice[s] != null ? "ট্যাব খোলা আছে" : "Quotex-এ এই ট্যাব খোলো"}">${nice(s)}${isOtc(s) ? " OTC" : ""} ${Math.round(payouts[s] * 100)}%</span>`).join("") + "</div>";
    }
    {
      const g = evalSt.agg, n = g.otc.all[0] + g.real.all[0], s1 = g.otc.c1[0] + g.real.c1[0], w1 = g.otc.c1[1] + g.real.c1[1];
      const s5 = g.otc.c5[0] + g.real.c5[0], w5 = g.otc.c5[1] + g.real.c5[1];
      if (n) h += `<div class="chips"><span class="mut">🧪 স্ব-পরীক্ষা:</span> <span class="chip">${n} ক্যান্ডেল যাচাই</span>` +
        `<span class="chip">হালকা+ ${s5}টা${s5 ? " · " + pct(w5 / s5) : ""}</span><span class="chip">শক্ত+ ${s1}টা${s1 ? " · " + pct(w1 / s1) : ""}</span> <a data-act="tab" data-tab="stats">বিস্তারিত →</a></div>`;
    }
    // সাম্প্রতিক সিগন্যাল
    const rec = fwd.open.concat(fwd.done).filter((t) => t.kind !== "rsibb").sort((a, b) => b.S - a.S).slice(0, 8);
    h += `<div class="card"><div class="row"><b>🕘 সাম্প্রতিক "পরের ক্যান্ডেল" সিগন্যাল</b>`;
    const st = fwd.stats((t) => t.kind === "next1");
    h += `<span class="mut">মোট ${st.n} · জয় ${pct(st.wr)}</span></div>`;
    if (!rec.length) h += '<div class="mut small">এখনো নেই।</div>';
    for (const t of rec) {
      const res = t.res === undefined ? "⏳" : t.res === 1 ? "✅" : t.res === -1 ? "❌" : "＝";
      h += `<div class="rec"><span class="mut">${hhmm(t.S)}</span><span>${nice(t.sym)}${otcTag(t.sym)}</span>${arrow(t.dir)}` +
        `<span class="mut">${t.prob ? pct(t.prob) : ""}</span><span>${Math.round(t.payout * 100)}%</span>` +
        `<span>${t.alert === false ? '<span class="virt">ভার্চুয়াল</span>' : ""}${t.kind === "next1f" ? '<span class="virt">দ্রুত</span>' : ""}</span><span class="res">${res}</span></div>`;
    }
    h += "</div>";
    return h;
  }

  // ---------- 📋 সব অ্যাসেট
  function tabAll(n) {
    let h = '<table class="qxr-tab"><tr><th>অ্যাসেট</th><th>payout</th><th>পরের ক্যান্ডেল</th><th>লেভেল</th>' +
      '<th title="RSI · Bollinger · EMA ট্রেন্ড · Stochastic · MACD">RBESM</th><th>১মি</th><th>৩মি</th></tr>';
    const actS = activeSym();
    let shown = 0;
    for (const sym of symsList()) {
      const a = analysis[sym];
      const s1 = sigCell(sym + "|next1", 1, n), s3 = sigCell(sym + "|rsibb", 3, n);
      if (cfg.onlySignals && !s1 && !s3 && !(a && a.strong)) continue;
      if (++shown > 40) break;
      const have = contiguousTail(book.get(sym)).length;
      const sm = staleMin(sym);
      let pred = warmText(sym), lv = "", pats = "", votes = "";
      if (sm) pred = staleText(sm);
      else if (a) {
        pred = probBar(a);
        lv = badge(a.level) + (a.fast ? ` <small class="fast" title="পূর্ণ মডেলের জন্য ১৫০ টানা ক্যান্ডেল লাগে; ততক্ষণ দ্রুত v1 মডেল">${have}/150</small>` : "");
        pats = a.patterns.map((x) => (x.dir > 0 ? "▲" : "▼") + x.name).join(", ");
        votes = ["RSI", "BB", "EMA", "Stoch", "MACD"].map((k) => vote(a.votes[k])).join("");
      }
      const colspan = sm || !a ? ' colspan="3"' : "";
      h += `<tr class="${sym === actS ? "actrow" : ""}"><td title="${esc(sym)}${pats ? " · প্যাটার্ন: " + esc(pats) : ""}">${sym === actS ? "📈" : ""}${nice(sym)}${otcTag(sym)}${pats ? ' <span class="pat">🕯</span>' : ""}</td>` +
        `<td>${payCell(sym)}</td><td${colspan}>${pred}</td>${colspan ? "" : `<td>${lv}</td><td class="votes">${votes}</td>`}<td>${s1}</td><td>${s3}</td></tr>`;
    }
    h += "</table>";
    if (!shown) h += '<div class="mut">এখনো কোনো অ্যাসেটের ডাটা নেই — Quotex-এ চার্ট/ট্যাব খোলো।</div>';
    h += '<div class="mut small">📈 = এখন চার্টে খোলা (শুধু এটার লাইভ দাম আসে)। 🕯 = ক্যান্ডেল প্যাটার্ন আছে (নামের ওপর মাউস রাখলে দেখায়)। প্যাটার্ন আর ইন্ডিকেটর শেখার জন্য দেখানো। গবেষণায় এগুলো একা পরের ক্যান্ডেল বলতে পারে না (≈৫০%); সিদ্ধান্ত মডেলের সম্ভাবনা দিয়ে।</div>';
    return h;
  }

  // ---------- 📊 ফলাফল
  function wilson(n, w) {
    if (!n) return [0, 1];
    const z = 1.96, p = w / n, d = 1 + z * z / n, c = (p + z * z / (2 * n)) / d, e = z * Math.sqrt(p * (1 - p) / n + z * z / (4 * n * n)) / d;
    return [c - e, c + e];
  }
  function evalCard() {
    const cnt = (k) => evalSt.agg.otc[k][0] + evalSt.agg.real[k][0];
    if (!cnt("all")) return '<div class="card"><b>🧪 মডেলের স্ব-পরীক্ষা</b><div class="mut small">কমপক্ষে ১৫১টা টানা ক্যান্ডেল জমলে শুরু হবে।</div></div>';
    const be = 1 / (1 + 0.92);
    const rows = [["all", "সব ক্যান্ডেল", "≈৫০% হওয়াই স্বাভাবিক"], ["c5", "হালকা+ (সেরা ৫%)", ""], ["c2", "মাঝারি+ (সেরা ২%)", ""], ["c1", "শক্ত+ (সেরা ১%)", ""], ["c05", "খুব শক্ত (সেরা ০.৫%)", ""]];
    let h = '<div class="card"><div class="row"><b>🧪 মডেলের স্ব-পরীক্ষা (জমা প্রতিটা ক্যান্ডেলে)</b><span class="mut small">BE @৯২% = ' + pct(be) + "</span></div>" +
      '<table class="qxr-tab ev"><tr><th>লেভেল</th><th>বাজার</th><th>ক্যান্ডেল</th><th>সঠিক</th><th>95% ব্যবধান</th><th>রায়</th></tr>';
    for (const [k, label, note] of rows) {
      for (const mk of ["otc", "real"]) {
        const [n, w] = evalSt.agg[mk][k];
        if (!n && (mk === "real" || k !== "all")) continue;
        const [lo, hi] = wilson(n, w);
        const verdict = k === "all" ? `<span class="mut">${note}</span>` : n < 100 ? '<span class="mut">ডাটা কম</span>' :
          lo > be ? '<span class="up">লাভজনক মনে হচ্ছে</span>' : hi < be ? '<span class="dn">লোকসান</span>' : '<span class="mut">অনিশ্চিত</span>';
        h += `<tr><td>${label}</td><td>${mk === "otc" ? "OTC" : "আসল"}</td><td>${n}</td><td class="${k !== "all" && n >= 30 ? (w / n >= be ? "up" : "dn") : ""}">${pct(w / n)}</td>` +
          `<td class="mut">${n ? pct(lo) + "–" + pct(hi) : ""}</td><td>${verdict}</td></tr>`;
      }
    }
    h += "</table>";
    const bands = [["p90", "payout ৯০%+", 0.92], ["p80", "payout ৮০–৮৯%", 0.85], ["plow", "payout ৮০%-এর নিচে", 0.75], ["pna", "payout অজানা", null]];
    if (bands.some(([k]) => evalSt.band[k].all[0])) {
      h += '<div class="row" style="margin-top:6px"><b>💰 payout অনুযায়ী</b><span class="mut small">কম payout-এর অ্যাসেট কি বেশি নির্ভুল?</span></div>' +
        '<table class="qxr-tab ev"><tr><th>দল</th><th>ক্যান্ডেল · সঠিক</th><th>হালকা+</th><th>শক্ত+</th><th>BE</th></tr>';
      const cell = (x) => (x[0] ? `${x[0]} · ${pct(x[1] / x[0])}` : '<span class="mut">—</span>');
      for (const [k, label, pay] of bands) {
        const g = evalSt.band[k];
        if (!g.all[0]) continue;
        h += `<tr><td>${label}</td><td>${cell(g.all)}</td><td>${cell(g.c5)}</td><td>${cell(g.c1)}</td><td class="mut">${pay ? pct(1 / (1 + pay)) : "—"}</td></tr>`;
      }
      h += '</table><div class="mut small">payout ধরা হয়েছে পরীক্ষার সময়ের (বর্তমান) payout। BE = ওই দলের সাধারণ payout-এ break-even। কম payout মানে বেশি নির্ভুল হতে হয় — তাই কম payout তখনই ভালো, যদি সেখানে নির্ভুলতা BE-এর চেয়ে বেশি বাড়ে।</div>';
    }
    h +=
      `<div class="mut small">প্রতিটা জমা ক্যান্ডেলে দেখা হয়: শুধু ওই সময় পর্যন্ত ডাটা দিয়ে মডেল কী বলত, আর পরের ক্যান্ডেলে আসলে কী হলো। এটা আসল ট্রেড নয়, কিন্তু প্রতিটা ট্যাব-ক্লিকে শত শত পরীক্ষা হয়। ` +
      `"শক্ত+" লেভেলে ৩০০+ নমুনা না জমা পর্যন্ত কোনো সিদ্ধান্ত নিয়ো না।${deepReq ? ` · 📚 গভীর ইতিহাসের অনুরোধ ${deepReq}` : ""}</div></div>`;
    return h;
  }

  function archCard() {
    if (!archAgg.all[0] && !Object.keys(arch).length) return "";
    const be = 1 / (1 + 0.92);
    let h = '<div class="card"><div class="row"><b>📦 আর্কাইভ স্ব-পরীক্ষা (পুরোনো ইতিহাসে)</b><span class="mut small">BE @৯২% = ' + pct(be) + "</span></div>" +
      '<table class="qxr-tab ev"><tr><th>লেভেল</th><th>ক্যান্ডেল</th><th>সঠিক</th><th>95% ব্যবধান</th></tr>';
    for (const [k, label] of [["all", "সব"], ["c5", "হালকা+"], ["c2", "মাঝারি+"], ["c1", "শক্ত+"], ["c05", "খুব শক্ত"]]) {
      const [n, w] = archAgg[k];
      if (!n) continue;
      const [lo, hi] = wilson(n, w);
      h += `<tr><td>${label}</td><td>${n.toLocaleString()}</td><td class="${k !== "all" && n >= 100 ? (lo > be ? "up" : hi < be ? "dn" : "") : ""}">${pct(w / n)}</td><td class="mut">${pct(lo)}–${pct(hi)}</td></tr>`;
    }
    h += "</table>";
    for (const sym of Object.keys(arch)) h += `<div class="mut small">${archLine(sym)}</div>`;
    return h + "</div>";
  }

  function tabStats() {
    let h = evalCard() + archCard() + '<div class="grid">';
    h += statCard("পরের ক্যান্ডেল · আসল মার্কেট", fwd.stats((t) => t.kind === "next1" && !t.otc));
    h += statCard("পরের ক্যান্ডেল · OTC (যাচাইহীন)", fwd.stats((t) => t.kind === "next1" && t.otc));
    h += statCard("৩মি RSI+BB · আসল", fwd.stats((t) => t.kind === "rsibb" && !t.otc));
    h += statCard("৩মি RSI+BB · OTC", fwd.stats((t) => t.kind === "rsibb" && t.otc));
    const fs_ = fwd.stats((t) => t.kind === "next1f");
    if (fs_.n) h += statCard("দ্রুত মডেল (গরম হওয়ার সময়)", fs_);
    h += "</div>";
    // লেভেল অনুযায়ী
    const lvls = ["খুব শক্ত", "শক্ত", "মাঝারি", "হালকা"];
    const rowsL = lvls.map((lv) => [lv, fwd.stats((t) => t.kind === "next1" && t.level === lv)]).filter(([, st]) => st.n);
    if (rowsL.length) {
      h += '<div class="card"><b>লেভেল অনুযায়ী (পরের ক্যান্ডেল)</b>' + rowsL.map(([lv, st]) =>
        `<div class="rec">${badge(lv)}<span>${st.n} ট্রেড</span><span class="${st.wr >= st.be ? "up" : "dn"}">${pct(st.wr)}</span><span class="mut">BE ${pct(st.be)}</span></div>`).join("") + "</div>";
    }
    // অ্যাসেট অনুযায়ী
    const per = {};
    for (const t of fwd.done) if (t.kind === "next1" && t.res !== 0) { const x = per[t.sym] || (per[t.sym] = [0, 0]); x[0]++; if (t.res === 1) x[1]++; }
    const ps = Object.entries(per).sort((a, b) => b[1][0] - a[1][0]).slice(0, 12);
    if (ps.length) {
      h += '<div class="card"><b>অ্যাসেট অনুযায়ী</b>' + ps.map(([s, [k, w]]) =>
        `<div class="rec"><span>${nice(s)}${otcTag(s)}</span><span>${k} ট্রেড</span><span>${pct(w / k)}</span></div>`).join("") +
        '<div class="mut small">অল্প ট্রেডে অ্যাসেট-ভিত্তিক হার প্রায় অর্থহীন — ১০০+ ট্রেডের আগে বিচার কোরো না।</div></div>';
    }
    h += '<div class="mut small">সবুজ দাগ = জয়ের হার, সাদা কাঁটা = break-even। রায় আসে ৩০+ ট্রেডের পর (Wilson 95%)। ' +
      'payout কম হলেও ভার্চুয়াল হিসাব চলে — লাভ/ক্ষতি আসল payout দিয়ে।</div>';
    return h;
  }

  let lastRender = 0;
  function render(force) {
    const body = box.querySelector("#qxr-body");
    if (!body) return;
    const n = nowS();
    const live = Date.now() - lastTickWall < 10000;
    const sec = Math.floor(n % 60);
    box.querySelector("#qxr-tog").textContent = cfg.collapsed ? "+" : "–";
    box.querySelector("#qxr-dot").className = "dot " + (live ? "ok" : "bad");
    box.querySelector("#qxr-dot").title = live ? "লাইভ ডাটা আসছে" : "ডাটা নেই — চার্ট খোলা? রিফ্রেশ দাও";
    box.querySelector("#qxr-timer").textContent = "⏱ " + (60 - sec) + "s";
    const br = box.querySelector("#qxr-br");
    if (br) {
      const okRecent = cfg.bridge && bridge.lastOk && Date.now() - bridge.lastOk < 90000 && !bridge.lastErr;
      const ag = Object.values(arch).reduce((x, a) => x + (a.got || 0), 0);
      br.textContent = cfg.bridge ? "🛰" + (ag ? " 📦" + (ag >= 1000 ? Math.round(ag / 1000) + "k" : ag) : "") : "";
      br.className = "br " + (okRecent ? "ok" : cfg.bridge ? "bad" : "");
      br.title = cfg.bridge ? (bridge.lastErr ? "ব্রিজ ত্রুটি: " + bridge.lastErr : `লাইভ ব্রিজ: ${bridge.sent} ক্যান্ডেল পাঠানো` + (ag ? ` · 📦 আর্কাইভ ${ag} (ব্রাউজারে ৩০০০ পর্যন্ত থাকে, বাকিটা ডাটাবেসে)` : "")) : "";
    }
    const pi = box.querySelector("#qxr-prog");
    if (pi && pi.firstChild && pi.firstChild.style) pi.firstChild.style.width = ((sec / 60) * 100).toFixed(1) + "%";
    box.className = (cfg.mini ? "mini" : "") + (cfg.collapsed ? " collapsed" : "");
    body.style.display = cfg.collapsed ? "none" : "block";
    if (cfg.collapsed) return;
    if (!force && Date.now() - lastRender < 900) return;
    lastRender = Date.now();
    const tab = cfg.mini ? "sig" : cfg.tab;
    box.querySelector("#qxr-tabs").innerHTML = cfg.mini ? "" : TABS.map(([k, t]) =>
      `<span class="tab${tab === k ? " on" : ""}" data-act="tab" data-tab="${k}">${t}</span>`).join("");
    let html = "";
    if (!live) html += '<div class="card warnc">○ লাইভ ডাটা নেই — Quotex চার্ট খোলা আছে? পেজ রিফ্রেশ (F5) দাও।</div>';
    if (tab === "sig") html += tabSignals(n);
    else if (tab === "all") html += tabAll(n);
    else if (tab === "stats") html += tabStats();
    else if (tab === "set") html += `<div class="mut small">ফ্রেম ${frames} · tick ${tickCount} · ইতিহাস ${histFrames}` + (scanSent ? ` (অনুরোধ ${scanSent})` : "") + "</div>";
    box.querySelector("#qxr-live").innerHTML = html;
    if (tab === "set") {
      const bs = box.querySelector("#qxr-bstat");
      if (bs) bs.textContent = !cfg.bridge ? `বন্ধ · ডিভাইস ${cfg.device}` :
        `ডিভাইস ${cfg.device} · পাঠানো ${bridge.sent} ক্যান্ডেল` + (bridge.lastOk ? ` · শেষ সফল ${Math.round((Date.now() - bridge.lastOk) / 1000)}s আগে` : "") +
        (bridge.lastErr ? ` · ⚠️ ${bridge.lastErr}` : !cfg.bridgeCode ? " · কোড দাও" : "");
    }
    if (tab === "set") {
      const as = box.querySelector("#qxr-astat");
      if (as) {
        const act = activeSym();
        as.innerHTML = (!cfg.archOn ? "বন্ধ" : !cfg.bridge ? "⚠️ ব্রিজ বন্ধ" : `চালু · অনুরোধ ${archReq} · পাঠানো ${archUp.toLocaleString()}` + (archQueue.length ? ` · অপেক্ষায় ${archQueue.length}` : "")) +
          Object.keys(arch).map((s) => `<br>${s === act ? "▶ " : ""}${archLine(s)}`).join("") +
          (cfg.archOn ? "<br>শুধু খোলা চার্টের অ্যাসেট আসে — যে অ্যাসেট চাও সেটা খোলা রাখো। ১ দিন ≈ ২০–২৫ সেকেন্ড, ৩৬৫ দিন ≈ ২–৩ ঘণ্টা। ট্যাবটা সামনে রাখো।" : "");
      }
    }
    const ctl = box.querySelector("#qxr-ctl");
    if (ctl && ctl.style) ctl.style.display = tab === "set" ? "block" : "none";
  }

  function askHistory() {
    if (!cfg.histOk && !confirm("খোলা অ্যাসেটগুলোর শেষ ২০০টা ক্যান্ডেল ওয়েবসাইটের কাছে একবার চাওয়া হবে " +
      "(চার্টে অ্যাসেট বদলালে ওয়েবসাইট নিজেও এটাই চায়)। কোনো ট্রেড/অর্ডার পাঠানো হয় না। শুধু ডেমোতে ব্যবহার করো। চালাবে?")) return;
    cfg.histOk = true; save();
    const syms = Array.from(new Set(Object.keys(lastPrice).concat(Object.keys(analysis))));
    for (const sym of syms) if (!manualQueue.includes(sym)) manualQueue.push(sym);
  }

  function renderCtl() {
    box.querySelector("#qxr-ctl").innerHTML = `<div class="qxr-cfg">
      <div class="card"><b>সিগন্যাল</b>
        <div class="frow">সিগন্যাল লেভেল <select id="qxr-lv">${[["c5", "হালকা+ (সেরা ৫%) — বেশি ট্রেড, কম নির্ভুল"], ["c2", "মাঝারি+ (সেরা ২%)"], ["c1", "শক্ত+ (সেরা ১%)"], ["c05", "খুব শক্ত (সেরা ০.৫%)"]]
    .map(([k, t]) => `<option value="${k}"${cfg.minLevel === k ? " selected" : ""}>${t}</option>`).join("")}</select></div>
        <div class="frow">ন্যূনতম payout <input id="qxr-min" type="number" value="${cfg.minPayout}">%
          &nbsp; ম্যানুয়াল payout <input id="qxr-man" type="number" value="${cfg.manualPayout}" title="0 = ওয়েবসাইট থেকে পড়া">%</div>
        <div class="frow"><label><input id="qxr-beep" type="checkbox" ${cfg.beep ? "checked" : ""}>শব্দ</label>
          <label><input id="qxr-voice" type="checkbox" ${cfg.voice ? "checked" : ""}>ভয়েস (অ্যাসেট + CALL/PUT বলে)</label>
          <label><input id="qxr-otc" type="checkbox" ${cfg.otcSignals ? "checked" : ""}>OTC সিগন্যাল</label>
          <label><input id="qxr-only" type="checkbox" ${cfg.onlySignals ? "checked" : ""}>সব অ্যাসেট: শুধু সিগন্যাল-ওয়ালা</label></div>
      </div>
      <div class="card"><b>🛰 লাইভ ব্রিজ</b> <span class="mut small">(তোমার নিজের Supabase-এ বন্ধ ক্যান্ডেল + স্ট্যাটাস পাঠায়, যাতে Arena-র এজেন্ট এখান থেকে দেখতে পারে)</span>
        <div class="frow"><label><input id="qxr-bridge" type="checkbox" ${cfg.bridge ? "checked" : ""}>চালু</label>
          কোড <input id="qxr-bcode" type="password" style="width:190px" placeholder="ref:sb_publishable_…" value="${esc(cfg.bridgeCode)}"></div>
        <div class="mut small" id="qxr-bstat"></div>
      </div>
      <div class="card"><b>📦 পুরোনো ইতিহাস আর্কাইভ</b> <span class="mut small">(খোলা চার্টের অ্যাসেটের দিন/মাস/বছরের ক্যান্ডেল → ব্রিজে; পথে মডেলের পরীক্ষাও হয়)</span>
        <div class="frow">কত দিন <select id="qxr-adays">${[1, 7, 30, 90, 180, 365].map((d) => `<option value="${d}"${cfg.archDays === d ? " selected" : ""}>${d} দিন</option>`).join("")}</select>
          <button id="qxr-arch">${cfg.archOn ? "⏸ থামাও" : "▶ শুরু"}</button></div>
        <div class="mut small" id="qxr-astat"></div>
      </div>
      <div class="card"><b>ডাটা</b>
        <div class="frow"><label title="খোলা চার্টের অ্যাসেটের পুরোনো ক্যান্ডেল ২০০-র টুকরোয় আনে (৪ সেকেন্ডে একটা অনুরোধ, অ্যাসেট প্রতি ৩০০০ পর্যন্ত)। স্ব-পরীক্ষা আর ভবিষ্যতের OTC ট্রেনিংয়ের জন্য। আগে 📥-তে সম্মতি লাগবে"><input id="qxr-deep" type="checkbox" ${cfg.deepHist ? "checked" : ""}>📚 গভীর ইতিহাস</label>
          <label title="লাইভ ডাটায় দেখা গেছে Quotex শুধু খোলা চার্টের অনুরোধের উত্তর দেয়, তাই সাধারণত কাজে আসে না"><input id="qxr-scan" type="checkbox" ${cfg.scanAll ? "checked" : ""}>সব মার্কেট স্ক্যান (সাধারণত অকাজের)</label>
          সর্বোচ্চ <input id="qxr-smax" type="number" value="${cfg.scanMax}">টা, payout ≥ <input id="qxr-smin" type="number" value="${cfg.scanMinPayout}">%</div>
        <div class="qxr-btns"><button id="qxr-hist" title="খোলা অ্যাসেটগুলোর শেষ ২০০ ক্যান্ডেল একবার আনে">📥 ইতিহাস আনো</button><button id="qxr-csv">ক্যান্ডেল CSV</button><button id="qxr-sig">সিগন্যাল CSV</button><button id="qxr-ev">পরীক্ষা CSV</button>
        <button id="qxr-dbg">ডিবাগ</button><button id="qxr-reset">রিসেট</button></div>
      </div></div>
      <div class="qxr-warn">⚠️ শিক্ষা/ডেমো টুল — কোনো ট্রেড করে না। "পরের ক্যান্ডেল" মডেল v3.2 (গোল্ড ২০২৪–২৫ টেস্ট):
      শক্ত ≈ ${(MODEL && MODEL.claim && MODEL.claim.c1) || "৫৭.৬%"}, খুব শক্ত ≈ ${(MODEL && MODEL.claim && MODEL.claim.c05) || "৬০.৪%"} ঠিক — কিন্তু মাত্র ০.২–০.৫% ক্যান্ডেলে।
      payout ৯২%-এ break-even ৫২.১%, ৮৬%-এ ৫৩.৮%, ৮০%-এ ৫৫.৬%। OTC-তে যাচাই হয়নি — ৩০০+ ভার্চুয়াল ট্রেডের আগে বিশ্বাস কোরো না।</div>`;
    wire();
  }

  function wire() {
    const num = (id, key, lo, hi) => {
      const el = box.querySelector(id);
      if (el) el.onchange = () => { cfg[key] = Math.min(hi, Math.max(lo, Number(el.value) || 0)); el.value = cfg[key]; save(); render(true); };
    };
    num("#qxr-min", "minPayout", 0, 100); num("#qxr-man", "manualPayout", 0, 100);
    const lv = box.querySelector("#qxr-lv");
    if (lv) lv.onchange = () => { if (["c5", "c2", "c1", "c05"].includes(lv.value)) cfg.minLevel = lv.value; save(); render(true); };
    num("#qxr-smax", "scanMax", 1, 60); num("#qxr-smin", "scanMinPayout", 0, 100);
    const chk = (id, key, confirmMsg) => {
      const el = box.querySelector(id);
      if (el) el.onchange = () => {
        if (el.checked && confirmMsg && !confirm(confirmMsg)) { el.checked = false; return; }
        cfg[key] = el.checked; save(); render(true);
      };
    };
    chk("#qxr-deep", "deepHist");
    chk("#qxr-bridge", "bridge", "লাইভ ব্রিজ: প্রতি মিনিটে বন্ধ হওয়া ক্যান্ডেল (অ্যাসেট, সময়, দাম, payout), সিগন্যালের ফল আর প্যানেলের স্ট্যাটাস " +
      "তোমার নিজের Supabase প্রজেক্টে পাঠানো হবে। পাসওয়ার্ড, কুকি, ব্যালান্স বা অ্যাকাউন্টের কিছু পাঠানো হয় না। চালু করবে?");
    const bc = box.querySelector("#qxr-bcode");
    if (bc) bc.onchange = () => { cfg.bridgeCode = String(bc.value || "").trim(); bridge.lastErr = ""; bridge.lastTry = 0; save(); };
    chk("#qxr-beep", "beep"); chk("#qxr-voice", "voice"); chk("#qxr-otc", "otcSignals"); chk("#qxr-only", "onlySignals");
    chk("#qxr-scan", "scanAll", "সব মার্কেট স্ক্যান: প্রতি মিনিটে খোলা অ্যাসেটগুলোর ক্যান্ডেল-ইতিহাস ওয়েবসাইটের কাছে চাওয়া হবে " +
      "(চার্টে অ্যাসেট বদলালে ওয়েবসাইট নিজেও এটাই চায়)। কোনো ট্রেড/অর্ডার পাঠানো হয় না। তবু Quotex এটাকে অস্বাভাবিক " +
      "কার্যকলাপ ভাবতে পারে — শুধু ডেমো অ্যাকাউন্টে চালাও। চালু করবে?");
    box.querySelector("#qxr-hist").onclick = askHistory;
    const ab = box.querySelector("#qxr-arch");
    if (ab) ab.onclick = archStartStop;
    const ad = box.querySelector("#qxr-adays");
    if (ad) ad.onchange = () => { const v = Number(ad.value); if ([1, 7, 30, 90, 180, 365].includes(v)) cfg.archDays = v; save(); render(true); };
    box.querySelector("#qxr-csv").onclick = () => download("qx_candles.csv", C.toCSV(book));
    box.querySelector("#qxr-sig").onclick = () => {
      const rows = ["signal_candle_utc,symbol,kind,expiry_min,direction,payout,prob,level,alert,entry,result"].concat(fwd.done.map((t) =>
        [new Date(t.S * 1000).toISOString().slice(0, 19).replace("T", " "), t.sym, t.kind, t.expiry, t.dir > 0 ? "CALL" : "PUT",
          t.payout, t.prob != null ? t.prob.toFixed(4) : "", t.level || "", t.alert === false ? 0 : 1, t.entry,
          t.res === 1 ? "WIN" : t.res === -1 ? "LOSS" : "DRAW"].join(",")));
      download("qx_signals.csv", rows.join("\n") + "\n");
    };
    box.querySelector("#qxr-ev").onclick = () => download("qx_selftest.csv", ["candle_utc,symbol,pred,confidence,correct,payout"].concat(evalSt.rows.map((r) =>
      [new Date(r[1] * 1000).toISOString().slice(0, 19).replace("T", " "), r[0], r[2] > 0 ? "UP" : "DOWN", r[3], r[4], r[5] == null ? "" : r[5]].join(","))).join("\n") + "\n");
    box.querySelector("#qxr-dbg").onclick = () => download("qx_debug.json", JSON.stringify(
      { version: 7, device: cfg.device, bridge: { on: cfg.bridge, sent: bridge.sent, err: bridge.lastErr },
        arch: { on: cfg.archOn, days: cfg.archDays, req: archReq, up: archUp, queue: archQueue.length, agg: archAgg, lines: Object.keys(arch).map(archLine) }, frames, tickCount, histFrames, scanSent, deepReq, selftest: evalSt.agg, eventCounts, outSamples, replySamples,
        payouts, open: openFlag, symbols: Object.keys(lastPrice),
        candles: Object.fromEntries(Object.keys(book.closed).map((k) => [k, book.closed[k].length])), unknownSamples: unknown }, null, 1));
    box.querySelector("#qxr-reset").onclick = () => {
      if (!confirm("সব জমানো ক্যান্ডেল আর ফলাফল মুছবে?")) return;
      book.closed = {}; fwd = new C.ForwardTester({ expiry: 3 });
      evalSt = { done: {}, agg: { otc: newAgg(), real: newAgg() }, band: newBand(), rows: [] };
      for (const k of Object.keys(arch)) delete arch[k];
      archAgg = newAgg(); archQueue.length = 0; cfg.archOn = false;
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
