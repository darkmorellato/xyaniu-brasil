/* Service worker: envia os itens capturados para o Goofish BR local. */
const INGEST_URL = "http://127.0.0.1:8787/api/cssbuy/ingest";

chrome.runtime.onMessage.addListener(function (msg, sender, sendResponse) {
  if (!msg) return;
  if (msg.type === "cssbuy_ping") {
    fetch(INGEST_URL, {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify({ ping: true, href: msg.href || "" }),
    }).catch(function () {});
    return;
  }
  if (msg.type !== "cssbuy_items" || !Array.isArray(msg.itens)) return;
  fetch(INGEST_URL, {
    method: "POST",
    headers: { "Content-Type": "application/json" },
    body: JSON.stringify({ itens: msg.itens, href: msg.href || "" }),
  })
    .then(function (r) { return r.json().catch(function () { return {}; }); })
    .then(function (j) { sendResponse({ ok: true, resposta: j }); })
    .catch(function (e) { sendResponse({ ok: false, error: String(e) }); });
  return true;
});
