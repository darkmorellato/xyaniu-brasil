/* Roda no mundo da página (MAIN): observa as respostas da busca do CSSBuy e repassa ao bridge. */
(function () {
  "use strict";
  if (window.__goofishBrCssbuyHook) return;
  window.__goofishBrCssbuyHook = true;

  function send(list) {
    try {
      if (Array.isArray(list) && list.length) {
        window.postMessage({ __goofishBrCssbuy: true, items: list }, "*");
      }
    } catch (_) {}
  }

  function handle(url, json) {
    try {
      if (!json || !json.data) return;
      if (url.indexOf("/api/v3/search/") < 0) return;
      var d = json.data;
      if (Array.isArray(d.searchTaskResultVOList) && d.searchTaskResultVOList.length) {
        send(d.searchTaskResultVOList);
      }
    } catch (_) {}
  }

  var origFetch = window.fetch;
  if (origFetch) {
    window.fetch = function () {
      var args = arguments;
      var url = "";
      try {
        url = typeof args[0] === "string" ? args[0] : (args[0] && args[0].url) || "";
      } catch (_) {}
      return origFetch.apply(this, args).then(function (res) {
        try {
          if (url.indexOf("/api/v3/search/") >= 0) {
            res.clone().json().then(function (j) { handle(url, j); }).catch(function () {});
          }
        } catch (_) {}
        return res;
      });
    };
  }

  var origOpen = XMLHttpRequest.prototype.open;
  var origSend = XMLHttpRequest.prototype.send;
  XMLHttpRequest.prototype.open = function (method, url) {
    try { this.__gfUrl = String(url || ""); } catch (_) {}
    return origOpen.apply(this, arguments);
  };
  XMLHttpRequest.prototype.send = function () {
    try {
      var xhr = this;
      if (xhr.__gfUrl && xhr.__gfUrl.indexOf("/api/v3/search/") >= 0) {
        xhr.addEventListener("load", function () {
          try {
            var j = JSON.parse(xhr.responseText);
            handle(xhr.__gfUrl, j);
          } catch (_) {}
        });
      }
    } catch (_) {}
    return origSend.apply(this, arguments);
  };
})();
