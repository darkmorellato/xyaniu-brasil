/* Goofish BR — service worker (shell offline + cache de imagens limitado) */
const CACHE = "goofish-br-v7";
const IMG_CACHE = "goofish-br-img-v1";
const CATALOG_CACHE = "goofish-br-catalog-v1";
const IMG_CACHE_MAX = 150;
const SHELL = ["/", "/index.html", "/styles.css", "/app.js", "/manifest.webmanifest", "/icon-192.png", "/icon-512.png"];

async function trimImgCache() {
  const c = await caches.open(IMG_CACHE);
  const keys = await c.keys();
  if (keys.length <= IMG_CACHE_MAX) return;
  const extra = keys.length - IMG_CACHE_MAX;
  for (let i = 0; i < extra; i++) await c.delete(keys[i]);
}

self.addEventListener("install", (event) => {
  event.waitUntil(caches.open(CACHE).then((c) => c.addAll(SHELL)).then(() => self.skipWaiting()));
});

self.addEventListener("activate", (event) => {
  event.waitUntil(
    caches
      .keys()
      .then((keys) => Promise.all(keys.filter((k) => k !== CACHE && k !== IMG_CACHE && k !== CATALOG_CACHE).map((k) => caches.delete(k))))
      .then(() => self.clients.claim())
  );
});

self.addEventListener("fetch", (event) => {
  const req = event.request;
  if (req.method !== "GET") return;
  const url = new URL(req.url);
  if (url.origin !== self.location.origin) return;

  // imagens: cache-first com limite de entradas
  if (url.pathname === "/api/img") {
    event.respondWith(
      caches.open(IMG_CACHE).then((c) =>
        c.match(req).then((hit) => {
          if (hit) return hit;
          return fetch(req)
            .then((res) => {
              if (res.ok) {
                const copy = res.clone();
                c.put(req, copy).then(() => trimImgCache()).catch(() => {});
              }
              return res;
            })
            .catch(() => hit || Response.error());
        })
      )
    );
    return;
  }

  // Catálogo local de vendedores: rede primeiro; se offline usa a última cópia em cache (PWA offline)
  if (url.pathname === "/api/catalog/sellers" || url.pathname === "/api/catalog/search") {
    event.respondWith(
      fetch(req)
        .then((res) => {
          if (res.ok) {
            const copy = res.clone();
            caches.open(CATALOG_CACHE).then((c) => c.put(req, copy)).catch(() => {});
          }
          return res;
        })
        .catch(() => caches.open(CATALOG_CACHE).then((c) => c.match(req)).then((hit) => hit || new Response(JSON.stringify({ error: "offline: catálogo local não está em cache ainda" }), { status: 503, headers: { "Content-Type": "application/json" } })))
    );
    return;
  }

  // API: rede primeiro; se offline, erro controlado
  if (url.pathname.startsWith("/api/")) return;

  // navegacao: rede primeiro com fallback para o shell em cache
  if (req.mode === "navigate") {
    event.respondWith(
      fetch(req)
        .then((res) => {
          const copy = res.clone();
          caches.open(CACHE).then((c) => c.put("/index.html", copy)).catch(() => {});
          return res;
        })
        .catch(() => caches.match("/index.html").then((hit) => hit || caches.match("/")))
    );
    return;
  }

  // estaticos: rede primeiro (sempre atualizado), fallback para cache se offline
  event.respondWith(
    fetch(req)
      .then((res) => {
        if (res.ok) {
          const copy = res.clone();
          caches.open(CACHE).then((c) => c.put(req, copy)).catch(() => {});
        }
        return res;
      })
      .catch(() => caches.match(req))
  );
});
