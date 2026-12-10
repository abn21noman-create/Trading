/*
 * QX Recorder — মূল লজিক (DOM ছাড়া, তাই Node-এ টেস্ট করা যায়: tests/test_extension.js)
 *
 *  1) parseFrame(): Quotex ওয়েবসাইটের socket.io ফ্রেম থেকে tick / payout / history বের করে
 *     (ফরম্যাট: open-source pyquotex লাইব্রেরি অনুযায়ী — tick = ["EURUSD_otc", 1700000000.123, 1.08452, 0])
 *  2) CandleBook: tick → 1-মিনিট ক্যান্ডেল
 *  3) rsiBbRev(): Python qx/signals.py-এর হুবহু একই সিগন্যাল
 *  3b) computeFeatures()/analyze(): ১০টা ক্যান্ডেল প্যাটার্ন + ১৪টা ইন্ডিকেটর ফিচার + logistic মডেল
 *      → "পরের ক্যান্ডেল" সম্ভাবনা (Python qx/features.py + research/next_candle_lab.py-এর হুবহু পোর্ট)
 *  4) ForwardTester: প্রতিটা সিগন্যালের ভার্চুয়াল ফল (এন্ট্রি = পরের ক্যান্ডেলের open,
 *     ফল = সিগন্যাল-ক্যান্ডেল + E মিনিটের close) — Python paper.py-এর সাথে একই নিয়ম
 *
 * ⚠️ কোনো অর্ডার পাঠায় না, কোনো বাটনে ক্লিক করে না। শুধু যা স্ক্রিনে আসে তা পড়ে।
 */
(function (root) {
  "use strict";

  const TF = 60; // সেকেন্ড

  // ------------------------------------------------------------------ frame parsing
  function jsonPart(text) {
    if (typeof text !== "string") return null;
    let i = 0;
    while (i < text.length && text[i] !== "[" && text[i] !== "{") i++;
    if (i >= text.length) return null;
    try {
      return JSON.parse(text.slice(i));
    } catch (e) {
      return null;
    }
  }

  function isTick(a) {
    return Array.isArray(a) && a.length >= 3 && typeof a[0] === "string" &&
      typeof a[1] === "number" && typeof a[2] === "number" && a[1] > 1e9 && a[1] < 1e11;
  }

  function payoutFromInstrument(it) {
    // pyquotex: i[5] = payment, i[18] = turbo_payment, i[-9] = profit 1M — রক্ষণশীলভাবে সবচেয়ে কমটা
    const c = [it[5], it[18], it[it.length - 9]].filter(
      (v) => typeof v === "number" && v > 10 && v <= 100);
    return c.length ? Math.min(...c) / 100 : null;
  }

  function isInstrumentList(a) {
    return Array.isArray(a) && a.length > 3 && a.slice(0, 3).every(
      (x) => Array.isArray(x) && x.length > 20 && typeof x[1] === "string");
  }

  /**
   * state = { pending: null } — socket.io-র "placeholder" টেক্সট ফ্রেমের পরের বাইনারি ফ্রেম চেনার জন্য।
   * ফেরত: { ticks: [[sym, ts, price]], payouts: {sym: 0.86}, history: [{asset, period, candles, ticks}] }
   */
  function parseFrame(text, state) {
    const out = { ticks: [], payouts: {}, history: [] };
    if (typeof text !== "string" || !text.length) return out;
    state = state || {};
    const isControl = /^\d/.test(text);
    if (isControl && text.indexOf("_placeholder") >= 0) {
      const m = text.match(/\["([^"]+)"/);
      state.pending = m ? m[1] : null;
      return out;
    }
    let js = jsonPart(text);
    if (js === null) return out;
    const pending = isControl ? null : state.pending;
    if (!isControl) state.pending = null;
    // socket.io টেক্সট ইভেন্ট 42["event", {..}] → ডাটা অংশ (instruments/list আলাদা নিচে)
    if (Array.isArray(js) && js.length === 2 && typeof js[0] === "string" && js[0] !== "instruments/list" &&
        js[1] && typeof js[1] === "object" && !Array.isArray(js[1])) js = js[1];

    // ১) instruments (payout)
    let inst = null;
    if (pending && pending.indexOf("instruments") >= 0) {
      inst = Array.isArray(js) ? js : (js && js.list);
    } else if (isInstrumentList(js)) {
      inst = js;
    } else if (Array.isArray(js) && js[0] === "instruments/list" && Array.isArray(js[1])) {
      inst = js[1];
    }
    if (inst && isInstrumentList(inst)) {
      out.open = {};
      for (const it of inst) {
        const p = payoutFromInstrument(it);
        if (p !== null) out.payouts[it[1]] = p;
        if (typeof it[14] === "boolean" || typeof it[14] === "number") out.open[it[1]] = !!it[14];
      }
      return out;
    }

    // ২) ticks: [["EURUSD_otc", ts, price, dir], ...]
    if (Array.isArray(js) && js.length && js.every(isTick)) {
      for (const t of js) out.ticks.push([t[0], t[1], t[2]]);
      return out;
    }
    if (isTick(js)) {
      out.ticks.push([js[0], js[1], js[2]]);
      return out;
    }

    // ৩) history: {asset, period, history: [[ts, price, ..]], candles: [[t, o, c, h, l], ..]}
    if (js && typeof js === "object" && !Array.isArray(js) && typeof js.asset === "string") {
      const h = { asset: js.asset, period: js.period || null, candles: [], ticks: [] };
      const clist = Array.isArray(js.candles) ? js.candles : Array.isArray(js.data) ? js.data : null;
      if (clist) {
        for (const c of clist) {
          if (Array.isArray(c) && c.length >= 5) h.candles.push({ t: +c[0], o: +c[1], c: +c[2], h: +c[3], l: +c[4] });
          else if (c && typeof c === "object" && c.time != null && c.open != null) {
            h.candles.push({ t: +c.time, o: +c.open, c: +c.close, h: +c.high, l: +c.low });
          }
        }
      }
      if (Array.isArray(js.history)) {
        for (const x of js.history) {
          if (Array.isArray(x) && x.length >= 2 && typeof x[0] === "number") h.ticks.push([x[0], +x[1]]);
        }
      }
      if (h.candles.length || h.ticks.length) out.history.push(h);
    }
    return out;
  }

  // ------------------------------------------------------------------ candles
  class CandleBook {
    constructor(maxPerSymbol) {
      this.max = maxPerSymbol || 5000;
      this.closed = {}; // sym -> [{t,o,h,l,c,n}]  (t = মিনিটের শুরু, সেকেন্ডে)
      this.live = {}; //   sym -> চলমান ক্যান্ডেল
    }

    /** একটা tick যোগ করে; কোনো ক্যান্ডেল বন্ধ হলে সেগুলো ফেরত দেয় */
    addTick(sym, ts, price) {
      const b = Math.floor(ts / TF) * TF;
      const cur = this.live[sym];
      const closed = [];
      if (!cur) {
        this.live[sym] = { t: b, o: price, h: price, l: price, c: price, n: 1 };
        return closed;
      }
      if (b < cur.t) return closed; // পুরোনো/উল্টো tick — বাদ
      if (b === cur.t) {
        cur.h = Math.max(cur.h, price); cur.l = Math.min(cur.l, price); cur.c = price; cur.n++;
        return closed;
      }
      this._push(sym, cur);
      closed.push(cur);
      this.live[sym] = { t: b, o: price, h: price, l: price, c: price, n: 1 };
      return closed;
    }

    /** ঘড়ি দিয়ে বন্ধ (tick না এলেও মিনিট শেষ হলে) */
    closeStale(nowSec) {
      const res = [];
      for (const sym of Object.keys(this.live)) {
        const cur = this.live[sym];
        if (cur && nowSec >= cur.t + TF + 2) {
          this._push(sym, cur);
          res.push([sym, cur]);
          delete this.live[sym];
        }
      }
      return res;
    }

    /** history থেকে আগের ক্যান্ডেল ভরা (শুধু 60s period) — সিগন্যাল তাড়াতাড়ি শুরু হয় */
    prefill(sym, candles, maxT) {
      const arr = this.closed[sym] || (this.closed[sym] = []);
      const have = new Set(arr.map((x) => x.t));
      const lastT = arr.length ? arr[arr.length - 1].t : -Infinity;
      const liveT = this.live[sym] ? this.live[sym].t : Infinity;
      const lim = maxT == null ? Infinity : maxT;
      const added = [];
      for (const c of candles) {
        if (c.t % TF !== 0 || c.t >= liveT || c.t > lim) continue;
        if (have.has(c.t)) {
          // সার্ভারের ক্যান্ডেল (বা বেশি tick-ওয়ালা ক্যান্ডেল) আধা-ক্যান্ডেলকে ঠিক করে দেয়
          // (যেমন ট্যাব বদলানোর পর মিনিটের মাঝখান থেকে শুরু হওয়া ক্যান্ডেল)
          const cn = c.n != null ? c.n : 1000;
          const old = arr.find((x) => x.t === c.t);
          if (old && cn > (old.n || 0)) Object.assign(old, { o: c.o, h: c.h, l: c.l, c: c.c, n: cn });
          continue;
        }
        const x = { t: c.t, o: c.o, h: c.h, l: c.l, c: c.c, n: c.n != null ? c.n : 1000 };
        arr.push(x); have.add(c.t);
        if (c.t > lastT) added.push(x);
      }
      arr.sort((a, b) => a.t - b.t);
      if (arr.length > this.max) arr.splice(0, arr.length - this.max);
      added.sort((a, b) => a.t - b.t);
      return lastT === -Infinity ? [] : added; // প্রথমবার ভরলে "নতুন" ধরা হয় না
    }

    _push(sym, c) {
      const arr = this.closed[sym] || (this.closed[sym] = []);
      if (arr.length && arr[arr.length - 1].t >= c.t) return;
      arr.push(c);
      if (arr.length > this.max) arr.splice(0, arr.length - this.max);
    }

    get(sym) {
      return this.closed[sym] || [];
    }
  }

  // ------------------------------------------------------------------ indicators (Python-এর সাথে হুবহু)
  function ewmAlpha(x, alpha) {
    const out = new Array(x.length);
    let m = x[0];
    out[0] = m;
    for (let i = 1; i < x.length; i++) {
      m = alpha * x[i] + (1 - alpha) * m;
      out[i] = m;
    }
    return out;
  }

  function rsi(close, n) {
    n = n || 14;
    const up = [], dn = [];
    for (let i = 0; i < close.length; i++) {
      const d = i === 0 ? 0 : close[i] - close[i - 1];
      up.push(d > 0 ? d : 0);
      dn.push(d < 0 ? -d : 0);
    }
    const u = ewmAlpha(up, 1 / n), v = ewmAlpha(dn, 1 / n);
    return u.map((a, i) => (v[i] === 0 ? 100 : 100 - 100 / (1 + a / v[i])));
  }

  function bbands(close, n, k) {
    n = n || 20; k = k || 2;
    const lb = [], ub = [];
    for (let i = 0; i < close.length; i++) {
      if (i < n - 1) { lb.push(NaN); ub.push(NaN); continue; }
      let s = 0;
      for (let j = i - n + 1; j <= i; j++) s += close[j];
      const m = s / n;
      let ss = 0;
      for (let j = i - n + 1; j <= i; j++) ss += (close[j] - m) * (close[j] - m);
      const sd = Math.sqrt(ss / n);
      lb.push(m - k * sd); ub.push(m + k * sd);
    }
    return [lb, ub];
  }

  /** প্রতিটা ক্যান্ডেলের জন্য +1 CALL / -1 PUT / 0 */
  function rsiBbRev(close) {
    const r = rsi(close, 14);
    const [lb, ub] = bbands(close, 20, 2);
    return close.map((c, i) => {
      if (i < 30) return 0;
      if (c < lb[i] && r[i] < 30) return 1;
      if (c > ub[i] && r[i] > 70) return -1;
      return 0;
    });
  }

  function breakeven(p) { return 1 / (1 + p); }
  const RESEARCH_WINRATE = 0.535;

  function wilson(w, n) {
    if (!n) return [NaN, NaN];
    const z = 1.96, p = w / n, den = 1 + z * z / n;
    const c = (p + z * z / (2 * n)) / den;
    const h = (z * Math.sqrt(p * (1 - p) / n + z * z / (4 * n * n))) / den;
    return [c - h, c + h];
  }

  // ------------------------------------------------------------------ forward tester
  class ForwardTester {
    constructor(opts) {
      this.expiry = (opts && opts.expiry) || 3; // ডিফল্ট (kind-এ আলাদা দেওয়া না হলে)
      this.open = []; // {sym, kind, S, dir, payout, expiry, entry}
      this.done = []; // {..., res: 1/-1/0}
    }

    /** সিগন্যাল-ক্যান্ডেলের শুরু S (সেকেন্ড)। kind = "next1" (পরের ক্যান্ডেল) / "rsibb" ইত্যাদি */
    add(sym, S, dir, payout, kind, expiry) {
      kind = kind || "rsibb";
      if (this.open.some((t) => t.sym === sym && t.kind === kind)) return null; // এক symbol+kind-এ একটাই
      const t = { sym, kind, S, dir, payout, expiry: expiry || this.expiry, entry: null, otc: /_otc$/i.test(sym) };
      this.open.push(t);
      return t;
    }

    /** sym-এর কোনো ক্যান্ডেল বন্ধ হলে ডাকো */
    onClosed(sym, candle) {
      const fin = [];
      for (const t of this.open) {
        if (t.sym !== sym) continue;
        if (t.entry === null && candle.t === t.S + TF) t.entry = candle.o;
        const expT = t.S + t.expiry * TF;
        if (candle.t === expT && t.entry !== null) {
          const mv = candle.c - t.entry;
          t.res = mv === 0 ? 0 : (mv > 0) === (t.dir > 0) ? 1 : -1;
          fin.push(t);
        } else if (candle.t > expT || (t.entry === null && candle.t > t.S + TF)) {
          t.res = null; // গ্যাপ → VOID
          fin.push(t);
        }
      }
      this.open = this.open.filter((t) => fin.indexOf(t) < 0);
      for (const t of fin) if (t.res !== null) this.done.push(t);
      return fin;
    }

    stats(filter) {
      const d = this.done.filter((t) => t.res !== 0 && (!filter || filter(t)));
      const n = d.length, w = d.filter((t) => t.res === 1).length;
      const be = n ? d.reduce((s, t) => s + breakeven(t.payout), 0) / n : NaN;
      const pnl = d.reduce((s, t) => s + (t.res === 1 ? t.payout : -1), 0);
      const [lo, hi] = wilson(w, n);
      let verdict = "ডাটা জমছে…";
      if (n >= 30) verdict = lo > be ? "প্রমাণিত লাভজনক" : hi < be ? "প্রমাণিত লোকসান" : "এখনো অনিশ্চিত";
      return { n, w, wr: n ? w / n : NaN, be, lo, hi, pnl, verdict };
    }
  }

  // ------------------------------------------------------------------ features (Python qx/features.py-এর হুবহু পোর্ট)
  const PATTERNS = ["engulfing", "hammer_star", "marubozu", "harami", "three_soldiers_crows",
    "morning_evening_star", "doji_reversal", "piercing_darkcloud", "tweezer", "inside_break"];
  const NUMERIC = ["rsi14", "rsi3", "bb_pctb", "ema_trend", "ema50_dist", "stoch", "macd_hist",
    "streak", "ret1", "ret3", "body", "upper_wick", "lower_wick", "range_atr"];
  const FEATURES = PATTERNS.concat(NUMERIC);
  const PATTERN_BN = {
    engulfing: ["বুলিশ এনগালফিং", "বেয়ারিশ এনগালফিং"], hammer_star: ["হ্যামার", "শুটিং স্টার"],
    marubozu: ["সবুজ মারুবোজু", "লাল মারুবোজু"], harami: ["বুলিশ হারামি", "বেয়ারিশ হারামি"],
    three_soldiers_crows: ["৩ সাদা সৈন্য", "৩ কালো কাক"], morning_evening_star: ["মর্নিং স্টার", "ইভনিং স্টার"],
    doji_reversal: ["ডোজি→উপরে", "ডোজি→নিচে"], piercing_darkcloud: ["পিয়ার্সিং", "ডার্ক ক্লাউড"],
    tweezer: ["টুইজার বটম", "টুইজার টপ"], inside_break: ["ইনসাইড-বার ব্রেক↑", "ইনসাইড-বার ব্রেক↓"],
  };

  const ema = (x, n) => ewmAlpha(x, 2 / (n + 1));
  const roll = (x, k) => x.map((v, i) => (i < k ? x[0] : x[i - k]));
  const sign = (v) => (v > 0 ? 1 : v < 0 ? -1 : 0);
  const clip = (v, a, b) => Math.min(b, Math.max(a, v));
  function rollingStat(x, n, fn) {
    const out = new Array(x.length);
    for (let i = 0; i < x.length; i++) {
      const w = x.slice(Math.max(0, i - n + 1), i + 1);
      out[i] = fn(w);
    }
    return out;
  }
  const meanOf = (w) => w.reduce((a, b) => a + b, 0) / w.length;
  const stdOf = (w) => { const m = meanOf(w); return Math.sqrt(w.reduce((a, b) => a + (b - m) * (b - m), 0) / w.length); };

  /** candles [{o,h,l,c}] → {নাম: array} */
  function computeFeatures(candles) {
    const o = candles.map((x) => x.o), h = candles.map((x) => x.h), l = candles.map((x) => x.l), c = candles.map((x) => x.c);
    const N = c.length;
    const rng = c.map((_, i) => Math.max(h[i] - l[i], 1e-12));
    const body = c.map((v, i) => v - o[i]);
    const absb = body.map(Math.abs);
    const upw = c.map((v, i) => h[i] - Math.max(o[i], v));
    const low = c.map((v, i) => Math.min(o[i], v) - l[i]);
    const c1 = roll(c, 1), o1 = roll(o, 1), h1 = roll(h, 1), l1 = roll(l, 1), o2 = roll(o, 2), c2 = roll(c, 2);
    const h2 = roll(h, 2), l2 = roll(l, 2), c3 = roll(c, 3);
    const tr = c.map((_, i) => Math.max(h[i] - l[i], Math.abs(h[i] - c1[i]), Math.abs(l[i] - c1[i])));
    const atr = ewmAlpha(tr, 1 / 14).map((v) => Math.max(v, 1e-12));
    const col = body.map(sign);
    const col1 = c1.map((v, i) => sign(v - o1[i])), col2 = c2.map((v, i) => sign(v - o2[i]));
    const absb1 = c1.map((v, i) => Math.abs(v - o1[i])), absb2 = c2.map((v, i) => Math.abs(v - o2[i]));
    const e9 = ema(c, 9), e21 = ema(c, 21), e50 = ema(c, 50), e10 = ema(c, 10);
    const F = {};
    for (const k of FEATURES) F[k] = new Array(N).fill(0);
    const r14 = rsi(c, 14), r3 = rsi(c, 3);
    const m20 = rollingStat(c, 20, meanOf), sd20 = rollingStat(c, 20, stdOf);
    const hh = rollingStat(h, 14, (w) => Math.max(...w)), ll = rollingStat(l, 14, (w) => Math.min(...w));
    const e26 = ema(c, 26), e12 = ema(c, 12);
    const macdL = e12.map((v, i) => v - e26[i]);
    const sigL = ema(macdL, 9);
    let st = 0;
    for (let i = 0; i < N; i++) {
      if (i > 0 && col[i] !== 0 && sign(st) === col[i]) st += col[i];
      else st = col[i];
      if (i < 50) continue;
      const downCtx = c1[i] < e10[i], upCtx = c1[i] > e10[i];
      F.engulfing[i] = col1[i] < 0 && col[i] > 0 && c[i] >= o1[i] && o[i] <= c1[i] ? 1
        : col1[i] > 0 && col[i] < 0 && c[i] <= o1[i] && o[i] >= c1[i] ? -1 : 0;
      const small = absb[i] <= 0.35 * rng[i], bb = Math.max(absb[i], 1e-12);
      F.hammer_star[i] = small && low[i] >= 2 * bb && upw[i] <= 0.25 * rng[i] && downCtx ? 1
        : small && upw[i] >= 2 * bb && low[i] <= 0.25 * rng[i] && upCtx ? -1 : 0;
      F.marubozu[i] = absb[i] >= 0.9 * rng[i] ? col[i] : 0;
      F.harami[i] = absb1[i] > 0 && Math.max(o[i], c[i]) <= Math.max(o1[i], c1[i]) && Math.min(o[i], c[i]) >= Math.min(o1[i], c1[i])
        && absb[i] < 0.5 * absb1[i] && col[i] !== 0 ? -col1[i] : 0;
      F.three_soldiers_crows[i] = col[i] > 0 && col1[i] > 0 && col2[i] > 0 && c[i] > c1[i] && c1[i] > c2[i] ? 1
        : col[i] < 0 && col1[i] < 0 && col2[i] < 0 && c[i] < c1[i] && c1[i] < c2[i] ? -1 : 0;
      const mid2 = (o2[i] + c2[i]) / 2, starSmall = absb1[i] <= 0.3 * Math.max(absb2[i], 1e-12);
      F.morning_evening_star[i] = col2[i] < 0 && starSmall && col[i] > 0 && c[i] > mid2 ? 1
        : col2[i] > 0 && starSmall && col[i] < 0 && c[i] < mid2 ? -1 : 0;
      const doji1 = absb1[i] <= 0.1 * Math.max(h1[i] - l1[i], 1e-12);
      F.doji_reversal[i] = doji1 && col[i] > 0 && downCtx ? 1 : doji1 && col[i] < 0 && upCtx ? -1 : 0;
      const mid1 = (o1[i] + c1[i]) / 2;
      F.piercing_darkcloud[i] = col1[i] < 0 && col[i] > 0 && o[i] <= c1[i] && c[i] > mid1 && c[i] < o1[i] ? 1
        : col1[i] > 0 && col[i] < 0 && o[i] >= c1[i] && c[i] < mid1 && c[i] > o1[i] ? -1 : 0;
      const tol = 0.1 * atr[i];
      F.tweezer[i] = Math.abs(l[i] - l1[i]) <= tol && col1[i] < 0 && col[i] > 0 ? 1
        : Math.abs(h[i] - h1[i]) <= tol && col1[i] > 0 && col[i] < 0 ? -1 : 0;
      const inside1 = h1[i] <= h2[i] && l1[i] >= l2[i];
      F.inside_break[i] = inside1 && c[i] > h1[i] ? 1 : inside1 && c[i] < l1[i] ? -1 : 0;
      F.rsi14[i] = (r14[i] - 50) / 50;
      F.rsi3[i] = (r3[i] - 50) / 50;
      F.bb_pctb[i] = clip((c[i] - m20[i]) / Math.max(2 * sd20[i], 1e-12), -3, 3);
      F.ema_trend[i] = clip((e9[i] - e21[i]) / atr[i], -5, 5);
      F.ema50_dist[i] = clip((c[i] - e50[i]) / atr[i], -10, 10);
      F.stoch[i] = ((c[i] - ll[i]) / Math.max(hh[i] - ll[i], 1e-12)) * 2 - 1;
      F.macd_hist[i] = clip((macdL[i] - sigL[i]) / atr[i], -5, 5);
      F.streak[i] = clip(st, -6, 6) / 6;
      F.ret1[i] = clip((c[i] - c1[i]) / atr[i], -5, 5);
      F.ret3[i] = clip((c[i] - c3[i]) / atr[i], -8, 8);
      F.body[i] = body[i] / rng[i];
      F.upper_wick[i] = upw[i] / rng[i];
      F.lower_wick[i] = low[i] / rng[i];
      F.range_atr[i] = clip(rng[i] / atr[i], 0, 6);
    }
    return F;
  }

  // ------------------------------------------------------------------ v2 ফিচার (qx/features2.py-এর হুবহু)
  const EXTRA = ["ret5", "ret15", "ret60", "pos30", "pos120", "vol_ratio", "ac30", "ac_x_ret1",
    "col_sum5", "body1", "body2", "ema100_dist", "wick_bal3", "rng_trend"];
  const WARM2 = 130; // qx/features2.py WARM
  const FEATURES2 = FEATURES.concat(EXTRA);

  function rsumExact(x, n) {
    const out = new Array(x.length);
    for (let i = 0; i < x.length; i++) {
      let s = 0;
      for (let j = Math.max(0, i - n + 1); j <= i; j++) s += x[j];
      out[i] = s;
    }
    return out;
  }
  function rext(x, n, isMax) {
    const out = new Array(x.length);
    for (let i = 0; i < x.length; i++) {
      let m = x[i];
      for (let j = Math.max(0, i - n + 1); j < i; j++) m = isMax ? Math.max(m, x[j]) : Math.min(m, x[j]);
      out[i] = m;
    }
    return out;
  }

  function computeFeatures2(candles) {
    const F = computeFeatures(candles);
    const o = candles.map((x) => x.o), h = candles.map((x) => x.h), l = candles.map((x) => x.l), c = candles.map((x) => x.c);
    const N = c.length;
    const rng = c.map((_, i) => Math.max(h[i] - l[i], 1e-12));
    const c1 = roll(c, 1);
    const tr = c.map((_, i) => Math.max(h[i] - l[i], Math.abs(h[i] - c1[i]), Math.abs(l[i] - c1[i])));
    const atr = ewmAlpha(tr, 1 / 14).map((v) => Math.max(v, 1e-12));
    const atrL = ewmAlpha(tr, 1 / 240);
    const c5 = roll(c, 5), c15 = roll(c, 15), c60 = roll(c, 60);
    const hh30 = rext(h, 30, true), ll30 = rext(l, 30, false), hh120 = rext(h, 120, true), ll120 = rext(l, 120, false);
    const r = c.map((v, i) => v - c1[i]);
    const r1 = roll(r, 1);
    const num = rsumExact(r.map((v, i) => v * r1[i]), 30), den = rsumExact(r.map((v) => v * v), 30);
    const col = c.map((v, i) => sign(v - o[i]));
    const cs5 = rsumExact(col, 5);
    const bodyN = c.map((v, i) => (v - o[i]) / rng[i]);
    const b1 = roll(bodyN, 1), b2 = roll(bodyN, 2);
    const e100 = ema(c, 100);
    const wb = rsumExact(c.map((v, i) => (Math.min(o[i], v) - l[i]) / rng[i] - (h[i] - Math.max(o[i], v)) / rng[i]), 3);
    const er5 = ema(rng, 5), er30 = ema(rng, 30);
    for (const k of EXTRA) F[k] = new Array(N).fill(0);
    for (let i = 0; i < N; i++) {
      if (i < WARM2) { for (const k of FEATURES) F[k][i] = 0; continue; }
      F.ret5[i] = clip((c[i] - c5[i]) / atr[i], -10, 10);
      F.ret15[i] = clip((c[i] - c15[i]) / atr[i], -15, 15);
      F.ret60[i] = clip((c[i] - c60[i]) / atr[i], -25, 25);
      F.pos30[i] = ((c[i] - ll30[i]) / Math.max(hh30[i] - ll30[i], 1e-12)) * 2 - 1;
      F.pos120[i] = ((c[i] - ll120[i]) / Math.max(hh120[i] - ll120[i], 1e-12)) * 2 - 1;
      F.vol_ratio[i] = clip(atr[i] / Math.max(atrL[i], 1e-12), 0, 5);
      F.ac30[i] = clip(num[i] / Math.max(den[i], 1e-18), -1, 1);
      F.ac_x_ret1[i] = F.ac30[i] * F.ret1[i];
      F.col_sum5[i] = cs5[i] / 5;
      F.body1[i] = b1[i];
      F.body2[i] = b2[i];
      F.ema100_dist[i] = clip((c[i] - e100[i]) / atr[i], -20, 20);
      F.wick_bal3[i] = wb[i] / 3;
      F.rng_trend[i] = clip(er5[i] / Math.max(er30[i], 1e-12), 0, 5);
    }
    return F;
  }

  /** LightGBM গাছ (research-এ compact করা): প্রতিটা গাছ {f,t,l,r,v}; child < 0 মানে পাতা ~child */
  function gbmRaw(gbm, F, i) {
    let z = 0;
    for (const tr of gbm.trees) {
      let n = 0;
      for (;;) {
        const x = F[gbm.features[tr.f[n]]][i];
        const nx = x <= tr.t[n] ? tr.l[n] : tr.r[n];
        if (nx < 0) { z += tr.v[~nx]; break; }
        n = nx;
      }
    }
    return z;
  }

  function sigmoid(z) { return 1 / (1 + Math.exp(-z)); }

  /** মডেল (research/next_candle_model.json) দিয়ে শেষ ক্যান্ডেলের পরে "উপরে যাওয়ার" সম্ভাবনা */
  function predictUp(model, F, i) {
    if (model.kind === "gbm") return sigmoid(gbmRaw(model, F, i));
    if (model.kind === "ens") {
      let p = 0;
      for (const m of model.members) p += predictUp(m, F, i);
      return p / model.members.length;
    }
    let z = model.b;
    for (let k = 0; k < model.features.length; k++) {
      const x = F[model.features[k]][i];
      z += model.w[k] * ((x - model.mu[k]) / model.sd[k]);
    }
    return sigmoid(z);
  }

  /** একটা অ্যাসেটের শেষ বন্ধ ক্যান্ডেলের পুরো বিশ্লেষণ */
  function analyze(candles, model, opts) {
    opts = opts || {};
    const th = opts.threshold == null ? 0.04 : opts.threshold;
    const v2 = !!(model && model.v === 2);
    const win = candles.slice(v2 ? -600 : -300);
    if (win.length < (v2 ? 150 : 60)) return null; // Quotex পেজ নিজেই ~২০০টা দেয়
    const F = v2 ? computeFeatures2(win) : computeFeatures(win);
    const i = win.length - 1;
    const patterns = [];
    for (const p of PATTERNS) {
      const v = F[p][i];
      if (v) patterns.push({ key: p, dir: v, name: PATTERN_BN[p][v > 0 ? 0 : 1] });
    }
    const votes = {
      RSI: F.rsi14[i] < -0.4 ? 1 : F.rsi14[i] > 0.4 ? -1 : 0, // <30 → উপরে (রিভার্সাল)
      BB: F.bb_pctb[i] < -1 ? 1 : F.bb_pctb[i] > 1 ? -1 : 0,
      EMA: sign(F.ema_trend[i]),
      Stoch: F.stoch[i] < -0.6 ? 1 : F.stoch[i] > 0.6 ? -1 : 0,
      MACD: sign(F.macd_hist[i]),
    };
    const p = model ? predictUp(model, F, i) : 0.5;
    const conf = Math.abs(p - 0.5);
    const closes = win.map((x) => x.c);
    const rb = rsiBbRev(closes);
    let level, strong;
    if (model && model.levels) {
      // লেভেল = গবেষণার ভ্যালিড ডাটায় আত্মবিশ্বাসের quantile (c05 = সেরা 0.5% ক্যান্ডেল …)
      const L = model.levels;
      level = conf >= L.c05 ? "খুব শক্ত" : conf >= L.c1 ? "শক্ত" : conf >= L.c2 ? "মাঝারি" : L.c5 != null && conf >= L.c5 ? "হালকা" : "দুর্বল";
      strong = conf >= (L[opts.minLevel || "c1"] != null ? L[opts.minLevel || "c1"] : L.c1);
    } else {
      level = conf >= 0.08 ? "খুব শক্ত" : conf >= 0.06 ? "শক্ত" : conf >= th ? "মাঝারি" : "দুর্বল";
      strong = conf >= th;
    }
    return { t: win[i].t, pUp: p, dir: p > 0.5 ? 1 : -1, conf, strong, patterns, votes, rsibb: rb[rb.length - 1], level };
  }

  // ------------------------------------------------------------------ CSV
  function toCSV(book) {
    const rows = ["time_utc,symbol,open,high,low,close,ticks"];
    for (const sym of Object.keys(book.closed).sort()) {
      for (const c of book.closed[sym]) {
        rows.push([new Date(c.t * 1000).toISOString().slice(0, 19).replace("T", " "),
          sym, c.o, c.h, c.l, c.c, c.n].join(","));
      }
    }
    return rows.join("\n") + "\n";
  }

  const api = { TF, jsonPart, parseFrame, payoutFromInstrument, CandleBook, rsi, bbands, rsiBbRev,
    breakeven, wilson, ForwardTester, toCSV, RESEARCH_WINRATE,
    PATTERNS, NUMERIC, FEATURES, PATTERN_BN, computeFeatures, predictUp, analyze,
    EXTRA, FEATURES2, computeFeatures2, gbmRaw };
  if (typeof module !== "undefined" && module.exports) module.exports = api;
  else root.QXCore = api;
})(typeof window !== "undefined" ? window : globalThis);
