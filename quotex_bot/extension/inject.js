/*
 * পেজের ভেতরে (MAIN world) চলে: WebSocket-এ যা *আসে* শুধু সেটা পড়ে content.js-কে পাঠায়।
 * কিছু পাঠায় না, কিছু বদলায় না — আসল WebSocket হুবহু আগের মতো কাজ করে।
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

  const Hooked = new Proxy(Native, {
    construct(target, args) {
      const ws = Reflect.construct(target, args);
      try {
        const url = String(args[0] || "");
        if (/socket\.io/i.test(url)) ws.addEventListener("message", onMessage);
      } catch (e) { /* ignore */ }
      return ws;
    },
  });
  window.WebSocket = Hooked;
})();
