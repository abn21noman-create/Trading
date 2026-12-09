/*
 * পেজের ভেতরে (MAIN world) চলে: WebSocket-এ যা *আসে* সেটা পড়ে content.js-কে পাঠায়।
 * আসল WebSocket হুবহু আগের মতো কাজ করে।
 *
 * "সব মার্কেট স্ক্যান" চালু করলে শুধু একটা জিনিস পাঠাতে পারে: ক্যান্ডেল-ইতিহাসের অনুরোধ
 * (`42["history/load", {...}]`) — চার্টে অ্যাসেট বদলালে ওয়েবসাইট নিজেও ঠিক এটাই পাঠায়।
 * অন্য কোনো বার্তা (অর্ডার/ট্রেড ইত্যাদি) এই কোড দিয়ে পাঠানো *অসম্ভব* — নিচে whitelist দেখো।
 */
(function () {
  "use strict";
  if (window.__qxRecorderHooked) return;
  window.__qxRecorderHooked = true;

  const Native = window.WebSocket;
  const dec = new TextDecoder("utf-8");

  function forward(text) {
    if (typeof text === "string" && text.length && text.length < 5000000) {
      window.postMessage({ __qxr: 1, text: text }, window.location.origin);
    }
  }

  function onMessage(ev) {
    try {
      const d = ev.data;
      if (typeof d === "string") forward(d);
      else if (Object.prototype.toString.call(d) === "[object ArrayBuffer]" || ArrayBuffer.isView(d)) forward(dec.decode(d));
      else if (typeof Blob !== "undefined" && d instanceof Blob) d.text().then(forward, function () {});
    } catch (e) { /* কখনো পেজ ভাঙবে না */ }
  }

  let lastSocket = null;
  const OUT_OK = /^(history\/|instruments\/update|instruments\/unsubscribe|chart_notification\/get|depth\/(follow|unfollow)|candles\/)/;
  const Hooked = new Proxy(Native, {
    construct(target, args) {
      const ws = Reflect.construct(target, args);
      try {
        const url = String(args[0] || "");
        if (/socket\.io/i.test(url)) {
          ws.addEventListener("message", onMessage);
          lastSocket = ws;
          // ওয়েবসাইট নিজে কী চায় (শুধু চার্ট/ইতিহাস-সংক্রান্ত ইভেন্টের নাম+ডাটা) — ডিবাগের জন্য দেখা হয়, বদলানো হয় না
          const nativeSend = ws.send;
          ws.send = function (d) {
            try {
              if (typeof d === "string") {
                const m = d.match(/^42\["([\w\/\-]+)"/);
                if (m && OUT_OK.test(m[1])) window.postMessage({ __qxr_out: 1, text: d.slice(0, 300) }, window.location.origin);
              }
            } catch (e) { /* ignore */ }
            return nativeSend.apply(this, arguments);
          };
        }
      } catch (e) { /* ignore */ }
      return ws;
    },
  });
  window.WebSocket = Hooked;

  // শুধু ইতিহাস-অনুরোধ: 42["history/load",{"asset":"..","index":n,"time":n,"offset":n,"period":60}]
  const ALLOWED = /^42\["history\/load",\{"asset":"[A-Za-z0-9_#.\-]{2,24}","index":\d{1,13},"time":\d{1,13},"offset":\d{1,6},"period":60\}\]$/;
  window.addEventListener("message", function (ev) {
    try {
      if (ev.source !== window || !ev.data || ev.data.__qxr_cmd !== 1) return;
      const text = String(ev.data.text || "");
      if (!ALLOWED.test(text)) return;                        // অন্য কিছু কখনো পাঠানো হবে না
      if (lastSocket && lastSocket.readyState === 1) Native.prototype.send.call(lastSocket, text);
    } catch (e) { /* ignore */ }
  });
})();
