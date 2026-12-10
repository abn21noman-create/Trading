/*
 * QX Recorder — background service worker: 🛰 লাইভ ব্রিজ
 *
 * content.js বন্ধ হওয়া ক্যান্ডেল আর স্ট্যাটাস পাঠায় → এখানে থেকে ব্যবহারকারীর নিজের Supabase প্রজেক্টে যায়।
 * নিরাপত্তা:
 *  - শুধু দুটো ডাটাবেস-ফাংশন ডাকা যায় (qx_candles, qx_event) — অন্য কোনো টেবিল/URL নয়
 *  - শুধু "publishable" কী গ্রহণ করে; secret / service_role কী ভুল করে দিলেও প্রত্যাখ্যান করে
 *  - ডাটাবেসে anon শুধু ওই দুটো ফাংশন চালাতে পারে, কোনো টেবিল পড়তে/মুছতে পারে না
 *  - Quotex-এর পাসওয়ার্ড/কুকি/ব্যালান্স কখনো এখানে আসে না
 */
(function () {
  "use strict";
  const FNS = { qx_candles: 1, qx_event: 1 };

  function parseCode(code) {
    const m = String(code || "").trim().match(/^([a-z]{20}):(sb_publishable_[A-Za-z0-9_-]{10,})$/);
    return m ? { ref: m[1], key: m[2] } : null;
  }

  async function call(msg) {
    const c = parseCode(msg.code);
    if (!c) return { ok: false, err: "ব্রিজ কোড ভুল (ফরম্যাট: প্রজেক্টref:sb_publishable_…)" };
    if (!FNS[msg.fn]) return { ok: false, err: "অনুমতি নেই" };
    const body = JSON.stringify(msg.body || {});
    if (body.length > 900000) return { ok: false, err: "খুব বড়" };
    try {
      const r = await fetch(`https://${c.ref}.supabase.co/rest/v1/rpc/${msg.fn}`, {
        method: "POST",
        headers: { apikey: c.key, "Content-Type": "application/json" },
        body,
      });
      const text = (await r.text()).slice(0, 300);
      return { ok: r.ok, status: r.status, body: text, err: r.ok ? null : `HTTP ${r.status}: ${text}` };
    } catch (e) {
      return { ok: false, err: String((e && e.message) || e).slice(0, 200) };
    }
  }

  const api = { parseCode, call };
  if (typeof module !== "undefined" && module.exports) module.exports = api;
  if (typeof chrome !== "undefined" && chrome.runtime && chrome.runtime.onMessage) {
    chrome.runtime.onMessage.addListener((msg, sender, reply) => {
      if (!msg || msg.type !== "qxr_bridge") return false;
      call(msg).then(reply);
      return true;   // অ্যাসিঙ্ক্রোনাস উত্তর
    });
  }
})();
