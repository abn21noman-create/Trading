// চালাও:  node quotex_bot/tests/test_extension.js
"use strict";
const assert = require("assert");
const path = require("path");
const fs = require("fs");
const vm = require("vm");
const C = require(path.join(__dirname, "..", "extension", "core.js"));

let passed = 0;
const pending = [];
const SIG_MODE = ["--signals", "--forward", "--features", "--features2"].includes(process.argv[2]);
function test(name, fn) {
  if (SIG_MODE) return;
  const fail = (e) => { console.error("FAIL-", name, "\n", e); process.exitCode = 1; };
  try {
    const r = fn();
    if (r && r.then) pending.push(r.then(() => { passed++; console.log("ok  -", name); }, fail));
    else { passed++; console.log("ok  -", name); }
  } catch (e) { fail(e); }
}

test("tick frame (binary, \\x04 prefix) parse", () => {
  const st = {};
  const r = C.parseFrame('\u0004[["EURUSD_otc",1700000000.123,1.08452,0],["AUDCAD",1700000000.5,0.9,1]]', st);
  assert.deepStrictEqual(r.ticks, [["EURUSD_otc", 1700000000.123, 1.08452], ["AUDCAD", 1700000000.5, 0.9]]);
});

test("control/ping frames ignored", () => {
  for (const f of ["2", "3", "40", '0{"sid":"x"}', '42["s_authorization"]', "", null]) {
    const r = C.parseFrame(f, {});
    assert.strictEqual(r.ticks.length, 0);
  }
});

test("instruments placeholder → payouts", () => {
  const st = {};
  C.parseFrame('451-["instruments/list",{"_placeholder":true,"num":0}]', st);
  assert.strictEqual(st.pending, "instruments/list");
  const mk = (sym, pay, turbo, p1m) => {
    const a = new Array(30).fill(0);
    a[0] = 1; a[1] = sym; a[2] = sym + " name"; a[5] = pay; a[18] = turbo; a[a.length - 9] = p1m;
    return a;
  };
  const list = [mk("EURUSD_otc", 90, 92, 86), mk("CADCHF_otc", 88, 86, 88), mk("EURJPY", 87, 87, 87), mk("X", 0, 0, 0)];
  const r = C.parseFrame("\u0004" + JSON.stringify(list), st);
  assert.strictEqual(r.payouts.EURUSD_otc, 0.86);   // রক্ষণশীল: সবচেয়ে কম
  assert.strictEqual(r.payouts.CADCHF_otc, 0.86);
  assert.strictEqual(r.payouts.EURJPY, 0.87);
  assert.ok(!("X" in r.payouts));
  assert.strictEqual(st.pending, null);
});

test("history frame → candles / ticks", () => {
  const r = C.parseFrame('\u0004{"asset":"EURUSD_otc","period":60,"candles":[[1700000040,1.1,1.2,1.25,1.05]],"history":[[1700000100.5,1.21,0]]}', {});
  assert.strictEqual(r.history.length, 1);
  assert.deepStrictEqual(r.history[0].candles[0], { t: 1700000040, o: 1.1, c: 1.2, h: 1.25, l: 1.05 });
  assert.deepStrictEqual(r.history[0].ticks[0], [1700000100.5, 1.21]);
});

test("CandleBook builds OHLC and closes on next minute", () => {
  const b = new C.CandleBook();
  const t0 = 1700000040; // মিনিটের শুরু
  assert.strictEqual(b.addTick("A", t0 + 1, 10).length, 0);
  b.addTick("A", t0 + 20, 12); b.addTick("A", t0 + 30, 9); b.addTick("A", t0 + 59.9, 11);
  b.addTick("A", t0 - 5, 99); // পুরোনো tick বাদ
  const closed = b.addTick("A", t0 + 61, 11.5);
  assert.strictEqual(closed.length, 1);
  assert.deepStrictEqual(closed[0], { t: t0, o: 10, h: 12, l: 9, c: 11, n: 4 });
  assert.strictEqual(b.closeStale(t0 + 121).length, 0);
  assert.strictEqual(b.closeStale(t0 + 122).length, 1);
  assert.strictEqual(b.get("A").length, 2);
});

test("ForwardTester: entry = next open, result = close of S+E, gap → void", () => {
  const f = new C.ForwardTester({ expiry: 3 });
  const S = 1700000040;
  f.add("A", S, 1, 0.9);
  assert.strictEqual(f.add("A", S, 1, 0.9), null); // একসাথে একটাই
  f.onClosed("A", { t: S + 60, o: 100, c: 100.5 });
  f.onClosed("A", { t: S + 120, o: 100.5, c: 99 });
  const fin = f.onClosed("A", { t: S + 180, o: 99, c: 100.2 });
  assert.strictEqual(fin.length, 1);
  assert.strictEqual(fin[0].entry, 100);
  assert.strictEqual(fin[0].res, 1);
  f.add("A", S + 180, -1, 0.9);
  const v = f.onClosed("A", { t: S + 300, o: 1, c: 1 }); // S+240 নেই → void
  assert.strictEqual(v[0].res, null);
  const st = f.stats();
  assert.strictEqual(st.n, 1);
  assert.ok(Math.abs(st.pnl - 0.9) < 1e-12);
});

test("inject.js hooks only socket.io and forwards frames, WebSocket still works", () => {
  const posted = [];
  class FakeWS {
    constructor(url) { this.url = url; this.l = []; }
    addEventListener(t, fn) { this.l.push(fn); }
    emit(data) { for (const fn of this.l) fn({ data }); }
  }
  FakeWS.OPEN = 1;
  const win = { WebSocket: FakeWS, location: { origin: "https://market-qx.info" },
    postMessage: (m, o) => posted.push([m, o]), addEventListener() {} };
  const ctx = { window: win, TextDecoder, Blob: class {}, Reflect, Proxy };
  vm.runInNewContext(fs.readFileSync(path.join(__dirname, "..", "extension", "inject.js"), "utf8"), ctx);
  const ws = new win.WebSocket("wss://ws2.market-qx.info/socket.io/?EIO=3&transport=websocket");
  assert.ok(ws instanceof FakeWS);
  assert.strictEqual(win.WebSocket.OPEN, 1);
  ws.emit("42[\"x\"]");
  ws.emit(new TextEncoder().encode('\u0004[["A",1700000000,1,0]]').buffer);
  assert.strictEqual(posted.length, 2);
  assert.strictEqual(posted[1][0].text, '\u0004[["A",1700000000,1,0]]');
  assert.strictEqual(posted[1][1], "https://market-qx.info");
  const other = new win.WebSocket("wss://example.com/chat");
  other.emit("hi");
  assert.strictEqual(posted.length, 2);
});

test("inject.js observes only chart/history outgoing events (never auth), passes all through", () => {
  const posted = [], wire = [];
  class FakeWS {
    constructor(url) { this.url = url; this.readyState = 1; }
    addEventListener() {}
    send(t) { wire.push(t); }
  }
  const win = { WebSocket: FakeWS, location: { origin: "o" }, postMessage: (m) => posted.push(m), addEventListener() {} };
  vm.runInNewContext(fs.readFileSync(path.join(__dirname, "..", "extension", "inject.js"), "utf8"),
    { window: win, TextDecoder, Blob: class {}, Reflect, Proxy });
  const ws = new win.WebSocket("wss://ws2.market-qx.info/socket.io/?EIO=3&transport=websocket");
  ws.send('42["authorization",{"session":"SECRET","isDemo":1}]');
  ws.send('42["instruments/update",{"asset":"EURUSD_otc","period":60}]');
  ws.send('42["orders/open",{"asset":"EURUSD_otc","amount":1}]');
  assert.strictEqual(wire.length, 3);                       // সব আসলভাবে পাঠানো হয়েছে
  assert.strictEqual(posted.length, 1);
  assert.ok(posted[0].__qxr_out === 1 && posted[0].text.includes("instruments/update"));
  assert.ok(!JSON.stringify(posted).includes("SECRET"));
});

test("inject.js command whitelist: only history/load can be sent", () => {
  const sent = [];
  class FakeWS {
    constructor(url) { this.url = url; this.readyState = 1; }
    addEventListener() {}
    send(t) { sent.push(t); }
  }
  const handlers = [];
  const win = { WebSocket: FakeWS, location: { origin: "o" }, postMessage() {},
    addEventListener: (t, f) => handlers.push(f) };
  vm.runInNewContext(fs.readFileSync(path.join(__dirname, "..", "extension", "inject.js"), "utf8"),
    { window: win, TextDecoder, Blob: class {}, Reflect, Proxy });
  new win.WebSocket("wss://ws2.market-qx.info/socket.io/?EIO=3&transport=websocket");
  const cmd = (text) => handlers.forEach((f) => f({ source: win, data: { __qxr_cmd: 1, text } }));
  cmd('42["history/load",{"asset":"EURUSD_otc","index":1700000000,"time":1700000000,"offset":6000,"period":60}]');
  cmd('42["orders/open",{"asset":"EURUSD_otc","amount":5,"action":"call","time":60}]');
  cmd('42["history/load",{"asset":"EURUSD_otc","index":1,"time":1,"offset":6000,"period":60},"x"]');
  cmd('42["history/load",{"asset":"A\\"],[\\"orders","index":1,"time":1,"offset":1,"period":60}]');
  handlers.forEach((f) => f({ source: {}, data: { __qxr_cmd: 1, text: '42["history/load",{"asset":"AB","index":1,"time":1,"offset":1,"period":60}]' } }));
  assert.strictEqual(sent.length, 1);
  assert.ok(sent[0].startsWith('42["history/load"'));
});

test("background.js bridge: only publishable key, only 2 RPCs, apikey header only", async () => {
  const B = require(path.join(__dirname, "..", "extension", "background.js"));
  const ref = "cijohomtputjeacjkcil";
  assert.ok(B.parseCode(ref + ":sb_publishable_FAKEtestKEY_0123456789"));
  assert.strictEqual(B.parseCode(ref + ":sb_secret_FAKEabcdefghijk"), null);                 // secret কী প্রত্যাখ্যান
  assert.strictEqual(B.parseCode(ref + ":eyJhbGciOiJIUzI1NiJ9.eyJyb2xlIjoic2VydmljZV9yb2xlIn0.x"), null); // service_role JWT
  assert.strictEqual(B.parseCode("https://evil.example:sb_publishable_FAKEtestKEY"), null);
  const calls = [];
  global.fetch = async (url, opt) => { calls.push([url, opt]); return { ok: true, status: 200, text: async () => "2" }; };
  const r = await B.call({ code: ref + ":sb_publishable_FAKEtestKEY_0123456789", fn: "qx_candles", body: { p_device: "abcdefgh12345678", p_rows: [] } });
  assert.ok(r.ok);
  assert.strictEqual(calls[0][0], "https://cijohomtputjeacjkcil.supabase.co/rest/v1/rpc/qx_candles");
  assert.strictEqual(calls[0][1].headers.apikey, "sb_publishable_FAKEtestKEY_0123456789");
  assert.ok(!("Authorization" in calls[0][1].headers));
  const bad = await B.call({ code: ref + ":sb_publishable_FAKEtestKEY_0123456789", fn: "candles", body: {} });
  assert.ok(!bad.ok && calls.length === 1, "non-whitelisted fn never fetched");
  delete global.fetch;
});

test("prefill: server candle fixes a partial (few-tick) candle, never a fuller one", () => {
  const b = new C.CandleBook();
  const T = 1700000040;
  b.addTick("A", T + 50, 1.5); b.addTick("A", T + 55, 1.6); b.addTick("A", T + 61, 1.7);  // T: মাঝখান থেকে শুরু, ২ tick
  assert.deepStrictEqual([b.get("A")[0].o, b.get("A")[0].n], [1.5, 2]);
  b.prefill("A", [{ t: T, o: 1.2, h: 1.65, l: 1.1, c: 1.6 }]);            // সার্ভারের পুরো ক্যান্ডেল
  assert.deepStrictEqual([b.get("A")[0].o, b.get("A")[0].l], [1.2, 1.1]);
  b.prefill("A", [{ t: T, o: 9, h: 9, l: 9, c: 9, n: 3 }]);                // কম tick-এর ক্যান্ডেল বদলায় না
  assert.strictEqual(b.get("A")[0].o, 1.2);
});

test("prefill returns only candles newer than the last known; analyze() works", () => {
  const b = new C.CandleBook();
  const base = 1700000040;
  const mk = (k, px) => ({ t: base + 60 * k, o: px, h: px + 0.1, l: px - 0.1, c: px + (k % 3 === 0 ? 0.05 : -0.04) });
  const first = Array.from({ length: 120 }, (_, k) => mk(k, 100 + Math.sin(k / 5)));
  assert.deepStrictEqual(b.prefill("A", first), []);           // প্রথমবার: "নতুন" নয়
  const more = Array.from({ length: 305 }, (_, k) => mk(k, 100 + Math.sin(k / 5) + (k % 7) * 0.01));
  const added = b.prefill("A", more);
  assert.strictEqual(added.length, 185);
  assert.strictEqual(added[0].t, base + 60 * 120);
  assert.strictEqual(b.prefill("A", more).length, 0);
  require(path.join(__dirname, "..", "extension", "model.js"));
  const a = C.analyze(b.get("A"), globalThis.QXModel);
  assert.ok(a && a.pUp > 0 && a.pUp < 1);
  assert.ok(["খুব শক্ত", "শক্ত", "মাঝারি", "হালকা", "দুর্বল"].includes(a.level));
  assert.strictEqual(C.analyze(b.get("A").slice(0, 140), globalThis.QXModel), null); // v2: ১৫০ লাগে
});

test("ForwardTester: two kinds on same symbol, separate expiry", () => {
  const f = new C.ForwardTester({ expiry: 3 });
  const S = 1700000040;
  assert.ok(f.add("A", S, 1, 0.9, "next1", 1));
  assert.ok(f.add("A", S, -1, 0.9, "rsibb", 3));
  assert.strictEqual(f.add("A", S, 1, 0.9, "next1", 1), null);
  const r1 = f.onClosed("A", { t: S + 60, o: 1.0, c: 1.1 });
  assert.strictEqual(r1.length, 1); assert.strictEqual(r1[0].kind, "next1"); assert.strictEqual(r1[0].res, 1);
  f.onClosed("A", { t: S + 120, o: 1.1, c: 1.0 });
  const r3 = f.onClosed("A", { t: S + 180, o: 1.0, c: 0.9 });
  assert.strictEqual(r3[0].kind, "rsibb"); assert.strictEqual(r3[0].res, 1);
});

test("GBM tree evaluator == LightGBM (self-test rows from training)", () => {
  const v3 = JSON.parse(fs.readFileSync(path.join(__dirname, "..", "research", "next_candle_model_v3.json"), "utf8"));
  const g = v3.model.members.find((m) => m.kind === "gbm");
  for (const row of v3.selftest) {
    const F = {};
    g.features.forEach((k, j) => { F[k] = [row.x[j]]; });
    const p = 1 / (1 + Math.exp(-C.gbmRaw(g, F, 0)));
    assert.ok(Math.abs(p - row.p) < 1e-9, p + " vs " + row.p);
  }
  require(path.join(__dirname, "..", "extension", "model.js"));
  assert.deepStrictEqual(globalThis.QXModel.levels, v3.model.levels);   // model.js আর গবেষণা ফাইল একই
});

// Python-এর সাথে মিল: stdin-এ {"close": [...]} দিলে signals প্রিন্ট করে (test_quotex.py ব্যবহার করে)
if (process.argv[2] === "--features") {
  const inp = JSON.parse(fs.readFileSync(0, "utf8"));
  const F = C.computeFeatures(inp.candles);
  const M = JSON.parse(fs.readFileSync(path.join(__dirname, "..", "research", "next_candle_model.json"), "utf8"));
  const p = inp.candles.map((_, i) => C.predictUp(M, F, i));
  process.stdout.write(JSON.stringify({ F, p }));
} else if (process.argv[2] === "--features2") {
  const inp = JSON.parse(fs.readFileSync(0, "utf8"));
  const F = C.computeFeatures2(inp.candles);
  require(path.join(__dirname, "..", "extension", "model.js"));
  const M = globalThis.QXModel;
  const p = inp.candles.map((_, i) => (i < 200 ? 0.5 : C.predictUp(M, F, i)));
  process.stdout.write(JSON.stringify({ F, p }));
} else if (process.argv[2] === "--forward") {
  // content.js-এর একই ক্রম: ক্যান্ডেল বন্ধ → আগে ফল মেলাও → তারপর সিগন্যাল → ভার্চুয়াল ট্রেড
  const inp = JSON.parse(fs.readFileSync(0, "utf8"));
  const f = new C.ForwardTester({ expiry: inp.expiry });
  const closes = [];
  const out = [];
  for (const c of inp.candles) {
    for (const t of f.onClosed("A", c)) if (t.res !== null) out.push([t.S, t.res]);
    closes.push(c.c);
    const s = C.rsiBbRev(closes.slice(-200));
    const d = s[s.length - 1];
    if (closes.length >= 40 && d) f.add("A", c.t, d, 0.9);
  }
  process.stdout.write(JSON.stringify(out));
} else if (process.argv[2] === "--signals") {
  const inp = JSON.parse(fs.readFileSync(0, "utf8"));
  process.stdout.write(JSON.stringify(C.rsiBbRev(inp.close)));
} else {
  Promise.all(pending).then(() => console.log(`\n${passed} টেস্ট পাস`));
}
