/*
 * QX Recorder — মূল লজিক (DOM ছাড়া, তাই Node-এ টেস্ট করা যায়: tests/test_extension.js)
 *
 *  1) parseFrame(): Quotex ওয়েবসাইটের socket.io ফ্রেম থেকে tick / payout / history বের করে
 *     (ফরম্যাট: open-source pyquotex লাইব্রেরি অনুযায়ী — tick = ["EURUSD_otc", 1700000000.123, 1.08452, 0])
 *  2) CandleBook: tick → 1-মিনিট ক্যান্ডেল
 *  3) rsiBbRev(): Python qx/signals.py-এর হুবহু একই সিগন্যাল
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
    const js = jsonPart(text);
    if (js === null) return out;
    const pending = isControl ? null : state.pending;
    if (!isControl) state.pending = null;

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
      for (const it of inst) {
        const p = payoutFromInstrument(it);
        if (p !== null) out.payouts[it[1]] = p;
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
      if (Array.isArray(js.candles)) {
        for (const c of js.candles) {
          if (Array.isArray(c) && c.length >= 5) h.candles.push({ t: +c[0], o: +c[1], c: +c[2], h: +c[3], l: +c[4] });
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
    prefill(sym, candles) {
      const arr = this.closed[sym] || (this.closed[sym] = []);
      const have = new Set(arr.map((x) => x.t));
      const liveT = this.live[sym] ? this.live[sym].t : Infinity;
      for (const c of candles) {
        if (c.t % TF !== 0 || have.has(c.t) || c.t >= liveT) continue;
        arr.push({ t: c.t, o: c.o, h: c.h, l: c.l, c: c.c, n: 0 });
      }
      arr.sort((a, b) => a.t - b.t);
      if (arr.length > this.max) arr.splice(0, arr.length - this.max);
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
      this.expiry = (opts && opts.expiry) || 3;
      this.open = []; // {sym, S, dir, payout, entry}
      this.done = []; // {..., res: 1/-1/0}
    }

    /** সিগন্যাল-ক্যান্ডেলের শুরু S (সেকেন্ড) */
    add(sym, S, dir, payout) {
      if (this.open.some((t) => t.sym === sym)) return null; // এক symbol-এ একটাই
      const t = { sym, S, dir, payout, entry: null, otc: /_otc$/i.test(sym) };
      this.open.push(t);
      return t;
    }

    /** sym-এর কোনো ক্যান্ডেল বন্ধ হলে ডাকো */
    onClosed(sym, candle, book) {
      const fin = [];
      for (const t of this.open) {
        if (t.sym !== sym) continue;
        if (t.entry === null && candle.t === t.S + TF) t.entry = candle.o;
        const expT = t.S + this.expiry * TF;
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
    breakeven, wilson, ForwardTester, toCSV, RESEARCH_WINRATE };
  if (typeof module !== "undefined" && module.exports) module.exports = api;
  else root.QXCore = api;
})(typeof window !== "undefined" ? window : globalThis);
