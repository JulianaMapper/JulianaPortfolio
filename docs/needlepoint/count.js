// Counts page visits. No cookies, no ids. Open any page with ?count=off once and this browser is never counted (?count=on undoes it).
(() => {
  const API = "https://needlepoint-site-api.tabulaespatial.workers.dev/visit", q = new URLSearchParams(location.search);
  let off = false;
  try {
    if (q.get("count") === "off") { localStorage.setItem("np-count", "off"); document.body.insertAdjacentHTML("afterbegin", '<p role="status" style="position:fixed;bottom:12px;left:12px;z-index:200;margin:0;padding:12px 18px;border-radius:12px;background:#212C56;color:#fff;font:600 16px sans-serif">Your visits on this browser won’t be counted.</p>'); }
    if (q.get("count") === "on") localStorage.removeItem("np-count");
    off = localStorage.getItem("np-count") === "off";
  } catch {}
  const nav = performance.getEntriesByType("navigation")[0];
  if (off || navigator.webdriver || (nav && nav.type !== "navigate")) return;      // skip robots, reloads and the back button
  let host = "";
  try { host = document.referrer ? new URL(document.referrer).hostname : ""; } catch {}
  const inside = host === location.hostname && new URL(document.referrer).pathname.startsWith("/needlepoint");
  const page = location.pathname.replace(/^\/needlepoint\/?/, "").replace(/(index\.html)?$/, "").replace(/\/$/, "") || "home";
  const send = () => navigator.sendBeacon(API, JSON.stringify({ page, source: inside ? "" : q.get("from") || host, entry: !inside, phone: matchMedia("(pointer: coarse) and (max-width: 640px)").matches }));
  document.prerendering ? document.addEventListener("prerenderingchange", send, { once: true }) : send();
})();
