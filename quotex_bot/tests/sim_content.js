// End-to-end সিমুলেশন: নকল Quotex পেজ + নকল WebSocket সার্ভার → inject.js → content.js (core.js + model.js)
// চালাও:  node quotex_bot/tests/sim_content.js     (exit code 0 = পাস)
"use strict";
const assert = require("assert");
const fs = require("fs");
const path = require("path");
const vm = require("vm");

const EXT = path.join(__dirname, "..", "extension");
const src = (f) => fs.readFileSync(path.join(EXT, f), "utf8");

// ---------------------------------------------------------------- নকল সময়
let simMs = Date.UTC(2026, 10, 2, 9, 0, 0);
class FakeDate extends Date {
  constructor(...a) { if (a.length) super(...a); else super(simMs); }
  static now() { return simMs; }
}
const intervals = [];
const timeouts = [];
const later = (f) => timeouts.push({ f, at: simMs + 50 });

// ---------------------------------------------------------------- নকল DOM
class El {
  constructor(tag) { this.tag = tag; this.kids = {}; this.style = {}; this._html = ""; this.value = ""; this.checked = false; }
  set innerHTML(h) {
    this._html = h;
    // id-ওয়ালা input-গুলোর value/checked ধরে রাখা (wire() এগুলো পড়ে)
    for (const m of h.matchAll(/id="([^"]+)"[^>]*?(?:value="([^"]*)")?[^>]*?(checked)?>/g)) {
      const k = this.q("#" + m[1]); if (m[2] !== undefined) k.value = m[2]; k.checked = !!m[3];
    }
  }
  get innerHTML() { return this._html; }
  q(sel) { return this.kids[sel] || (this.kids[sel] = new El("x")); }
  querySelector(sel) { return this.q(sel); }
  appendChild() {} remove() {} click() {} addEventListener() {}
  getBoundingClientRect() { return { left: 0, top: 0 }; }
}
const box = new El("div");
const body = new El("body");
const document = { body, createElement: (t) => (t === "div" && !box.used ? ((box.used = true), box) : new El(t)) };

// ---------------------------------------------------------------- window + message bus
const listeners = [];
const sentToServer = [];
const win = {
  location: { origin: "https://market-qx.info" },
  addEventListener: (t, f) => { if (t === "message") listeners.push(f); },
  postMessage: (data) => queue.push(data), // আসল ব্রাউজারের মতো অ্যাসিঙ্ক্রোনাস
};
const queue = [];
function pump() {
  while (queue.length) { const data = queue.shift(); for (const f of listeners.slice()) f({ source: win, data }); }
}
win.window = win;

class FakeWS {
  constructor(url) { this.url = url; this.readyState = 1; this.ls = []; FakeWS.last = this; }
  addEventListener(t, f) { if (t === "message") this.ls.push(f); }
  send(t) { sentToServer.push(t); onServerRequest(t); }
  emit(text) { for (const f of this.ls) f({ data: text }); }
}
win.WebSocket = FakeWS;

const HISTBTN = !!process.env.SIM_HISTBTN;
const DUMP = process.env.SIM_DUMP || "";
const ARCH = !!process.env.SIM_ARCH;   // 📦 v3.7 আর্কাইভ: ৩০০০-এর পরে আরো পুরোনো ইতিহাস → ব্রিজ
const DEEP = !!process.env.SIM_DEEP || ARCH;  // 📚 গভীর ইতিহাস + 🧪 স্ব-পরীক্ষা
const GAP = !!process.env.SIM_GAP || DEEP;   // ব্যবহারকারীর আসল অবস্থা (v3.3 ডিবাগ): শুধু খোলা চার্টের tick আসে, ইতিহাসের candles ৪ মিনিট আগে শেষ, বাকিটা কাঁচা tick   // স্ক্রিনশটের অবস্থা: স্ক্যান বন্ধ, payout কম, "📥 ইতিহাস আনো" বাটন
const storage = { qxr_cfg: DEEP ? Object.assign({ scanAll: false, minPayout: 85, tab: "all", v34: true, histOk: true, bridge: true, bridgeCode: "cijohomtputjeacjkcil:sb_publishable_TESTKEY12345" }, ARCH ? { archOn: true, archDays: 7 } : {})
  : GAP ? { scanAll: false, minPayout: 85, tab: "all", v34: true }
  : HISTBTN ? { scanAll: false, minPayout: 95, tab: "all", v34: true }
  : { scanAll: true, scanMax: 10, scanMinPayout: 80, minPayout: 85, tab: "all", v34: true } };
const bridgeMsgs = [];
const chrome = { runtime: { sendMessage: (m, cb) => { bridgeMsgs.push(JSON.parse(JSON.stringify(m))); setImmediate(() => cb({ ok: true, status: 200, body: "1" })); } },
  storage: { local: {
  get: () => Promise.resolve(JSON.parse(JSON.stringify(storage))),
  set: (o) => { Object.assign(storage, JSON.parse(JSON.stringify(o))); return Promise.resolve(); },
} } };

const ctx = vm.createContext({
  window: win, document, chrome, Date: FakeDate, Math, JSON, Promise, URL: { createObjectURL: () => "", revokeObjectURL() {} },
  Blob: class {}, TextDecoder, Reflect, Proxy, console, confirm: () => true,
  setInterval: (f, ms) => intervals.push({ f, ms, next: simMs + ms }),
  setTimeout: (f, ms) => timeouts.push({ f, at: simMs + (ms || 0) }),
});
ctx.globalThis = ctx;
// MAIN world আর isolated world একই নকল window শেয়ার করে (বাস্তবে postMessage দিয়ে যোগাযোগ)
vm.runInContext(src("inject.js"), ctx);
for (const f of ["core.js", "model.js"]) vm.runInContext(src(f), ctx);
if (process.env.SIM_LOWLEVEL) {               // ছোট লেভেল: সিগন্যাল/ফরওয়ার্ড-টেস্টের পুরো পথটা চালানোর জন্য
  const L = win.QXModel.levels;
  for (const k of Object.keys(L)) L[k] = L[k] / 6;
}
vm.runInContext(src("content.js"), ctx);
win.QXCore = win.QXCore || ctx.QXCore;

// ---------------------------------------------------------------- সিন্থেটিক বাজার
function rng(seed) { let s = seed >>> 0; return () => ((s = (s * 1664525 + 1013904223) >>> 0) / 2 ** 32); }
const R = rng(7);
const gauss = () => { let u = 0; for (let k = 0; k < 6; k++) u += R(); return u - 3; };
const ASSETS = { EURUSD_otc: 1.08, AUDCAD: 0.9, GBPJPY_otc: 190 };      // প্রথম দুটো চার্টে খোলা (tick আসে)
const SCAN_ONLY = "GBPJPY_otc";                                          // এটা শুধু "সব মার্কেট স্ক্যান"-এ আসে
const price = Object.assign({}, ASSETS);
const minuteBars = {};
const curBar = {};

function instrumentsFrame() {
  const mk = (sym, pay, open) => { const a = new Array(30).fill(0); a[1] = sym; a[2] = sym; a[5] = pay; a[14] = open; a[18] = pay; a[21] = pay; return a; };
  return "\u0004" + JSON.stringify([mk("EURUSD_otc", 92, true), mk("AUDCAD", 90, true), mk(SCAN_ONLY, 91, true), mk("CLOSED_otc", 95, false)]);
}

function onServerRequest(text) {
  const m = JSON.parse(text.slice(2));
  assert.strictEqual(m[0], "history/load");
  const { asset, offset, index, time } = m[1];
  const n = Math.min(Math.floor(simMs / 1000), time || Infinity);   // pyquotex-এর মতো: time = শেষ সময়
  const bars = (minuteBars[asset] || []).filter((b) => b.t >= n - offset && b.t + 60 <= n && !(ARCH && b.t >= GAP0 && b.t < GAP0 + 360 * 60));
  const reply = { asset, index, period: 60, data: bars.map((b) => [b.t, b.o, b.c, b.h, b.l]) };
  later(() => FakeWS.last.emit('451-["history/load/reply",{"_placeholder":true,"num":0}]'), 50);
  later(() => FakeWS.last.emit("\u0004" + JSON.stringify(reply)), 80);
}

// ---------------------------------------------------------------- চালাও
let GAP0 = 0;                                      // 📦 সার্ভারের ইতিহাসে ৬ ঘণ্টার ফাঁক (আর্কাইভ এর ওপারে যেতে পারে কি না)
const MINUTES = ARCH ? 18 : DEEP ? 14 : GAP ? 12 : HISTBTN ? 40 : 420;
const PRE = ARCH ? 7000 : DEEP ? 3300 : HISTBTN || GAP ? 700 : 0;                 // সার্ভারে আগে থেকে জমা ইতিহাস (মিনিট), extension তখনো চালু নয়
(async () => {
  await new Promise((r) => setImmediate(r)); await new Promise((r) => setImmediate(r));
  if (ARCH) GAP0 = Math.floor((simMs / 1000 - PRE * 60 + 1500 * 60) / 60) * 60;   // সবচেয়ে পুরোনো ডাটার ২৫ ঘণ্টা পরে
  const ws = new win.WebSocket("wss://ws2.market-qx.info/socket.io/?EIO=3&transport=websocket");
  ws.emit('451-["instruments/list",{"_placeholder":true,"num":0}]');
  ws.emit(instrumentsFrame());
  let midHtml = "", heroHtml = "";
  for (let s = -PRE * 60; s < MINUTES * 60; s++) {
    simMs += 1000;
    const ts = simMs / 1000;
    for (const sym of Object.keys(price)) {
      const mr = sym === "AUDCAD" ? 0.0005 : 0.0;               // একটায় হালকা mean-reversion
      price[sym] *= 1 + 0.00012 * gauss() - mr * (price[sym] / ASSETS[sym] - 1);
    }
    // সব অ্যাসেটের ১-মিনিট বার "সার্ভারে" জমে
    const b = Math.floor(ts / 60) * 60;
    for (const sym of Object.keys(price)) {
      const px = price[sym], cb = curBar[sym], arr = minuteBars[sym] || (minuteBars[sym] = []);
      if (!cb || cb.t !== b) { if (cb) arr.push(cb); curBar[sym] = { t: b, o: px, h: px, l: px, c: px }; }
      else { cb.h = Math.max(cb.h, px); cb.l = Math.min(cb.l, px); cb.c = px; }
    }
    if (s < 0) continue;                        // extension চালুর আগের সময়
    if (GAP && !DEEP && s === 2) {                        // পেজ লোড: দুটো খোলা ট্যাবের history/list/v2
      for (const sym of ["EURUSD_otc", "AUDCAD"]) {
        const bars = minuteBars[sym], cut = bars.length - 4;
        const candles = bars.slice(Math.max(0, cut - 200), cut).map((b) => [b.t, b.o, b.c, b.h, b.l]);
        const hist = [];
        for (const b of bars.slice(cut).concat([curBar[sym]])) hist.push([b.t + 0.4, b.o, 0], [b.t + 20, b.h, 1], [b.t + 40, b.l, 0], [b.t + 59.5, b.c, 1]);
        ws.emit('451-["history/list/v2",{"_placeholder":true,"num":0}]');
        ws.emit("\u0004" + JSON.stringify({ asset: sym, period: 60, candles, history: hist.filter((x) => x[0] <= ts) }));
      }
    }
    if (GAP && s === 1) ws.emit("\u0004" + JSON.stringify([["AUDCAD", ts + 0.3, +price.AUDCAD.toFixed(5), 1]]));  // আসল ডাটার মতো: একটা snapshot tick
    if (GAP && s === 90) midHtml = box.q("#qxr-live").innerHTML;   // প্রথম লাইভ ক্যান্ডেল বন্ধ হওয়ার পর
    if (HISTBTN && s === 5 * 60) midHtml = box.q("#qxr-live").innerHTML;
    if (HISTBTN && s === 6 * 60) box.q("#qxr-hist").onclick();   // ব্যবহারকারী বাটন চাপল
    ws.emit("\u0004" + JSON.stringify([["EURUSD_otc", ts + 0.1, +price.EURUSD_otc.toFixed(5), 0]].concat(GAP ? [] : [["AUDCAD", ts + 0.2, +price.AUDCAD.toFixed(5), 1]])));
    pump();
    for (const t of timeouts.splice(0)) { if (t.at <= simMs + 1000) t.f(); else timeouts.push(t); }
    pump();
    for (const iv of intervals) if (simMs >= iv.next) { iv.next += iv.ms; iv.f(); }
    pump();
    if (s >= 0 && s % 5 === 0) await new Promise((r) => setImmediate(r));   // async কোড (ব্রিজ) এগোতে দাও, আসল ব্রাউজারের মতো
    if (DUMP && !heroHtml && s % 10 === 0) {          // প্রিভিউর জন্য একটা লাইভ সিগন্যাল-কার্ড ধরো
      win.__qxrTest.setTab("sig"); const h = box.q("#qxr-live").innerHTML;
      if (h.includes('class="hero')) heroHtml = h;
      win.__qxrTest.setTab("all");
    }
  }

  const html = box.q("#qxr-live").innerHTML;
  win.__qxrTest.setTab("stats"); const statsHtml = box.q("#qxr-live").innerHTML;
  win.__qxrTest.setTab("sig"); const sigHtml = box.q("#qxr-live").innerHTML;
  win.__qxrTest.setTab("set"); const setHtml = box.q("#qxr-ctl").innerHTML;
  assert.ok(sigHtml.includes("সাম্প্রতিক") && (sigHtml.includes("hero") || sigHtml.includes("অপেক্ষা")), "signal tab");
  assert.ok(statsHtml.includes("break-even"), "stats tab");
  assert.ok(setHtml.includes("qxr-voice") && setHtml.includes("qxr-lv"), "settings tab");
  assert.ok(box.q("#qxr-tabs").innerHTML.includes('data-tab="stats"'), "tabs");
  const dbg = {
    sent: sentToServer.length,
    scanCandles: (storage.qxr_candles || {})[SCAN_ONLY] ? storage.qxr_candles[SCAN_ONLY].length : 0,
    done: (storage.qxr_done || []).length,
    kinds: (storage.qxr_done || []).reduce((o, t) => ((o[t.kind + (t.otc ? "/otc" : "")] = (o[t.kind + (t.otc ? "/otc" : "")] || 0) + 1), o), {}),
  };
  if (DUMP) {
    const css = require("fs").readFileSync(__dirname + "/../extension/panel.css", "utf8");
    const head = (tab) => '<div id="qxr-head"><span class="qxr-logo">◆</span><b>QX AI সিগন্যাল</b><span class="dot ok"></span><span class="pill">⏱ 23s</span><span class="sp"></span><span class="hbtn">◱</span><span class="hbtn">–</span></div><div id="qxr-prog"><i style="width:62%"></i></div>' +
      '<div id="qxr-body"><div id="qxr-tabs">' + box.q("#qxr-tabs").innerHTML.replace(/ on"/g, '"').replace('data-tab="' + tab + '"', 'data-tab="' + tab + '" class="tab on"') + "</div>";
    const panel = (tab, inner) => `<div class="col"><h3>${tab}</h3><div id="qxr-panel" style="position:relative;top:0;right:0;max-height:none">${head(tab)}${inner}</div></div></div>`;
    const page = `<!doctype html><meta charset="utf-8"><title>QX Recorder v3.4 UI preview</title><style>${css}
body{background:#0a0d14;color:#ccc;font-family:system-ui;margin:20px}.wrap{display:flex;flex-wrap:wrap;gap:22px;align-items:flex-start}h3{margin:4px 0 8px;color:#9fb0d0;font-weight:500}</style>
<h2>QX Recorder v3.4 — নতুন প্যানেল (সিমুলেশন ডাটা দিয়ে)</h2><div class="wrap">` +
      panel("sig", heroHtml || sigHtml) + panel("sig", sigHtml) + panel("all", html) + panel("stats", statsHtml) +
      panel("set", '<div id="qxr-ctl">' + setHtml + "</div>") + "</div>";
    require("fs").writeFileSync(DUMP, page);
  }
  console.log(JSON.stringify(dbg)); if (process.env.SIMDBG) console.log(html.replace(/<[^>]+>/g, " ").slice(0, 3000));

  if (ARCH) {
    const P = (t) => JSON.parse(t.slice(2))[1];
    const cand = bridgeMsgs.filter((m) => m.fn === "qx_candles");
    const keys = new Set(); let dups = 0;
    for (const m of cand) for (const r of m.body.p_rows) { const k = r.s + "|" + r.t; if (keys.has(k)) dups++; keys.add(k); }
    const server = minuteBars.EURUSD_otc, first = server[0].t;
    const avail = server.filter((b) => !(b.t >= GAP0 && b.t < GAP0 + 360 * 60));
    const up = avail.filter((b) => keys.has("EURUSD_otc|" + b.t)).length;
    const a = storage.qxr_arch.syms.EURUSD_otc;
    const st = bridgeMsgs.filter((m) => m.fn === "qx_event" && m.body.p_kind === "status").pop().body.p_data;
    if (process.env.SIMDBG) console.log("arch", sentToServer.length, JSON.stringify(a).slice(0, 300), up, server.length, dups, JSON.stringify(st.arch.agg));
    assert.ok(sentToServer.every((t) => P(t).asset === "EURUSD_otc" && P(t).offset === 12000), "only chart asset, 200-candle pages");
    assert.strictEqual(dups, 0, "no duplicate uploads");
    assert.ok(up >= avail.length - 2, `whole server history (both sides of the gap) uploaded: ${up}/${avail.length}`);
    assert.ok(a.cur <= first + 60 && a.state === "limit", "reached server limit: " + a.state + " " + (a.cur - first));
    assert.ok(a.got >= 3200, "archived beyond the 3000-candle book: " + a.got);
    const nE = storage.qxr_candles.EURUSD_otc;
    assert.ok(nE.length <= 3000, "book stays capped");
    const [n, w] = st.arch.agg.all;
    assert.ok(n > a.got - 400 && w / n > 0.45 && w / n < 0.55, `archive self-test ${n} @ ${w / n}`);
    assert.ok(st.v === "3.7.1" && st.arch.syms.EURUSD_otc.state === "limit", "status carries archive");
    const tail = sentToServer.slice(-30).map(P).filter((x) => x.time <= a.cur);
    assert.ok(tail.length >= 25 && tail.length <= 29 && Math.min(...tail.map((x) => x.time)) <= a.cur - 23 * 12000, "probes ~80h past the oldest candle, then stops: " + tail.length);
    assert.ok(statsHtml.includes("আর্কাইভ স্ব-পরীক্ষা") && setHtml.includes("qxr-arch"), "archive UI");
    // 📦 থামাও → আর অনুরোধ নয়
    console.log("sim ok (archive)");
    return;
  }
  if (DEEP) {
    const ev = storage.qxr_eval, nE = (storage.qxr_candles || {}).EURUSD_otc || [];
    if (process.env.SIMDBG) console.log(nE.length, JSON.stringify(ev.agg), sentToServer.length);
    assert.ok(sentToServer.length >= 14 && sentToServer.length < 40 && sentToServer.every((t) => t.includes('"asset":"EURUSD_otc"')), "deep requests only for the chart asset");
    assert.ok(nE.length >= 2900, "deep history filled ~3000 candles: " + nE.length);
    for (let i = 1; i < nE.length; i++) assert.strictEqual(nE[i].t - nE[i - 1].t, 60, "contiguous");
    const [n, w] = ev.agg.otc.all;
    assert.ok(n > 2500, "self-test evaluated most candles: " + n);
    assert.ok(w / n > 0.45 && w / n < 0.55, "random walk ≈ 50%: " + (w / n));
    assert.ok(ev.rows.length === n && ev.rows.every((r) => r[0] === "EURUSD_otc"));
    assert.ok(statsHtml.includes("স্ব-পরীক্ষা") && sigHtml.includes("ক্যান্ডেল যাচাই"), "self-test shown");
    // আবার চালালে একই ক্যান্ডেল দুবার গোনা হয় না
    const before = n; for (let k = 0; k < 50; k++) for (const iv of intervals) iv.f();
    assert.strictEqual(storage.qxr_eval.agg.otc.all[0], before, "no double counting");
    // 🛰 ব্রিজ: সব ক্যান্ডেল একবারই গেছে, স্ট্যাটাসে স্ব-পরীক্ষা আছে
    const cand = bridgeMsgs.filter((m) => m.fn === "qx_candles");
    if (process.env.SIMDBG) console.log("bridge", bridgeMsgs.length, JSON.stringify(bridgeMsgs.slice(0, 2)).slice(0, 400));
    assert.ok(cand.length > 0 && bridgeMsgs.every((m) => m.type === "qxr_bridge" && m.code === "cijohomtputjeacjkcil:sb_publishable_TESTKEY12345"));
    const dev = cand[0].body.p_device;
    assert.ok(/^[a-z0-9]{16}$/.test(dev) && bridgeMsgs.every((m) => m.body.p_device === dev), "stable device id");
    const keys = new Set(); let dups = 0;
    for (const m of cand) for (const r of m.body.p_rows) { const k = r.s + "|" + r.t; if (keys.has(k)) dups++; keys.add(k); assert.ok(r.t % 60 === 0 && r.h >= r.l); }
    assert.strictEqual(dups, 0, "no duplicate uploads");
    const miss = nE.filter((c) => !keys.has("EURUSD_otc|" + c.t));
    if (process.env.SIMDBG) console.log("missing", miss.length, miss.slice(0, 3).map((c) => c.t), nE[0].t, nE[nE.length - 1].t);
    assert.ok(miss.length <= 1, "every stored candle uploaded (except maybe the newest)");
    const st = bridgeMsgs.filter((m) => m.fn === "qx_event" && m.body.p_kind === "status");
    assert.ok(st.length >= 5 && st[st.length - 1].body.p_data.selftest.otc.all[0] > 1000 && st[st.length - 1].body.p_data.active === "EURUSD_otc", "status events");
    assert.ok(statsHtml.includes("payout অনুযায়ী") && statsHtml.includes("payout ৯০%+"), "payout band table");
    assert.ok(storage.qxr_eval.band.p90.all[0] > 1000, "EURUSD_otc 92% → p90 band");
    console.log("sim ok (deep history + self-test + bridge)");
    return;
  }
  if (GAP) {
    const txt = (h) => h.replace(/<[^>]+>/g, " ");
    const rows = (h) => h.split("<tr").slice(2);
    const row = (h, k) => rows(h).find((r) => r.includes(k)) || "";
    if (process.env.SIMDBG) console.log(txt(midHtml), "\n---\n", txt(html), "\n---\n", txt(sigHtml));
    assert.ok(!txt(midHtml).includes("গরম হচ্ছে"), "history candles + ticks → no gap");
    assert.ok(!txt(midHtml).includes("দ্রুত"), "no fast-model fallback");
    for (const k of ["EUR/USD", "AUD/CAD"]) assert.ok(/[▲▼]<\/span> \d+\.\d%/.test(row(midHtml, k)) && !row(midHtml, k).includes("দ্রুত"), "full model right after page load: " + k);
    assert.ok(txt(row(html, "AUD/CAD")).includes("মিনিট পুরোনো"), "inactive tab marked stale");
    assert.ok(!txt(row(html, "EUR/USD")).includes("পুরোনো") && /[▲▼]<\/span> \d+\.\d%/.test(row(html, "EUR/USD")), "active tab live");
    assert.ok(txt(sigHtml).includes("চার্টে এখন") && txt(sigHtml).includes("EUR/USD"), "active card");
    assert.strictEqual(sentToServer.length, 0, "nothing sent without consent");
    console.log("sim ok (gap / active chart)");
    return;
  }
  if (HISTBTN) {
    const txt = (h) => h.replace(/<[^>]+>/g, " ");
    assert.ok(txt(midHtml).includes("গরম হচ্ছে 5/60") || txt(midHtml).includes("গরম হচ্ছে 4/60"), "warm-up before click");
    assert.ok(midHtml.includes("⛔"), "low payout marked");
    const P = (t) => JSON.parse(t.slice(2))[1];
    assert.deepStrictEqual(sentToServer.slice(0, 2).map((t) => P(t).asset).sort(), ["AUDCAD", "EURUSD_otc"], "one request per open asset");
    // তারপর শুধু 📚 গভীর ইতিহাস: একটা অ্যাসেটের, আরো পুরোনো সময়ের
    const deepOnes = sentToServer.slice(2);
    assert.ok(deepOnes.length < 30 && deepOnes.every((t) => P(t).time < P(sentToServer[0]).time - 3000), "deep history pages backwards");
    assert.ok(sentToServer.every((t) => t.startsWith('42["history/load",') && t.includes('"offset":12000')));
    assert.ok(/[▲▼]<\/span> \d+\.\d%/.test(html), "full analysis after history");
    assert.ok(!html.includes("দ্রুত"), "v3 model (not fast) after history");
    assert.ok(!html.includes("🔔"), "no banner when payout below minimum");
    for (const t of storage.qxr_done || []) assert.ok(t.payout < 0.95);  // ভার্চুয়াল হিসাব তবু চলছে
    console.log("sim ok (history button)");
    return;
  }
  // ১) স্ক্যানার: শুধু history/load পাঠিয়েছে, বন্ধ অ্যাসেট চায়নি
  assert.ok(sentToServer.length > MINUTES * 2, "scanner requests");
  assert.ok(sentToServer.every((t) => t.startsWith('42["history/load",')));
  assert.ok(!sentToServer.some((t) => t.includes("CLOSED_otc")));
  // ২) স্ক্যান-অ্যাসেটের ক্যান্ডেল জমেছে, প্যানেলে আছে, বিশ্লেষণ চলছে
  assert.ok(dbg.scanCandles > 300, "scan-only asset candles");
  for (const s of Object.keys(ASSETS)) assert.ok(html.includes(s), "row " + s);
  assert.ok(/[▲▼]<\/span> \d+\.\d%/.test(html), "probability shown");
  assert.ok(statsHtml.includes("পরের ক্যান্ডেল · OTC"), "stats line");
  // ৩) ভার্চুয়াল ট্রেড: next1 আর rsibb দুটোই, স্ক্যান-অ্যাসেটেও
  // র‍্যান্ডম-ওয়াক ডাটায় আসল মডেল প্রায় কখনো "শক্ত" হয় না (এটাই ঠিক) — তাই এখানে কম লেভেলের নকল মডেল
  if (process.env.SIM_LOWLEVEL) {
    assert.ok((dbg.kinds["next1/otc"] || 0) > 5 && (dbg.kinds.next1 || 0) > 5, "next1 trades");
  } else {
    assert.ok((dbg.kinds["rsibb/otc"] || 0) + (dbg.kinds.rsibb || 0) > 3, "rsibb trades");
  }
  assert.ok((storage.qxr_done || []).some((t) => t.sym === SCAN_ONLY), "trades on scanned asset");
  for (const t of storage.qxr_done) {
    assert.ok([1, -1, 0].includes(t.res));
    assert.strictEqual(t.expiry, t.kind.startsWith("next1") ? 1 : 3);
  }
  console.log("sim ok");
})().catch((e) => { console.error(e); process.exit(1); });
