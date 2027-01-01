/* Roda isolado: recebe os itens do inject.js, envia ao background e ajuda a abrir a aba 闲鱼. */
(function () {
  "use strict";
  window.addEventListener("message", function (e) {
    if (e.source !== window || !e.data || e.data.__goofishBrCssbuy !== true) return;
    try {
      chrome.runtime.sendMessage({ type: "cssbuy_items", itens: e.data.items, href: location.href });
    } catch (_) {}
  });

  try { chrome.runtime.sendMessage({ type: "cssbuy_ping", href: location.href }); } catch (_) {}

  var clicked = false;
  var attempts = 0;
  function closeAds() {
    try {
      document.querySelectorAll(".el-dialog__headerbtn").forEach(function (b) {
        if (b.offsetParent !== null) b.click();
      });
    } catch (_) {}
  }
  function clickXianyu() {
    try {
      var tabs = Array.prototype.slice.call(document.querySelectorAll(".el-tabs__item"));
      var tab = tabs.find(function (t) { return (t.textContent || "").indexOf("闲鱼") >= 0; });
      if (tab) { tab.click(); return true; }
      var els = Array.prototype.slice.call(document.querySelectorAll("span,div"));
      var el = els.find(function (x) { return x.children.length === 0 && (x.textContent || "").trim() === "闲鱼"; });
      if (el) { el.click(); return true; }
    } catch (_) {}
    return false;
  }
  var timer = setInterval(function () {
    attempts++;
    if (!clicked) {
      // antes de clicar na aba 闲鱼, fecha apenas os popups de propaganda iniciais
      if (attempts <= 10) closeAds();
      clicked = clickXianyu();
    }
    if (clicked || attempts > 40) clearInterval(timer);
  }, 600);
})();
