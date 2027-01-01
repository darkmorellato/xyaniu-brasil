/* Goofish BR — frontend */
(() => {
  "use strict";

  const $ = (sel, root = document) => root.querySelector(sel);
  const $$ = (sel, root = document) => [...root.querySelectorAll(sel)];

  const LIST_KEY = "goofish_br_list_v2";
  const OLD_HISTORY_KEY = "goofish_br_history_v1";
  const RECENT_KEY = "goofish_br_recent_v1";
  const CALC_KEY = "goofish_br_calc_v1";
  const PREF_KEY = "goofish_br_copy_v1";
  const PAGE_KEY = "goofish_br_page_size_v1";
  const TR_PREF_KEY = "goofish_br_auto_translate_v1";
  const TR_CACHE_KEY = "goofish_br_tr_cache_v1";
  const VARIANT_KEY = "goofish_br_variants_v1";
  const COMPARE_KEY = "goofish_br_compare_v1";
  const HIST_KEY = "goofish_br_price_hist_v1";
  const WATCH_CFG_KEY = "goofish_br_watch_cfg_v1";
  const SEEN_KEY = "goofish_br_alert_seen_v1";
  const PAGE_SIZES = [12, 24, 36, 48, 60];

  const HOT = ["iPhone 15", "iPad", "MacBook Air", "索尼相机", "Switch OLED", "RTX 3060", "daigou"];
  const CATEGORIES = [
    ["📱", [["Celulares", "手机"], ["Tablets", "平板电脑"]]],
    ["💻", [["Notebooks", "笔记本电脑"], ["Placas", "显卡"]]],
    ["📷", [["Câmeras", "相机"], ["Lentes", "镜头"]]],
    ["🎮", [["Games", "游戏机"], ["Controles", "手柄"]]],
    ["🎧", [["Fones", "耳机"], ["Caixas", "音箱"]]],
    ["⌚", [["Relógios", "手表"], ["Smartwatch", "智能手表"]]],
    ["👟", [["Tênis", "运动鞋"], ["Mochilas", "双肩包"]]],
    ["🧸", [["Colecionáveis", "手办"], ["LEGO", "乐高"]]],
    ["🎸", [["Instrumentos", "乐器"], ["Drones", "无人机"]]],
    ["🔧", [["Ferramentas", "工具"], ["Peças", "配件"]]],
    ["🛍", [["Daigou 代购", "daigou"], ["Hong Kong 代购", "香港 代购"], ["Macau 代购", "澳门 代购"], ["EUA 代购", "美国 代购"]]],
  ];
  const TABS = [
    { id: "feed", label: "♥ Pra você" },
    { id: "cel", label: "Celulares Global", q: "手机", global: true },
    { id: "note", label: "Notebooks", q: "笔记本电脑" },
    { id: "cam", label: "Câmeras", q: "相机" },
    { id: "game", label: "Games", q: "游戏机" },
    { id: "fone", label: "Fones", q: "蓝牙耳机" },
    { id: "watch", label: "Relógios", q: "手表" },
    { id: "daigou", label: "🛍 Daigou", q: "daigou" },
  ];
  const QUESTIONS = [
    ["请问商品还在吗？", "Ainda está disponível?"],
    ["请实拍开机和外观的照片或视频。", "Peça fotos/vídeo reais do aparelho ligado"],
    ["有没有拆修、换屏或进水？", "Já foi aberto, trocou tela ou pegou água?"],
    ["是否有ID锁、监管锁或卡贴？请确认无锁。", "Tem trava de conta, MDM ou de operadora?"],
    ["请确认具体型号和版本（国行/港版/国际版）。", "Qual o modelo e a versão exatos?"],
    ["电池健康度是多少？", "Qual a saúde da bateria?"],
    ["配件和包装盒齐全吗？", "Vem com caixa e acessórios?"],
    ["价格是实价吗？不是定金吧？", "O preço é o real, e não um sinal?"],
    ["是海外直邮还是国内现货？大概多久能发货？", "É envio do exterior ou estoque na China? Qual o prazo?"],
  ];
  const DEFAULT_FILTERS = () => ({
    sort: "relevance", published: 0, min: "", max: "", cond: "", global: false,
    quick: [], ocultar_iscas: true, sem_alertas: false, similares: false, so_daigou: false, capacidade: "",
    usar_original: false,
  });

  const sellerState = {
    sellers: [],
    meta: { vendedores: 0, itens: 0 },
    currentId: "",
    current: null, // { seller, itens, page, has_more, groups, grupo, grupo_nome, catalogo, total }
    loadingSeller: false,
    catalog: { items: [], page: 1, total: 0, hasMore: false, q: "", seller: "", min: "", max: "", sort: "relevance", loading: false, shown: false },
    pendingSeller: "",
  };

  const state = {
    view: "home",
    tab: "feed",
    query: "",
    filters: DEFAULT_FILTERS(),
    items: [],
    page: 1,
    hasMore: false,
    req: 0,
    cnyBrl: null,
    usdBrl: null,
    logged: false,
    terms: [],
    pageSize: 24,
    autoTranslate: true,
    ai: null,
    aiLoading: false,
  };
  const pool = new Map();
  let modalItemId = null;
  let selectedVariant = null;
  let compareIds = [];
  let compareCurrent = [];
  let medianPrice = 0;
  let pendingVariant = null;
  let trustedOnly = false;
  let sellerCheckSeq = 0;
  let medianas = { geral: 0, novos: 0, usados: 0 };
  let brPrice = 0;
  const BR_PRICE_KEY = "goofish_br_ref_price_v1";

  const els = {
    q: $("#q"), suggest: $("#suggest"), hot: $("#hot-words"), home: $("#home"),
    tabs: $("#tabs"), filters: $("#filters"), title: $("#result-title"), meta: $("#result-meta"),
    status: $("#status"), grid: $("#grid"), more: $("#load-more"), modal: $("#modal"),
    body: $("#modal-body"), toast: $("#toast"), notice: $("#notice"),
    min: $("#min"), max: $("#max"), count: $("#list-count"), rateNote: $("#rate-note"),
    pageSize: $("#page-size"), autoTranslate: $("#auto-translate"), pagination: $("#pagination"),
    feedsPanel: $("#feeds-panel"), sellersView: $("#sellers-view"), sellersCount: $("#sellers-count"),
    aiBox: $("#ai-box"),
  };

  /* ---------- utilitarios ---------- */
  const esc = (s) =>
    String(s ?? "").replace(/[&<>"']/g, (c) => ({ "&": "&amp;", "<": "&lt;", ">": "&gt;", '"': "&quot;", "'": "&#39;" }[c]));
  const httpsUrl = (u) => String(u || "").replace(/^http:\/\//i, "https://");
  // Imagens passam pelo proxy local (mesma origem), com miniatura redimensionada pelo CDN:
  // resolve bloqueio de img.alicdn.com no navegador e reduz muito o tamanho baixado.
  const imgUrl = (u, w = 480) => (u ? `/api/img?u=${encodeURIComponent(httpsUrl(u))}&w=${w}` : "");
  const cssbuyUrl = (id) => `https://www.cssbuy.com/item-xianyu-${encodeURIComponent(id)}.html`;
  const goofishUrl = (id) => `https://www.goofish.com/item?id=${encodeURIComponent(id)}`;
  const num = (v) => {
    const n = parseFloat(String(v ?? "").replace(",", "."));
    return Number.isFinite(n) && n > 0 ? n : 0;
  };
  const brl = (v) => Number(v || 0).toLocaleString("pt-BR", { style: "currency", currency: "BRL" });
  const cny = (v) => Number(v || 0).toLocaleString("pt-BR", { maximumFractionDigits: 2 });
  const toBrl = (priceCny) => (state.cnyBrl ? brl(priceCny * state.cnyBrl) : "");
  function normCap(s) {
    return String(s || "").toUpperCase().replace(/\s+/g, "").replace("TB", "T").replace("GB", "G");
  }
  function capsDoRotulo(rotulo) {
    const out = [];
    for (const m of String(rotulo || "").matchAll(/\d+\s*(?:TB|GB|T|G)/gi)) out.push(normCap(m[0]));
    for (const p of String(rotulo || "").split("+")) if (/\d/.test(p)) out.push(normCap(p));
    return out;
  }
  function precoDaCapacidade(it, cap) {
    if (!cap) return null;
    const alvo = normCap(cap);
    for (const v of it.versoes || []) {
      if (capsDoRotulo(v.rotulo).includes(alvo) && v.preco != null) return Number(v.preco);
    }
    return null;
  }
  function precoExibicao(it) {
    const pv = precoDaCapacidade(it, state.filters.capacidade);
    return pv != null ? pv : Number(it.preco_cny || 0);
  }
  const cleanTitle = (t) =>
    String(t || "").replace(/^#+[^#]{0,24}?#+\s*/g, "").replace(/^#+\s*/g, "").replace(/\s+/g, " ").trim();

  function load(key, fallback) {
    try {
      const v = JSON.parse(localStorage.getItem(key));
      return v ?? fallback;
    } catch {
      return fallback;
    }
  }
  function save(key, value) {
    try {
      localStorage.setItem(key, JSON.stringify(value));
    } catch {}
  }

  let toastTimer = null;
  function toast(msg) {
    els.toast.textContent = msg;
    els.toast.classList.add("show");
    clearTimeout(toastTimer);
    toastTimer = setTimeout(() => els.toast.classList.remove("show"), 2400);
  }

  async function copyText(text, okMsg) {
    try {
      if (navigator.clipboard && window.isSecureContext) {
        await navigator.clipboard.writeText(text);
      } else {
        const ta = document.createElement("textarea");
        ta.value = text;
        ta.style.cssText = "position:fixed;opacity:0";
        document.body.appendChild(ta);
        ta.select();
        const ok = document.execCommand("copy");
        ta.remove();
        if (!ok) throw new Error("copy");
      }
      toast(okMsg || "Copiado!");
    } catch {
      window.prompt("Copie manualmente:", text);
    }
  }

  const copyFormat = () => load(PREF_KEY, "cssbuy");
  function textFor(id, format = copyFormat()) {
    if (format === "goofish") return goofishUrl(id);
    if (format === "id") return String(id);
    return cssbuyUrl(id);
  }
  const FORMAT_NAME = { cssbuy: "Link do CSSBuy", goofish: "Link do Goofish", id: "Código" };
  function copyItem(id, format = copyFormat()) {
    copyText(textFor(id, format), `${FORMAT_NAME[format]} copiado!`);
  }

  async function api(path, params) {
    const qs = params ? "?" + new URLSearchParams(params).toString() : "";
    const res = await fetch(path + qs);
    let data = null;
    try {
      data = await res.json();
    } catch {
      throw new Error(`Resposta inválida do servidor (HTTP ${res.status})`);
    }
    if (!res.ok || data.error) throw new Error(data.error || `HTTP ${res.status}`);
    return data;
  }

  /* ---------- Tradução automática ZH -> PT (com cache) ---------- */
  let trCache = null;
  function hashStr(s) {
    let h = 2166136261;
    for (let i = 0; i < s.length; i++) {
      h ^= s.charCodeAt(i);
      h = Math.imul(h, 16777619);
    }
    return (h >>> 0).toString(36);
  }
  function trStore() {
    if (!trCache) trCache = load(TR_CACHE_KEY, {});
    if (!trCache || typeof trCache !== "object") trCache = {};
    return trCache;
  }
  function trSaveStore() {
    const c = trStore();
    const keys = Object.keys(c);
    if (keys.length > 700) for (const k of keys.slice(0, keys.length - 700)) delete c[k];
    save(TR_CACHE_KEY, c);
  }
  const trKey = (text, de, para) => `${de}>${para}:${hashStr(text)}`;
  function trGet(text, de = "zh-CN", para = "pt") {
    return trStore()[trKey(text, de, para)] || null;
  }
  function trSet(text, value, de = "zh-CN", para = "pt", persist = true) {
    if (!value) return;
    trStore()[trKey(text, de, para)] = value;
    if (persist) trSaveStore();
  }

  async function translateBatch(texts, de = "zh-CN", para = "pt") {
    const list = (texts || []).map((t) => String(t ?? ""));
    if (!list.length) return [];
    const out = new Array(list.length).fill("");
    const missing = [];
    list.forEach((t, i) => {
      if (!t.trim()) {
        out[i] = t;
        return;
      }
      const hit = trGet(t, de, para);
      if (hit) out[i] = hit;
      else missing.push({ i, t });
    });
    const chunks = [];
    for (let i = 0; i < missing.length; i += 20) chunks.push(missing.slice(i, i + 20));
    if (chunks.length) {
      // busca os lotes em paralelo para nao somar o tempo de cada um
      const respostas = await Promise.all(
        chunks.map(async (chunk) => {
          try {
            const res = await fetch("/api/translate", {
              method: "POST",
              headers: { "Content-Type": "application/json" },
              body: JSON.stringify({ textos: chunk.map((x) => x.t), de, para }),
            });
            const data = await res.json().catch(() => null);
            return { chunk, data, ok: res.ok && data && !data.error };
          } catch {
            return { chunk, data: null, ok: false };
          }
        })
      );
      let dirty = false;
      for (const { chunk, data, ok } of respostas) {
        if (!ok) continue;
        (data.traducoes || []).forEach((tr, j) => {
          const m = chunk[j];
          if (!m) return;
          out[m.i] = tr || m.t;
          if (tr && tr !== m.t) {
            trSet(m.t, tr, de, para, false);
            dirty = true;
          }
        });
      }
      if (dirty) trSaveStore();
    }
    return out;
  }

  function applyCardTranslation(card, el, it, tr) {
    if (!el.dataset.orig) el.dataset.orig = el.innerHTML;
    delete el.dataset.trPending;
    el.classList.add("translated");
    el.title = cleanTitle(it.titulo);
    el.innerHTML = esc(tr);
    card.dataset.translated = "1";
  }

  async function translateCards(root = document) {
    if (!state.autoTranslate) return;
    const cards = $$(".card[data-id]", root);
    const need = [];
    for (const card of cards) {
      const id = card.dataset.id;
      const it = pool.get(id);
      const el = $(".card-title", card);
      if (!it || !el) continue;
      if (card.dataset.translated === "1" && el.dataset.orig) continue;
      const text = cleanTitle(it.titulo);
      if (!text) continue;
      const hit = trGet(text);
      if (hit) {
        applyCardTranslation(card, el, it, hit);
        continue;
      }
      if (el.dataset.trPending) continue;
      el.dataset.trPending = "1";
      need.push({ card, el, it, text });
    }
    if (!need.length) return;
    const uniq = [...new Set(need.map((x) => x.text))];
    try {
      const translated = await translateBatch(uniq);
      const map = new Map(uniq.map((t, i) => [t, translated[i]]));
      for (const item of need) {
        const tr = map.get(item.text);
        if (tr && tr !== item.text) applyCardTranslation(item.card, item.el, item.it, tr);
        else delete item.el.dataset.trPending;
      }
    } catch {
      for (const item of need) delete item.el.dataset.trPending;
    }
  }

  function restoreCardTranslations(root = document) {
    $$(".card-title.translated", root).forEach((el) => {
      if (el.dataset.orig) el.innerHTML = el.dataset.orig;
      delete el.dataset.orig;
      delete el.dataset.trPending;
      el.classList.remove("translated");
      el.removeAttribute("title");
      const card = el.closest(".card");
      if (card) delete card.dataset.translated;
    });
  }

  /* ---------- minha lista ---------- */
  function getList() {
    let list = load(LIST_KEY, null);
    if (!Array.isArray(list)) {
      list = load(OLD_HISTORY_KEY, []); // itens copiados da versao anterior
      if (!Array.isArray(list)) list = [];
    }
    return list;
  }
  const inList = (id) => getList().some((x) => x.id === id);
  function setList(list) {
    save(LIST_KEY, list.slice(0, 200));
    renderCount();
    syncWatchlistSoon();
  }
  function toggleList(it) {
    const list = getList();
    const has = list.some((x) => x.id === it.id);
    if (has) setList(list.filter((x) => x.id !== it.id));
    else {
      const { id, titulo, descricao, preco_cny, imagem, loja, condicao, alertas, destaques, frete_gratis, daigou, daigou_origem, versoes } = it;
      setList([{ id, titulo, descricao, preco_cny, imagem, loja, condicao, alertas, destaques, frete_gratis, daigou, daigou_origem, versoes }, ...list]);
    }
    $$(`[data-act="save"][data-id="${CSS.escape(it.id)}"]`).forEach((b) => {
      b.classList.toggle("on", !has);
      if (b.dataset.text) b.textContent = !has ? "♥ Salvo" : "♡ Salvar";
      else b.textContent = !has ? "♥" : "♡";
    });
    toast(has ? "Removido da lista" : "Salvo na sua lista");
  }
  function renderCount() {
    const n = getList().length;
    els.count.hidden = !n;
    els.count.textContent = n > 99 ? "99+" : String(n);
  }
  const findItem = (id) => pool.get(id) || getList().find((x) => x.id === id) || null;

  /* ---------- cards ---------- */
  function highlight(text) {
    const safe = esc(text);
    const terms = state.view === "search" ? state.terms.filter((t) => String(t).length >= 2) : [];
    if (!terms.length) return safe;
    const re = new RegExp(
      "(" + terms.sort((a, b) => b.length - a.length).map((t) => esc(t).replace(/[.*+?^${}()|[\]\\]/g, "\\$&")).join("|") + ")(?![^&;]{0,6};)",
      "gi"
    );
    return safe.replace(re, "<mark>$1</mark>");
  }

  const condLabel = (c) => {
    if (!c) return "";
    const m = String(c).match(/^(\d+)\s*新$/);
    return m ? `${m[1]}% novo` : c;
  };

  function tagsHtml(it, limit = 5) {
    const tags = [];
    for (const a of it.alertas || []) tags.push(`<span class="tag tag-${esc(a.nivel)}">⚠ ${esc(a.texto)}</span>`);
    if (it.sub_condicao === "lacrado") tags.push(`<span class="tag tag-lacrado">🔒 Lacrado</span>`);
    else if (it.condicao) tags.push(`<span class="tag tag-good">${esc(condLabel(it.condicao))}</span>`);
    for (const sp of it.specs || []) tags.push(`<span class="tag tag-spec">${esc(sp)}</span>`);
    for (const v of it.versoes || []) {
      if (tags.length >= limit - 1) break;
      const mesmoBase = it.preco_cny && v.preco != null && Math.abs(Number(v.preco) - Number(it.preco_cny)) < 0.01;
      if (mesmoBase) continue;
      tags.push(`<span class="tag tag-ver">${esc(v.rotulo)}${v.preco != null ? ` ¥${cny(v.preco)}` : ""}</span>`);
    }
    if (it.daigou) tags.push(`<span class="tag tag-daigou">🛍 Daigou${it.daigou_origem ? " · " + esc(it.daigou_origem) : ""}</span>`);
    for (const d of it.destaques || []) {
      if (d === "Lacrado" && it.sub_condicao === "lacrado") continue;
      tags.push(`<span class="tag">${esc(d)}</span>`);
    }
    return tags.slice(0, limit).join("");
  }

  function mediaHtml(it) {
    return it.imagem
      ? `<img src="${esc(imgUrl(it.imagem, 480))}" alt="" loading="lazy" decoding="async" />`
      : `<div class="ph">🐟</div>`;
  }

  function trustSummary(it) {
    const info = it && it.vendedor_info;
    if (!info || typeof info !== "object") return null;
    const cf = info.confiabilidade || null;
    return { info, cf };
  }

  function sellerTrustPillHtml(it) {
    const ts = trustSummary(it);
    if (!ts || !ts.cf || ts.cf.score == null) return "";
    const { info, cf } = ts;
    const bits = [`${cf.score}`];
    if (info.vendidos != null) bits.push(`${info.vendidos} vend.`);
    if (info.avaliacao_pct != null) bits.push(`${info.avaliacao_pct}%+`);
    if (info.av_ruins) bits.push(`${info.av_ruins} ruim`);
    const tip = [cf.rotulo + ` (${cf.score}/100)`, ...(cf.motivos || [])].join(" · ");
    return `<span class="trust-pill trust-${esc(cf.nivel || "desconhecido")}" title="${esc(tip)}">🛡 ${esc(bits.join(" · "))}</span>`;
  }

  function sellerTrustBoxHtml(it) {
    const ts = trustSummary(it);
    if (!ts || !ts.info || !Object.keys(ts.info).length) return "";
    const { info, cf } = ts;
    const nivel = (cf && cf.nivel) || "desconhecido";
    const score = cf && cf.score != null ? cf.score : null;
    const rotulo = (cf && cf.rotulo) || "Pouco histórico";
    const stats = [];
    if (info.vendidos != null) stats.push(`<b>${esc(info.vendidos)}</b> vendidos`);
    if (info.total_itens != null) stats.push(`<b>${esc(info.total_itens)}</b> anúncios`);
    if (info.avaliacao_pct != null) {
      const det = info.av_boas != null || info.av_ruins != null ? ` (${info.av_boas ?? 0} boas, ${info.av_ruins ?? 0} ruins)` : "";
      stats.push(`<b>${esc(info.avaliacao_pct)}%</b> positivo${esc(det)}`);
    }
    if (info.dias_conta != null) {
      stats.push(info.dias_conta >= 365 ? `<b>${(info.dias_conta / 365).toFixed(1).replace(".", ",")}</b> anos` : `<b>${esc(info.dias_conta)}</b> dias`);
    }
    if (info.resposta) stats.push(`resp. 24h: <b>${esc(info.resposta)}%</b>${info.tempo_resposta ? ` (~${esc(info.tempo_resposta)})` : ""}`);
    if (info.ultima_visita) stats.push(esc(info.ultima_visita));
    if (info.zhima_nivel) stats.push(esc(info.zhima_nivel));
    if (info.nivel_vendedor) stats.push(`nível ${esc(info.nivel_vendedor)}`);
    const chips = [];
    if (info.identidade_verificada) chips.push(`<span class="tag tag-good">✓ Identidade verificada</span>`);
    if (info.zhima_auth) chips.push(`<span class="tag tag-good">Zhima verificado</span>`);
    if (info.loja_pro) chips.push(`<span class="tag tag-good">Loja Pro</span>`);
    for (const t of info.tags || []) {
      if (!t.includes("实人认证")) chips.push(`<span class="tag tag-good">${esc(t)}</span>`);
    }
    const motivos = cf && Array.isArray(cf.motivos) && cf.motivos.length
      ? `<ul class="seller-trust-reasons">${cf.motivos.map((m) => `<li>${esc(m)}</li>`).join("")}</ul>`
      : "";
    return `<div class="seller-trust-box">
      <div class="seller-trust-head">
        <b>🛡 Reputação do vendedor</b>
        <span class="trust-pill trust-${esc(nivel)}">${esc(rotulo)}${score != null ? ` · ${score}/100` : ""}</span>
      </div>
      ${score != null ? `<div class="trust-bar trust-bar-${esc(nivel)}"><i style="width:${score}%"></i></div>` : ""}
      ${stats.length ? `<div class="seller-trust-stats">${stats.map((s) => `<span>${s}</span>`).join("")}</div>` : ""}
      ${chips.length ? `<div class="tags">${chips.join("")}</div>` : ""}
      ${motivos}
      ${info.assinatura || info.resumo ? `<p class="hint">${esc(info.assinatura || info.resumo)}</p>` : ""}
    </div>`;
  }

  function applyTrustedFilter() {
    $$("#grid .card").forEach((card) => {
      if (!trustedOnly) {
        card.classList.remove("seller-hidden");
        return;
      }
      const it = pool.get(String(card.dataset.id));
      const score = it && it.vendedor_info && it.vendedor_info.confiabilidade ? it.vendedor_info.confiabilidade.score : null;
      // se ainda nao checou o vendedor, mantem visivel ate carregar
      card.classList.toggle("seller-hidden", score != null && score < 60);
    });
  }

  function updateCardSellerUI(id) {
    const it = pool.get(String(id));
    if (!it) return;
    $$(`.card[data-id="${CSS.escape(String(id))}"]`).forEach((card) => {
      const slot = $(".seller-meta-row", card);
      if (slot) slot.innerHTML = sellerTrustPillHtml(it);
      const nameEl = $(".seller .name", card);
      if (nameEl && it.loja) nameEl.textContent = it.loja + (it.cidade ? " · " + it.cidade : "");
    });
    applyTrustedFilter();
  }

  async function checkSellersBatch(ids, opts = {}) {
    const clean = [...new Set((ids || []).map((x) => String(x || "")).filter(Boolean))];
    const missing = clean.filter((id) => {
      const it = pool.get(id);
      return !(it && it.vendedor_info && it.vendedor_info.confiabilidade);
    });
    if (!missing.length) {
      if (opts.manual) toast("Todos os vendedores desta página já foram verificados.");
      return;
    }
    const seq = opts.seq != null ? opts.seq : ++sellerCheckSeq;
    const btn = $("#check-sellers-btn");
    if (btn && opts.manual) {
      btn.disabled = true;
      btn.textContent = `🛡 Verificando (${missing.length})…`;
    }
    let okCount = 0;
    try {
      for (let i = 0; i < missing.length; i += 12) {
        if (seq !== sellerCheckSeq) return;
        const slice = missing.slice(i, i + 12);
        const resp = await fetch("/api/sellers", {
          method: "POST",
          headers: { "Content-Type": "application/json" },
          body: JSON.stringify({ ids: slice }),
        });
        if (!resp.ok) break;
        const data = await resp.json();
        if (seq !== sellerCheckSeq) return;
        for (const [oid, sdata] of Object.entries(data.vendedores || {})) {
          const cur = pool.get(String(oid)) || { id: String(oid) };
          const merged = { ...cur };
          for (const [k, v] of Object.entries(sdata || {})) {
            if (v !== "" && v != null && !(typeof v === "object" && !Object.keys(v).length)) merged[k] = v;
          }
          pool.set(String(oid), merged);
          updateCardSellerUI(oid);
          okCount++;
        }
      }
      if (opts.manual) toast(okCount ? `${okCount} vendedor(es) verificado(s)!` : "Não foi possível obter reputação agora (limite do Goofish).");
      refreshBuyScores();
    } catch {
      if (opts.manual) toast("Erro ao verificar vendedores.");
    } finally {
      if (btn && opts.manual) {
        btn.disabled = false;
        btn.textContent = "🛡 Checar vendedores";
      }
    }
  }

  function estLandedBrl(it, preco) {
    if (!state.cnyBrl || !preco || preco <= 0) return null;
    const d = calcDefaults();
    return landedCost({ price: preco, china: it.frete_gratis ? 0 : d.china, taxa: d.taxa, intl: d.intl, spread: d.spread, icms: d.icms, regime: d.regime }, state.cnyBrl);
  }

  function calcMedianas(items) {
    const med = (arr) => {
      const s = arr.filter((v) => v > 1).sort((a, b) => a - b);
      if (s.length < 2) return 0;
      const m = Math.floor(s.length / 2);
      return s.length % 2 ? s[m] : (s[m - 1] + s[m]) / 2;
    };
    const geral = [], novos = [], usados = [];
    for (const it of items || []) {
      const al = it.alertas || [];
      if (al.some((a) => a.nivel === "nao_venda" || a.id === "sinal" || a.id === "isca")) continue;
      const p = precoExibicao(it);
      if (p <= 1) continue;
      geral.push(p);
      const sub = it.sub_condicao || "";
      const nota = it.nota_condicao;
      if (sub === "lacrado" || sub === "novo" || (nota != null && nota >= 100)) novos.push(p);
      else if (sub === "usado" || (nota != null && nota < 100)) usados.push(p);
    }
    return { geral: med(geral), novos: med(novos), usados: med(usados) };
  }

  function scoreCompra(it, precoOverride = null, useMedian = true) {
    const preco = precoOverride != null ? Number(precoOverride) : precoExibicao(it);
    const al = it.alertas || [];
    const ds = new Set(it.destaques || []);
    const sub = it.sub_condicao || "";
    const nota = it.nota_condicao;
    if (al.some((a) => a.nivel === "nao_venda")) {
      return { score: 8, nivel: "cuidado", rotulo: "Evitar / isca", delta_pct: null, motivos: ["⚠ Não parece venda direta"] };
    }
    let score = 50;
    const motivos = [];
    let delta = null;
    const medRef = useMedian
      ? (it._medianaLocal || ((sub === "lacrado" || sub === "novo" || (nota != null && nota >= 100))
        ? (medianas.novos || medianas.geral)
        : (sub === "usado" || (nota != null && nota < 100))
          ? (medianas.usados || medianas.geral)
          : medianas.geral))
      : 0;
    if (medRef > 0 && preco > 1) {
      const ratio = preco / medRef;
      delta = Math.round((ratio - 1) * 100);
      if (ratio < 0.5) { score -= 25; motivos.push(`⚠ Preço suspeito (${delta}% vs mediana)`); }
      else if (ratio <= 0.75) { score += 18; motivos.push(`Ótimo preço (${delta}% vs mediana)`); }
      else if (ratio <= 0.9) { score += 12; motivos.push(`Bom preço (${delta}% vs mediana)`); }
      else if (ratio <= 1.05) score += 4;
      else if (ratio <= 1.2) score -= 6;
      else { score -= 15; motivos.push(`Acima da mediana (+${delta}%)`); }
    }
    const vscore = it.vendedor_info && it.vendedor_info.confiabilidade ? it.vendedor_info.confiabilidade.score : null;
    if (vscore != null) {
      if (vscore >= 90) { score += 18; motivos.push(`Vendedor excelente (${vscore}/100)`); }
      else if (vscore >= 80) { score += 13; motivos.push(`Vendedor confiável (${vscore}/100)`); }
      else if (vscore >= 60) score += 6;
      else if (vscore >= 40) { score -= 10; motivos.push(`⚠ Vendedor requer atenção (${vscore}/100)`); }
      else { score -= 22; motivos.push(`⚠ Vendedor de risco (${vscore}/100)`); }
    }
    if (sub === "lacrado" || ds.has("Lacrado")) { score += 12; motivos.push("Lacrado de fábrica"); }
    else if (sub === "novo") { score += 6; motivos.push("Anunciado como novo"); }
    else if (sub === "aberto_sem_uso") { score += 2; motivos.push("Aberto sem uso"); }
    else if (sub === "troca_garantia") { score -= 4; motivos.push("⚠ Troca de garantia (官换)"); }
    if (ds.has("Com nota")) { score += 5; motivos.push("Com nota fiscal"); }
    if (ds.has("Na garantia")) { score += 5; motivos.push("Na garantia"); }
    if (ds.has("Sem reparos")) score += 3;
    if (it.frete_gratis) score += 3;
    const ids = new Set(al.map((a) => a.id));
    if (al.some((a) => a.nivel === "grave")) { score -= 35; motivos.push("⚠ Alerta grave no anúncio"); }
    if (ids.has("sinal")) { score -= 28; motivos.push("⚠ Preço pode ser só sinal (定金)"); }
    if (ids.has("recondicionado")) { score -= 18; motivos.push("⚠ Recondicionado / 官翻"); }
    if (ids.has("mostruario")) { score -= 16; motivos.push("⚠ Mostruário"); }
    if (ids.has("barato") && (delta == null || delta > -50)) { score -= 20; motivos.push("⚠ Muito abaixo da média"); }
    if (ids.has("reparo") || ids.has("tela") || ids.has("expandido")) score -= 12;
    if (it._flood) { score -= 10; motivos.push("⚠ Vendedor com muitos anúncios parecidos nesta busca"); }
    score = Math.max(0, Math.min(100, Math.round(score)));
    const [nivel, rotulo] = score >= 80 ? ["otima", "Ótima compra"] : score >= 65 ? ["boa", "Boa opção"] : score >= 45 ? ["avaliar", "Avaliar"] : ["cuidado", "Cuidado"];
    return { score, nivel, rotulo, delta_pct: delta, motivos: motivos.slice(0, 6) };
  }

  function finalScore(it) {
    const c = it.compra || scoreCompra(it);
    const base = c.score ?? 0;
    if (!it.ia) return Math.round(base);
    let s = base * 0.6 + Number(it.ia.relevancia || 0) * 0.4;
    if (it.ia.produto_principal === false) s -= 35;
    if (it.ia.risco === "alto") s -= 15;
    else if (it.ia.risco === "medio") s -= 5;
    return Math.max(0, Math.min(100, Math.round(s)));
  }

  function capKeyOf(it) {
    const m = String(it.titulo || "").match(/(?:^|[^\d])(\d{2,4})\s*(tb|gb)\b/i);
    return m ? normCap(m[1] + m[2]) : "";
  }

  function prepareItemsForRanking(items) {
    const seen = new Set();
    const out = [];
    let duplicados = 0;
    const lojaCount = {};
    for (const it of items) {
      const key = String(it.titulo || "").toLowerCase().replace(/[^\p{L}\p{N}]+/gu, " ").trim() + "|" + Math.round(Number(it.preco_cny || 0) * 100);
      if (seen.has(key)) {
        duplicados++;
        continue;
      }
      seen.add(key);
      out.push(it);
      const loja = String(it.loja || "").trim().toLowerCase();
      if (loja) lojaCount[loja] = (lojaCount[loja] || 0) + 1;
    }
    const total = out.length || 1;
    const capGroups = {};
    for (const it of out) {
      const loja = String(it.loja || "").trim().toLowerCase();
      it._flood = !!loja && lojaCount[loja] >= 5 && lojaCount[loja] / total > 0.4;
      const ck = capKeyOf(it);
      const p = Number(it.preco_cny || 0);
      if (ck && p > 1) (capGroups[ck] = capGroups[ck] || []).push(p);
    }
    for (const it of out) {
      const arr = capGroups[capKeyOf(it)];
      if (arr && arr.length >= 3) {
        const s = [...arr].sort((a, b) => a - b);
        it._medianaLocal = s.length % 2 ? s[(s.length - 1) / 2] : (s[s.length / 2 - 1] + s[s.length / 2]) / 2;
      } else it._medianaLocal = 0;
    }
    return { items: out, duplicados };
  }

  function buyScorePillHtml(it) {
    const c = it.compra || scoreCompra(it);
    if (!c || c.score == null) return "";
    const tip = [c.rotulo + ` (${c.score}/100)`, ...(c.motivos || [])].join(" · ");
    return `<span class="buy-score-pill buy-${esc(c.nivel)}" title="${esc(tip)}">★ ${c.score}</span>`;
  }

  function landedLineHtml(it, preco) {
    const r = estLandedBrl(it, preco);
    if (!r) return "";
    const tip = `Produto ${brl(r.produto)} + frete China ${brl(r.freteChina)} + frete intl ${brl(r.intl)} + taxa ${brl(r.agente)} + II ${brl(r.ii)} + ICMS ${brl(r.icms)}`;
    let cmp = "";
    if (brPrice > 0) {
      const diff = brPrice - r.total;
      const pct = Math.round((diff / brPrice) * 100);
      cmp = diff >= 0
        ? `<span class="save-pos" title="Economia estimada frente ao preço no Brasil (${brl(brPrice)})">-${brl(diff)} (-${pct}%)</span>`
        : `<span class="save-neg" title="Acima do preço de referência no Brasil (${brl(brPrice)})">+${brl(-diff)}</span>`;
    }
    return `<div class="card-landed" title="${esc(tip)}"><span>≈ <b>${brl(r.total)}</b> no BR</span>${cmp}</div>`;
  }

  function buyScoreBoxHtml(it, precoOverride = null, useMedian = true) {
    const preco = precoOverride != null ? Number(precoOverride) : precoExibicao(it);
    const c = precoOverride != null ? scoreCompra(it, preco, useMedian) : (it.compra || scoreCompra(it, preco, useMedian));
    if (!c || c.score == null) return "";
    const r = estLandedBrl(it, preco);
    const econ = r && brPrice > 0
      ? ` · ${brPrice >= r.total ? `economia estimada de <b>${brl(brPrice - r.total)}</b>` : `<b>${brl(r.total - brPrice)}</b> acima do preço BR`}`
      : "";
    return `<div class="buy-score-box">
      <div class="seller-trust-head">
        <b>★ Avaliação de compra</b>
        <span class="buy-score-pill buy-${esc(c.nivel)}">${esc(c.rotulo)} · ${c.score}/100</span>
      </div>
      ${r ? `<p class="hint" style="margin:0">Custo final estimado no BR: <b>${brl(r.total)}</b>${econ}</p>` : ""}
      ${c.motivos && c.motivos.length ? `<ul>${c.motivos.map((m) => `<li>${esc(m)}</li>`).join("")}</ul>` : ""}
    </div>`;
  }

  function refreshBuyScores() {
    medianas = calcMedianas(state.items);
    for (const it of state.items) it.compra = scoreCompra(it);
    if (state.filters.sort === "best" && state.view === "search" && state.items.length) {
      state.items.sort((a, b) => (finalScore(b) - finalScore(a)) || (precoExibicao(a) - precoExibicao(b)));
      els.grid.innerHTML = state.items.map(cardHtml).join("");
      syncCompareButtons();
      translateCards();
      applyTrustedFilter();
      return;
    }
    $$("#grid .card").forEach((card) => {
      const it = pool.get(String(card.dataset.id));
      if (!it) return;
      const slot = $(".buy-score-slot", card);
      if (slot) slot.innerHTML = buyScorePillHtml(it);
      const lslot = $(".landed-slot", card);
      if (lslot) lslot.innerHTML = landedLineHtml(it, precoExibicao(it));
    });
  }

  function cardHtml(it) {
    const seller = it.loja || "Vendedor";
    const avatar = it.avatar_vendedor
      ? `<img src="${esc(imgUrl(it.avatar_vendedor, 120))}" alt="" loading="lazy" decoding="async" />`
      : `<span class="avatar">${esc(seller.slice(0, 1).toUpperCase())}</span>`;
    const saved = inList(it.id);
    const cmp = compareIds.includes(String(it.id));
    const ia = it.ia && typeof it.ia === "object" ? it.ia : null;
    const iaTip = ia ? [`Melhor compra: ${finalScore(it)}/100`, ia.motivo, ...(ia.riscos || [])].filter(Boolean).join(" · ") : "";
    const iaBadge = ia
      ? `<span class="ia-pill${ia.produto_principal === false ? " ia-warn" : ""}${ia.risco === "alto" ? " ia-risk" : ""}" title="${esc(iaTip)}">✨ IA ${esc(String(ia.relevancia ?? "?"))}${ia.produto_principal === false ? " · não é o principal" : ""}</span>`
      : "";
    const preco = precoExibicao(it);
    const temPreco = it.preco_cny != null || preco > 0;
    const cap = state.filters.capacidade;
    const sub = it.sub_condicao || "";
    const nota = it.nota_condicao;
    const medRef = (sub === "lacrado" || sub === "novo" || (nota != null && nota >= 100))
      ? (medianas.novos || medianas.geral)
      : (sub === "usado" || (nota != null && nota < 100))
        ? (medianas.usados || medianas.geral)
        : medianPrice;
    const alertasCard = it.alertas || [];
    const suspeito = alertasCard.some((a) => a.nivel === "nao_venda" || a.nivel === "grave" || a.id === "sinal" || a.id === "barato");
    const dealPct = !suspeito && medRef && preco >= medRef * 0.5 && preco < medRef * 0.85 ? Math.round((1 - preco / medRef) * 100) : 0;
    return `
      <article class="card" data-act="open" data-id="${esc(it.id)}" tabindex="0">
        <div class="card-media">
          ${mediaHtml(it)}
          <div class="card-actions">
            <button type="button" class="grow" data-act="copy" data-id="${esc(it.id)}">Copiar link</button>
            <a class="grow buy" data-act="buy" href="${esc(cssbuyUrl(it.id))}" target="_blank" rel="noopener">CSSBuy ↗</a>
            <button type="button" class="heart${saved ? " on" : ""}" data-act="save" data-id="${esc(it.id)}" aria-label="Salvar na lista">${saved ? "♥" : "♡"}</button>
            <button type="button" class="heart cmp${cmp ? " on" : ""}" data-act="compare" data-id="${esc(it.id)}" title="Comparar" aria-label="Comparar">⚖</button>
          </div>
        </div>
        <div class="card-content">
          <h3 class="card-title">${it.frete_gratis ? `<span class="badge-free">Frete grátis</span>` : ""}${highlight(cleanTitle(it.titulo))}</h3>
          <div class="tags">${tagsHtml(it, 3)}</div>
          <div class="price-row">
            <span class="price"><small>¥</small>${temPreco ? cny(preco) : "—"}</span>
            <span class="brl">${temPreco && state.cnyBrl ? "≈ " + toBrl(preco) : ""}</span>
            ${cap && precoDaCapacidade(it, cap) != null ? `<span class="cap-badge">${esc(cap)}</span>` : ""}
            ${dealPct ? `<span class="deal-badge">▼ ${dealPct}%</span>` : ""}
            <span class="buy-score-slot">${temPreco ? buyScorePillHtml(it) : ""}</span>
          </div>
          <div class="landed-slot">${temPreco ? landedLineHtml(it, preco) : ""}</div>
          <div class="seller">${avatar}<span class="name">${esc(seller)}${it.cidade ? " · " + esc(it.cidade) : ""}</span></div>
          <div class="seller-meta-row">${sellerTrustPillHtml(it)}${iaBadge}</div>
        </div>
      </article>`;
  }

  const skeletons = (n = 8) =>
    Array.from({ length: n }, () => `<div class="sk"><div class="shimmer"></div><div class="shimmer"></div><div class="shimmer"></div></div>`).join("");

  function remember(items) {
    for (const it of items) pool.set(String(it.id), it);
    return items;
  }

  function setStatus(html, cls = "") {
    els.status.hidden = !html;
    els.status.className = `status ${cls}`;
    els.status.innerHTML = html || "";
  }

  /* ---------- navegacao ---------- */
  function urlFor() {
    if (state.view === "sellers") return `${location.pathname}?vendedores=1${sellerState.currentId ? `&vendedor=${encodeURIComponent(sellerState.currentId)}` : ""}`;
    if (state.view !== "search") return location.pathname;
    const f = state.filters;
    const p = new URLSearchParams({ q: state.query });
    if (state.page > 1) p.set("page", state.page);
    if (state.pageSize !== 24) p.set("limite", state.pageSize);
    if (f.sort !== "relevance") p.set("sort", f.sort);
    if (f.published) p.set("publicado", f.published);
    if (f.min) p.set("min", f.min);
    if (f.max) p.set("max", f.max);
    if (f.cond) p.set("condicao", f.cond);
    if (f.capacidade) p.set("capacidade", f.capacidade);
    if (f.global) p.set("global", "1");
    if (f.quick.length) p.set("quick", f.quick.join(","));
    if (!f.ocultar_iscas) p.set("ocultar_iscas", "0");
    if (f.sem_alertas) p.set("sem_alertas", "1");
    if (f.similares) p.set("similares", "1");
    if (f.usar_original) p.set("usar_original", "1");
    if (f.so_daigou) p.set("so_daigou", "1");
    return `${location.pathname}?${p}`;
  }

  function readUrl() {
    const p = new URLSearchParams(location.search);
    const f = DEFAULT_FILTERS();
    f.sort = p.get("sort") || "relevance";
    f.published = Number(p.get("publicado")) || 0;
    f.min = p.get("min") || "";
    f.max = p.get("max") || "";
    f.cond = p.get("condicao") || "";
    f.capacidade = ["256GB", "512GB", "1TB", "2TB"].includes(p.get("capacidade") || "") ? p.get("capacidade") : "";
    f.global = p.get("global") === "1";
    f.quick = (p.get("quick") || "").split(",").filter(Boolean);
    f.ocultar_iscas = p.get("ocultar_iscas") !== "0";
    f.sem_alertas = p.get("sem_alertas") === "1";
    f.similares = p.get("similares") === "1";
    f.usar_original = p.get("usar_original") === "1";
    f.so_daigou = p.get("so_daigou") === "1";
    const lim = Number(p.get("limite"));
    if (PAGE_SIZES.includes(lim)) state.pageSize = lim;
    if (els.pageSize) els.pageSize.value = String(state.pageSize);
    state.page = Math.max(1, Number(p.get("page")) || 1);
    state.query = (p.get("q") || "").trim();
    state.filters = f;
    const vend = (p.get("vendedor") || "").trim();
    if (p.get("vendedores") === "1" || vend) {
      state.view = "sellers";
      sellerState.pendingSeller = vend;
    } else {
      state.view = state.query ? "search" : "home";
    }
  }

  function render() {
    const searching = state.view === "search";
    const selling = state.view === "sellers";
    els.home.hidden = searching || selling;
    if (els.feedsPanel) els.feedsPanel.hidden = selling;
    if (els.sellersView) els.sellersView.hidden = !selling;
    els.tabs.hidden = searching;
    els.filters.hidden = !searching;
    els.q.value = searching ? state.query : "";
    document.title = selling ? "Vendedores · 闲鱼 BR" : searching ? `${state.query} · 闲鱼 BR` : "闲鱼 BR · Compre na China pelo Brasil";
    closeSuggest();
    if (selling) {
      if (sellerState.pendingSeller) {
        const sid = sellerState.pendingSeller;
        sellerState.pendingSeller = "";
        loadSeller(sid, 1);
      } else if (sellerState.currentId) {
        loadSeller(sellerState.currentId, 1);
      }
      renderSellersView();
      loadCatalogSellers();
      return;
    }
    if (searching) {
      syncFilters();
      search(false, { keepPage: true });
    } else {
      loadTab(state.tab);
    }
  }

  function openSellersView(sellerId = "") {
    state.view = "sellers";
    state.query = "";
    sellerState.currentId = sellerId || "";
    if (sellerId) sellerState.pendingSeller = sellerId;
    history.pushState(null, "", urlFor());
    closeModal();
    window.scrollTo(0, 0);
    render();
  }

  function sellerTrustScoreHtml(prof) {
    const vi = prof && prof.vendedor_info;
    const cf = vi && vi.confiabilidade;
    if (!cf || cf.score == null) return "";
    const tip = [cf.rotulo + ` (${cf.score}/100)`, ...(cf.motivos || [])].join(" · ");
    return `<span class="trust-pill trust-${esc(cf.nivel || "desconhecido")}" title="${esc(tip)}">🛡 ${esc(cf.rotulo)} · ${cf.score}/100</span>`;
  }

  function sellerStatsHtml(prof) {
    const bits = [];
    if (prof.items_total != null) bits.push(`<b>${esc(prof.items_total)}</b> anúncios`);
    if (prof.followers != null) bits.push(`<b>${esc(prof.followers)}</b> seguidores`);
    if (prof.praise_pct != null) bits.push(`<b>${esc(prof.praise_pct)}%</b> positivo`);
    if (prof.reviews != null) bits.push(`<b>${esc(prof.reviews)}</b> avaliações`);
    if (prof.level) bits.push(`nível <b>${esc(prof.level)}</b>`);
    return bits.length ? `<div class="seller-trust-stats">${bits.map((b) => `<span>${b}</span>`).join("")}</div>` : "";
  }

  function renderSellersView() {
    if (!els.sellersView) return;
    const meta = sellerState.meta || {};
    const metaEl = $("#sellers-meta");
    if (metaEl) {
      metaEl.textContent = `${meta.vendedores || 0} vendedor(es) importado(s) · ${meta.itens || 0} anúncio(s) no catálogo local`;
    }
    if (els.sellersCount) {
      const n = Number(meta.vendedores || 0);
      els.sellersCount.hidden = !n;
      els.sellersCount.textContent = String(n);
    }
    const list = $("#sellers-list");
    if (list) {
      const sellers = sellerState.sellers || [];
      if (!sellers.length) {
        list.innerHTML = `<p class="hint seller-empty">Nenhum vendedor importado ainda. Cole acima um link <code>goofish.com/personal?userId=…</code> (ou o link de um anúncio) para carregar o perfil e os anúncios direto do Goofish — funciona sem conta. Você também pode abrir qualquer anúncio e usar “Ver catálogo do vendedor”.</p>`;
      } else {
        list.innerHTML = sellers
          .map((s) => {
            const sync = s.sync || {};
            const cached = s.cached_items != null ? s.cached_items : (sync.items_cached || 0);
            const pages = sync.pages_synced || 0;
            const ativo = sellerState.currentId === String(s.seller_id);
            return `<div class="seller-card${ativo ? " active" : ""}" data-seller-id="${esc(s.seller_id)}">
              <div class="seller-card-avatar">${
                s.avatar ? `<img src="${esc(imgUrl(s.avatar, 120))}" alt="" loading="lazy" />` : `<span class="avatar">${esc((s.nick || "?").slice(0, 1).toUpperCase())}</span>`
              }</div>
              <div class="seller-card-main">
                <div class="seller-card-title"><b>${esc(s.nick || "Vendedor " + s.seller_id)}</b> ${sellerTrustScoreHtml(s)}</div>
                ${sellerStatsHtml(s)}
                <div class="hint">Catálogo local: <b>${cached}</b> anúncio(s) · ${pages}/50 páginas sincronizadas${s.bio ? ` · ${esc(String(s.bio).slice(0, 100))}` : ""}</div>
              </div>
              <div class="seller-card-actions">
                <button type="button" class="btn btn-yellow btn-sm" data-seller-view="${esc(s.seller_id)}">Ver anúncios</button>
                <button type="button" class="btn btn-soft btn-sm" data-seller-sync="${esc(s.seller_id)}" data-pages="5">＋ Sincronizar 100</button>
                <button type="button" class="btn btn-soft btn-sm${s.monitorar ? " btn-ai" : ""}" data-seller-watch="${esc(s.seller_id)}" data-monitorar="${s.monitorar ? "0" : "1"}" title="Avisar quando este vendedor publicar anúncio novo">${s.monitorar ? "🔕 Parar monitor" : "🔔 Monitorar"}</button>
                <a class="btn btn-soft btn-sm" href="${esc(s.url_goofish || "https://www.goofish.com/personal?userId=" + encodeURIComponent(s.seller_id))}" target="_blank" rel="noopener">Goofish ↗</a>
                <button type="button" class="btn btn-soft btn-sm danger" data-seller-remove="${esc(s.seller_id)}" title="Remover do catálogo local">Remover</button>
              </div>
            </div>`;
          })
          .join("");
      }
    }
    const sel = $("#catalog-seller");
    if (sel) {
      const cur = sel.value;
      sel.innerHTML =
        `<option value="">Todos os vendedores</option>` +
        (sellerState.sellers || [])
          .map((s) => `<option value="${esc(s.seller_id)}">${esc(s.nick || s.seller_id)}</option>`)
          .join("");
      sel.value = (sellerState.sellers || []).some((s) => String(s.seller_id) === cur) ? cur : sellerState.catalog.seller || "";
    }
    const cq = $("#catalog-q");
    if (cq && document.activeElement !== cq) cq.value = sellerState.catalog.q || "";
    const cmin = $("#catalog-min");
    if (cmin && document.activeElement !== cmin) cmin.value = sellerState.catalog.min || "";
    const cmax = $("#catalog-max");
    if (cmax && document.activeElement !== cmax) cmax.value = sellerState.catalog.max || "";
    const csort = $("#catalog-sort");
    if (csort) csort.value = sellerState.catalog.sort || "relevance";
    renderCatalogResults();
    renderSellerDetail();
  }

  function setCardMedians(items) {
    medianas = calcMedianas(items);
    medianPrice = medianas.geral;
  }

  function renderCatalogResults() {
    const box = $("#catalog-results");
    const grid = $("#catalog-grid");
    const status = $("#catalog-status");
    const more = $("#catalog-more");
    const cat = sellerState.catalog;
    if (!box || !grid) return;
    if (status) {
      if (!sellerState.meta || !sellerState.meta.itens) status.textContent = "";
      else if (cat.loading) status.textContent = "Buscando no catálogo local…";
      else if (cat.shown) status.textContent = `${cat.total} anúncio(s) encontrado(s) no catálogo local${cat.q ? ` para “${cat.q}”` : ""}.`;
      else status.textContent = `${sellerState.meta.itens} anúncio(s) no catálogo local. Use a busca acima para filtrar.`;
    }
    if (!cat.shown || (!cat.items.length && !cat.loading)) {
      if (cat.shown && !cat.loading && !cat.items.length) {
        grid.innerHTML = "";
        box.hidden = !sellerState.meta || !sellerState.meta.itens;
        if (more) more.hidden = true;
        if (status) status.textContent = cat.q ? `Nenhum anúncio do catálogo local corresponde a “${cat.q}”.` : status.textContent;
      } else if (!cat.shown) {
        box.hidden = true;
      }
      return;
    }
    box.hidden = false;
    if (cat.loading && !cat.items.length) {
      grid.innerHTML = skeletons(8);
      if (more) more.hidden = true;
      return;
    }
    setCardMedians(cat.items);
    grid.innerHTML = cat.items.map(cardHtml).join("");
    translateCards(grid);
    if (more) more.hidden = !cat.hasMore;
  }

  function renderSellerDetail() {
    const detail = $("#seller-detail");
    const head = $("#seller-detail-head");
    const groups = $("#seller-groups");
    const grid = $("#seller-grid");
    const status = $("#seller-detail-status");
    const more = $("#seller-load-more");
    const cur = sellerState.current;
    if (!detail) return;
    if (!cur && !sellerState.loadingSeller) {
      detail.hidden = true;
      return;
    }
    detail.hidden = false;
    if (!cur) {
      if (head) head.innerHTML = `<h3 class="seller-section-title">Carregando vendedor…</h3>`;
      if (grid) grid.innerHTML = skeletons(8);
      if (more) more.hidden = true;
      if (status) status.hidden = true;
      return;
    }
    const s = cur.seller || {};
    const cat = cur.catalogo || {};
    const salvo = (sellerState.sellers || []).find((x) => String(x.seller_id) === String(s.seller_id)) || {};
    const monitorando = !!salvo.monitorar;
    const grpAttrs = cur.grupo ? ` data-grupo="${esc(cur.grupo)}" data-grupo-nome="${esc(cur.grupo_nome || "")}"` : "";
    const sufixoGrupo = cur.grupo ? " deste grupo" : "";
    if (head) {
      head.innerHTML = `<div class="seller-detail-card">
        <div class="seller-card-avatar">${
          s.avatar ? `<img src="${esc(imgUrl(s.avatar, 160))}" alt="" loading="lazy" />` : `<span class="avatar">${esc((s.nick || "?").slice(0, 1).toUpperCase())}</span>`
        }</div>
        <div class="seller-card-main">
          <h2 class="seller-detail-name">${esc(s.nick || "Vendedor " + s.seller_id)} ${sellerTrustScoreHtml(s)}</h2>
          ${sellerStatsHtml(s)}
          ${s.bio ? `<p class="hint">${esc(s.bio)}</p>` : ""}
          <div class="hint">${
            cat.importado
              ? `No catálogo local: <b>${cat.itens_no_catalogo || 0}</b> anúncio(s) · ${cat.paginas_sincronizadas || 0}/50 páginas`
              : "Ainda não importado para o catálogo local (a lista ao vivo funciona sem importar)."
          }</div>
          <div class="row seller-detail-actions">
            <button type="button" class="btn btn-yellow btn-sm" data-seller-sync="${esc(s.seller_id)}" data-pages="5"${grpAttrs}>＋ Sincronizar 100${sufixoGrupo} p/ catálogo</button>
            <button type="button" class="btn btn-soft btn-sm" data-seller-sync="${esc(s.seller_id)}" data-pages="10" data-reset="1"${grpAttrs}>↻ Sincronizar 200${sufixoGrupo} (recomeçar)</button>
            <button type="button" class="btn btn-soft btn-sm" data-seller-ai="${esc(s.seller_id)}">✨ Resumo do vendedor com IA</button>
            <button type="button" class="btn btn-soft btn-sm${monitorando ? " btn-ai" : ""}" data-seller-watch="${esc(s.seller_id)}" data-monitorar="${monitorando ? "0" : "1"}">${monitorando ? "🔕 Parar monitoramento" : "🔔 Monitorar novos anúncios"}</button>
            ${s.url_goofish ? `<a class="btn btn-soft btn-sm" href="${esc(s.url_goofish)}" target="_blank" rel="noopener">Abrir no Goofish ↗</a>` : ""}
            <button type="button" class="btn btn-soft btn-sm" data-seller-close>Fechar vendedor</button>
          </div>
        </div>
      </div>`;
    }
    if (groups) {
      const gs = cur.groups || [];
      groups.innerHTML =
        gs.length > 1
          ? `<span class="hint">Grupos do vendedor:</span><button type="button" class="chip${!cur.grupo ? " active" : ""}" data-seller-group="" data-seller-group-name="">Todos</button>` +
            gs
              .map(
                (g) =>
                  `<button type="button" class="chip${String(cur.grupo || "") === String(g.group_id) ? " active" : ""}" data-seller-group="${esc(g.group_id)}" data-seller-group-name="${esc(g.group_name || "")}">${esc(g.group_name || g.group_id)}${g.item_count != null ? ` (${esc(g.item_count)})` : ""}</button>`
              )
              .join("")
          : "";
    }
    const itens = cur.itens || [];
    setCardMedians(itens);
    if (grid) {
      grid.innerHTML = itens.length ? itens.map(cardHtml).join("") : "";
      if (itens.length) translateCards(grid);
    }
    if (status) {
      if (cur.error) {
        status.hidden = false;
        status.className = "status error";
        status.innerHTML = esc(cur.error);
      } else if (!itens.length && !sellerState.loadingSeller) {
        status.hidden = false;
        status.className = "status empty";
        status.textContent = "Nenhum anúncio encontrado neste vendedor/grupo.";
      } else {
        status.hidden = true;
      }
    }
    if (more) {
      more.hidden = !cur.has_more || sellerState.loadingSeller;
      more.disabled = !!sellerState.loadingSeller;
      more.textContent = sellerState.loadingSeller ? "Carregando…" : `Carregar mais anúncios do vendedor (página ${Number(cur.page || 1) + 1} de 50)`;
    }
  }

  async function loadCatalogSellers() {
    try {
      const data = await api("/api/catalog/sellers");
      sellerState.sellers = data.vendedores || [];
      sellerState.meta = { vendedores: data.total_vendedores || 0, itens: data.total_itens || 0 };
      if (els.sellersCount) {
        els.sellersCount.hidden = !sellerState.meta.vendedores;
        els.sellersCount.textContent = String(sellerState.meta.vendedores);
      }
      renderSellersView();
      if (sellerState.meta.itens && !sellerState.catalog.shown && !sellerState.currentId) {
        searchCatalog(1, true);
      }
      return data;
    } catch (e) {
      const list = $("#sellers-list");
      if (list) list.innerHTML = `<p class="hint">Não foi possível carregar o catálogo de vendedores: ${esc(e.message)}</p>`;
      return null;
    }
  }

  async function loadSeller(id, page = 1, opts = {}) {
    if (!id) return;
    sellerState.currentId = String(id);
    if (opts.grupo !== undefined) sellerState.currentGroup = { id: opts.grupo || "", nome: opts.grupoNome || "" };
    else if (page === 1) sellerState.currentGroup = { id: "", nome: "" };
    sellerState.loadingSeller = true;
    if (page === 1) {
      sellerState.current = null;
      const aiBox = $("#seller-ai-box");
      if (aiBox) {
        aiBox.hidden = true;
        aiBox.innerHTML = "";
      }
    } else if (sellerState.current) {
      sellerState.current.loadingMore = true;
    }
    renderSellerDetail();
    renderSellersListActive();
    const g = sellerState.currentGroup || { id: "", nome: "" };
    try {
      const params = { id: sellerState.currentId, page: String(page) };
      if (g.id) {
        params.grupo = g.id;
        if (g.nome) params.grupo_nome = g.nome;
      }
      const data = await api("/api/seller", params);
      const itens = remember(data.itens || []);
      const prev = page > 1 && sellerState.current ? sellerState.current.itens || [] : [];
      const seen = new Set(prev.map((x) => String(x.id)));
      const merged = [...prev, ...itens.filter((x) => !seen.has(String(x.id)))];
      sellerState.current = {
        seller: data.seller || {},
        itens: merged,
        page: data.page || page,
        has_more: !!data.has_more,
        groups: data.groups || [],
        grupo: g.id || "",
        grupo_nome: g.nome || "",
        catalogo: data.catalogo || {},
        total: data.total,
        error: "",
      };
      sellerState.loadingSeller = false;
      // garante que o vendedor apareca na lista mesmo antes de importar
      if (!(sellerState.sellers || []).some((s) => String(s.seller_id) === String(sellerState.currentId))) {
        sellerState.sellers = [
          { ...(data.seller || {}), seller_id: data.seller.seller_id, cached_items: 0, sync: {} },
          ...(sellerState.sellers || []),
        ];
      }
      renderSellersView();
      const detailEl = $("#seller-detail");
      if (detailEl && page === 1 && !opts.grupo) detailEl.scrollIntoView({ behavior: "smooth", block: "start" });
    } catch (e) {
      sellerState.loadingSeller = false;
      if (page > 1 && sellerState.current) {
        sellerState.current.error = e.message;
      } else {
        sellerState.current = { seller: { seller_id: sellerState.currentId, nick: "Vendedor " + sellerState.currentId }, itens: [], page: 1, has_more: false, groups: [], error: e.message, catalogo: {} };
      }
      renderSellersView();
    }
  }

  function renderSellersListActive() {
    $$("#sellers-list .seller-card").forEach((c) => c.classList.toggle("active", String(c.dataset.sellerId) === String(sellerState.currentId)));
  }

  async function searchCatalog(page = 1, reset = false) {
    const cat = sellerState.catalog;
    if (reset) {
      cat.q = ($("#catalog-q")?.value || "").trim();
      cat.min = ($("#catalog-min")?.value || "").trim();
      cat.max = ($("#catalog-max")?.value || "").trim();
      cat.sort = $("#catalog-sort")?.value || "relevance";
      cat.seller = $("#catalog-seller")?.value || "";
      cat.page = 1;
      cat.items = [];
    }
    cat.loading = true;
    cat.shown = true;
    renderCatalogResults();
    try {
      const params = { page: String(page), limit: "24", sort: cat.sort };
      if (cat.q) params.q = cat.q;
      if (cat.min) params.min = cat.min;
      if (cat.max) params.max = cat.max;
      if (cat.seller) params.seller = cat.seller;
      const data = await api("/api/catalog/search", params);
      const itens = remember(data.itens || []);
      cat.page = data.page || page;
      cat.total = data.total || 0;
      cat.hasMore = !!data.has_more;
      cat.items = page > 1 ? [...cat.items, ...itens] : itens;
      sellerState.meta = {
        vendedores: data.catalogo?.vendedores ?? sellerState.meta.vendedores,
        itens: data.catalogo?.itens ?? sellerState.meta.itens,
      };
      cat.loading = false;
      if (els.sellersCount) {
        els.sellersCount.hidden = !sellerState.meta.vendedores;
        els.sellersCount.textContent = String(sellerState.meta.vendedores);
      }
      const metaEl = $("#sellers-meta");
      if (metaEl) metaEl.textContent = `${sellerState.meta.vendedores || 0} vendedor(es) importado(s) · ${sellerState.meta.itens || 0} anúncio(s) no catálogo local`;
      renderCatalogResults();
    } catch (e) {
      cat.loading = false;
      const status = $("#catalog-status");
      if (status) status.textContent = `Erro ao buscar no catálogo: ${e.message}`;
      renderCatalogResults();
    }
  }

  async function importSellersFromForm() {
    const input = $("#seller-import-input");
    const texto = (input?.value || "").trim();
    if (!texto) return toast("Cole o link ou o id de um vendedor");
    const pages = Number($("#seller-import-pages")?.value || 1) || 1;
    const btn = $("#seller-import-form button[type=submit]");
    if (btn) {
      btn.disabled = true;
      btn.textContent = "Importando…";
    }
    try {
      const res = await fetch("/api/catalog/import", {
        method: "POST",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify({ texto, pages }),
      });
      const data = await res.json();
      if (!res.ok || data.error) throw new Error(data.error || `HTTP ${res.status}`);
      const add = (data.adicionados || []).length;
      const errs = data.erros || [];
      if (add) {
        if (input) input.value = "";
        toast(`${add} vendedor(es) adicionado(s)${errs.length ? ` · ${errs.length} erro(s)` : ""}`);
        await loadCatalogSellers();
        if (sellerState.catalog.shown) searchCatalog(1, true);
        const first = (data.adicionados || [])[0];
        if (first && add === 1 && !sellerState.currentId) loadSeller(first.seller_id, 1);
      } else {
        toast(errs.length ? `Não foi possível: ${errs[0].erro}` : "Nenhum vendedor adicionado");
      }
    } catch (e) {
      toast(`Erro ao importar vendedor: ${e.message}`);
    } finally {
      if (btn) {
        btn.disabled = false;
        btn.textContent = "＋ Adicionar vendedor";
      }
    }
  }

  async function syncSeller(id, pages = 5, reset = false, grupo = "", grupoNome = "") {
    if (!id) return;
    toast(`Sincronizando ${pages * 20} anúncios${grupo ? " do grupo" : ""} do vendedor…`);
    $$(`[data-seller-sync="${CSS.escape(String(id))}"]`).forEach((b) => {
      b.disabled = true;
    });
    try {
      const payload = { id: String(id), pages, reset: !!reset };
      if (grupo) {
        payload.grupo = grupo;
        payload.grupo_nome = grupoNome || "";
      }
      const res = await fetch("/api/seller/sync", {
        method: "POST",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify(payload),
      });
      const data = await res.json();
      if (!res.ok || data.error) throw new Error(data.error || `HTTP ${res.status}`);
      const r = data.resultado || {};
      if (r.erro) toast(`Sincronizado ${r.adicionados || 0} novo(s), mas o Goofish respondeu: ${String(r.erro).slice(0, 80)}`);
      else toast(`Catálogo atualizado: +${r.adicionados || 0} novo(s) · ${data.catalogo?.itens_no_catalogo ?? "?"} no total`);
      if (sellerState.currentId === String(id)) loadSeller(id, 1, grupo ? { grupo, grupoNome: grupoNome || "" } : {});
      await loadCatalogSellers();
      if (sellerState.catalog.shown) searchCatalog(1, true);
    } catch (e) {
      toast(`Erro ao sincronizar: ${e.message}`);
    } finally {
      $$(`[data-seller-sync="${CSS.escape(String(id))}"]`).forEach((b) => {
        b.disabled = false;
      });
    }
  }

  async function removeSeller(id) {
    if (!id) return;
    if (!confirm("Remover este vendedor e os anúncios dele do catálogo local?")) return;
    try {
      const res = await fetch("/api/catalog/remove", {
        method: "POST",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify({ id: String(id) }),
      });
      const data = await res.json();
      if (!res.ok || data.error) throw new Error(data.error || `HTTP ${res.status}`);
      if (sellerState.currentId === String(id)) {
        sellerState.currentId = "";
        sellerState.current = null;
      }
      toast("Vendedor removido do catálogo local");
      await loadCatalogSellers();
      if (sellerState.catalog.shown) searchCatalog(1, true);
      renderSellersView();
    } catch (e) {
      toast(`Erro ao remover: ${e.message}`);
    }
  }

  async function importSellerQuick(id) {
    if (!id) return;
    toast("Importando vendedor para o catálogo local…");
    try {
      const res = await fetch("/api/catalog/import", {
        method: "POST",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify({ id: String(id), pages: 1 }),
      });
      const data = await res.json();
      if (!res.ok || data.error) throw new Error(data.error || `HTTP ${res.status}`);
      const add = data.adicionados || [];
      if (add.length) toast(`${add[0].nick || "Vendedor"}: +${add[0].added || 0} anúncio(s) no catálogo local`);
      else toast((data.erros && data.erros[0]?.erro) || "Não foi possível importar o vendedor");
    } catch (e) {
      toast(`Erro ao importar vendedor: ${e.message}`);
    }
  }

  function goSearch(q, patch, opts = {}) {
    q = String(q || "").trim();
    if (!q) return;
    if (looksLikeLink(q)) return convert(q);
    addRecent(q);
    state.view = "search";
    state.query = q;
    state.page = 1;
    state.filters.usar_original = false;
    if (!opts.keepAiExclude) {
      state.aiExcluir = [];
      const lbl = $("#ai-main-only-label");
      if (lbl) lbl.hidden = true;
    }
    if (patch) Object.assign(state.filters, patch);
    history.pushState(null, "", urlFor());
    closeModal();
    window.scrollTo(0, 0);
    render();
  }

  function goHome() {
    state.view = "home";
    state.query = "";
    state.filters = DEFAULT_FILTERS();
    history.pushState(null, "", location.pathname);
    closeModal();
    window.scrollTo(0, 0);
    render();
  }

  function changeFilters(patch) {
    Object.assign(state.filters, patch);
    state.page = 1;
    history.replaceState(null, "", urlFor());
    syncFilters();
    search(true);
  }

  /* ---------- home ---------- */
  function renderTabs() {
    els.tabs.innerHTML = TABS.map(
      (t) => `<button type="button" data-tab="${t.id}" class="${t.id === state.tab ? "active" : ""}">${esc(t.label)}</button>`
    ).join("");
  }

  async function loadTab(id) {
    const tab = TABS.find((t) => t.id === id) || TABS[0];
    state.tab = tab.id;
    state.terms = [];
    renderTabs();
    const my = ++state.req;
    els.more.hidden = true;
    setStatus("");
    const cacheKey = `${tab.id}|${state.pageSize}`;
    const cached = tabCache.get(cacheKey);
    if (cached && Date.now() - cached.ts < TAB_CACHE_TTL) {
      const items = remember(cached.data.itens || []);
      els.grid.innerHTML = items.map(cardHtml).join("");
      if (els.pagination) els.pagination.hidden = true;
      if (!items.length) setStatus("Nada por aqui agora. Tente outra aba.", "empty");
      translateCards();
      return;
    }
    els.grid.innerHTML = skeletons();
    try {
      const data = tab.q
        ? await api("/api/search", {
            q: tab.q,
            global: tab.global ? "1" : "0",
            ocultar_iscas: "1",
            limit: String(state.pageSize),
          })
        : await api("/api/feed");
      tabCache.set(cacheKey, { ts: Date.now(), data });
      if (my !== state.req) return;
      const items = remember(data.itens || []);
      els.grid.innerHTML = items.map(cardHtml).join("");
      if (els.pagination) els.pagination.hidden = true;
      if (els.pageSize) els.pageSize.value = String(state.pageSize);
      translateCards();
      if (!items.length) setStatus("Nada por aqui agora. Tente outra aba.", "empty");
      else if (tab.q) {
        setStatus(`<button type="button" data-search="${esc(tab.q)}"${tab.global ? ' data-global="1"' : ""}>Ver todos os resultados e filtrar →</button>`);
      }
    } catch (e) {
      if (my !== state.req) return;
      els.grid.innerHTML = "";
      setStatus(`Não foi possível carregar: ${esc(e.message)} <button type="button" data-retry>Tentar de novo</button>`, "error");
    }
  }

  /* ---------- busca ---------- */
  function syncFilters() {
    const f = state.filters;
    els.min.value = f.min;
    els.max.value = f.max;
    $$("[data-quick]").forEach((c) => (c.checked = f.quick.includes(c.dataset.quick)));
    $$("[data-flag]").forEach((c) => (c.checked = !!f[c.dataset.flag]));
    const toggle = $("#global-toggle");
    toggle.classList.toggle("active", f.global);
    toggle.setAttribute("aria-pressed", String(f.global));
    const expandToggle = $("#expand-toggle");
    if (expandToggle) {
      expandToggle.classList.toggle("active", f.similares);
      expandToggle.setAttribute("aria-pressed", String(f.similares));
    }
    const safeNewBtn = $("#safe-new-btn");
    if (safeNewBtn) {
      const ativo = (f.cond === "novo" || f.cond === "lacrado") && f.ocultar_iscas && f.sem_alertas && f.similares && f.sort === "best" && trustedOnly;
      safeNewBtn.classList.toggle("active", ativo);
      safeNewBtn.setAttribute("aria-pressed", String(ativo));
    }
    const brInput = $("#br-price");
    if (brInput && document.activeElement !== brInput) brInput.value = brPrice ? String(brPrice) : "";
    $$("[data-sort]").forEach((b) => b.classList.toggle("active", b.dataset.sort === f.sort));
    $$("[data-cond]").forEach((b) => b.classList.toggle("active", b.dataset.cond === f.cond));
    $$("[data-published]").forEach((b) => b.classList.toggle("active", Number(b.dataset.published) === f.published));
    $$("[data-cap]").forEach((b) => b.classList.toggle("active", (b.dataset.cap || "") === f.capacidade));

    const chosen = $(`[data-dropdown="general"] [data-sort="${CSS.escape(f.sort)}"]`);
    const labels = {
      general: [!!chosen, chosen ? chosen.textContent : "Relevância"],
      price: [f.sort === "price" || f.sort === "-price" || f.sort === "deal" || f.sort === "best", f.sort === "price" ? "Menor preço" : f.sort === "-price" ? "Maior preço" : f.sort === "best" ? "★ Custo-benefício" : f.sort === "deal" ? "⚡ Oportunidades" : "Preço"],
      published: [!!f.published, f.published ? `Até ${f.published} dias` : "Publicação"],
      cond: [!!f.cond, f.cond === "lacrado" ? "🔒 Lacrado" : f.cond === "novo" ? "Novo" : f.cond === "usado" ? "Usado / retirada" : f.cond ? `${f.cond}新+` : "Estado"],
      cap: [!!f.capacidade, f.capacidade || "Capacidade"],
    };
    for (const [name, [active, label]] of Object.entries(labels)) {
      const btn = $(`[data-dropdown="${name}"] > .filter-item`);
      btn.classList.toggle("active", active);
      $("[data-label]", btn).textContent = label;
    }
  }

  function applyLoginState() {
    $$("[data-login]").forEach((el) => {
      const off = !state.logged;
      if (el.tagName === "LABEL") {
        el.classList.toggle("disabled", off);
        $("input", el).disabled = off;
      } else el.disabled = off;
      el.title = off ? "Só funciona com login no Goofish (veja “Como comprar”)" : "";
    });
    els.notice.hidden = state.logged;
    if (!state.logged) {
      els.notice.innerHTML =
        `Modo sem login: a busca usa o Hubbuy (que consulta o Xianyu) e a aba <button type="button" data-open="sellers"><b>🏪 Vendedores</b></button> puxa perfis e anúncios direto do goofish.com, sem conta. Os filtros em cinza precisam de login. <button type="button" data-open="login">Como ativar</button>`;
    }
  }

  function renderPagination() {
    const box = els.pagination;
    if (!box) return;
    if (state.view !== "search" || !state.items.length) {
      box.hidden = true;
      box.innerHTML = "";
      return;
    }
    box.hidden = false;
    const cur = state.page;
    const last = state.hasMore ? cur + 1 : cur;
    const pages = new Set([1, last, cur]);
    for (let p = cur - 1; p <= cur + 1; p++) if (p >= 1 && p <= last) pages.add(p);
    if (state.hasMore) pages.add(cur + 1);
    const sorted = [...pages].filter((p) => p >= 1).sort((a, b) => a - b);
    let html = `<button type="button" class="page-btn nav" data-page="${cur - 1}" ${cur <= 1 ? "disabled" : ""}>‹ Anterior</button>`;
    let prev = 0;
    for (const p of sorted) {
      if (p - prev > 1) html += `<span class="page-gap">…</span>`;
      html += `<button type="button" class="page-btn${p === cur ? " active" : ""}" data-page="${p}">${p}</button>`;
      prev = p;
    }
    html += `<button type="button" class="page-btn nav" data-page="${cur + 1}" ${state.hasMore ? "" : "disabled"}>Próxima ›</button>`;
    html += `<span class="page-info">Página ${cur} · ${state.items.length} por página</span>`;
    box.innerHTML = html;
  }

  const searchCache = new Map();
  const SEARCH_CACHE_TTL = 90000;
  const tabCache = new Map();
  const TAB_CACHE_TTL = 60000;

  function searchParams() {
    const f = state.filters;
    const sortApi = f.sort === "best_ai" ? "relevance" : f.sort;
    return {
      q: state.query, page: state.page, limit: state.pageSize, sort: sortApi, condicao: f.cond,
      publicado: f.published, quick: f.quick.join(","), min: f.min, max: f.max,
      global: f.global ? "1" : "0", ocultar_iscas: f.ocultar_iscas ? "1" : "0",
      sem_alertas: f.sem_alertas ? "1" : "0", similares: f.similares ? "1" : "0",
      usar_original: f.usar_original ? "1" : "0",
      so_daigou: f.so_daigou ? "1" : "0",
      capacidade: f.capacidade || "",
    };
  }

  function renderSearchData(data, reset, my) {
    if (data.cny_brl) state.cnyBrl = data.cny_brl;
    state.consultaUsada = data.consulta_usada || data.consulta_traduzida || state.query;
    state.terms = data.termos || [];
    const prep = prepareItemsForRanking((data.itens || []).slice());
    state.duplicados = prep.duplicados;
    state.items = remember(prep.items);
    state.hasMore = !!data.has_more;
    const f = state.filters;
    medianas = calcMedianas(state.items);
    const medRefObj = data.medianas || {};
    if (!medianas.novos && medRefObj.novos) medianas.novos = Number(medRefObj.novos);
    if (!medianas.usados && medRefObj.usados) medianas.usados = Number(medRefObj.usados);
    if (!medianas.geral && medRefObj.geral) medianas.geral = Number(medRefObj.geral);
    medianPrice = medianas.geral;
    for (const it of state.items) it.compra = scoreCompra(it);
    if (f.sort === "price" || f.sort === "-price") {
      const dir = f.sort === "price" ? 1 : -1;
      state.items.sort((a, b) => dir * (precoExibicao(a) - precoExibicao(b)));
    } else if (f.sort === "best") {
      state.items.sort((a, b) => finalScore(b) - finalScore(a) || precoExibicao(a) - precoExibicao(b));
    } else if (f.sort === "best_ai") {
      state.items.sort((a, b) => finalScore(b) - finalScore(a) || precoExibicao(a) - precoExibicao(b));
    } else if (f.sort === "deal" && medianPrice) {
      state.items.sort((a, b) => {
        const pa = precoExibicao(a) || 9e9;
        const pb = precoExibicao(b) || 9e9;
        return pa / medianPrice - pb / medianPrice;
      });
    }
    els.grid.innerHTML = state.items.map(cardHtml).join("");
    syncCompareButtons();
    renderSummary(data, state.items.length, reset);
    renderPagination();
    translateCards();
    applyTrustedFilter();
    applyAiFilters();
    if ((state.aiExcluir || []).length) {
      const lbl = $("#ai-main-only-label");
      if (lbl) lbl.hidden = false;
    }
    const mySellerSeq = ++sellerCheckSeq;
    const topIds = state.items.slice(0, 8).map((x) => x.id);
    setTimeout(() => {
      if (mySellerSeq === sellerCheckSeq && state.view === "search") checkSellersBatch(topIds, { seq: mySellerSeq });
    }, 350);
    if (data.goofish_total == null) {
      const termoHit = data.consulta_usada || state.query;
      api("/api/hitnum", { q: termoHit })
        .then((h) => {
          if (my !== state.req || !h.total || /no Xianyu/.test(els.meta.textContent)) return;
          els.meta.textContent += ` · ${Number(h.total).toLocaleString("pt-BR")}${
            h.total >= 800000 ? "+" : ""
          } no Xianyu`;
        })
        .catch(() => {});
    }
  }

  function prefetchNextPage(params, my) {
    if (!state.hasMore) return;
    const nextParams = { ...params, page: state.page + 1 };
    const key = JSON.stringify(nextParams);
    if (searchCache.has(key)) return;
    setTimeout(() => {
      if (my !== state.req) return;
      api("/api/search", nextParams)
        .then((data) => {
          searchCache.set(key, { ts: Date.now(), data });
          if (searchCache.size > 80) searchCache.delete(searchCache.keys().next().value);
        })
        .catch(() => {});
    }, 900);
  }

  async function search(reset, opts = {}) {
    const my = ++state.req;
    if (reset || opts.keepPage) {
      if (reset) state.page = 1;
      state.items = [];
      state.terms = [];
      els.title.textContent = `“${state.query}”`;
      els.meta.textContent = "Buscando… a primeira busca de um termo pode levar até 30 s";
      setStatus("");
      if (els.aiBox) {
        els.aiBox.hidden = true;
        els.aiBox.innerHTML = "";
      }
    }
    const params = searchParams();
    const key = JSON.stringify(params);
    const hit = searchCache.get(key);
    if (hit && !opts.force && Date.now() - hit.ts < SEARCH_CACHE_TTL) {
      renderSearchData(hit.data, reset, my);
      prefetchNextPage(params, my);
      return;
    }
    els.grid.innerHTML = skeletons();
    els.more.hidden = true;
    if (els.pagination) els.pagination.hidden = true;

    try {
      const data = await api("/api/search", params);
      searchCache.set(key, { ts: Date.now(), data });
      if (searchCache.size > 80) searchCache.delete(searchCache.keys().next().value);
      if (my !== state.req) return;
      renderSearchData(data, reset, my);
      prefetchNextPage(params, my);
    } catch (e) {
      if (my !== state.req) return;
      if (reset) {
        els.grid.innerHTML = "";
        els.meta.textContent = "";
        setStatus(`<b>Não foi possível buscar.</b> ${esc(e.message)} <button type="button" data-retry>Tentar de novo</button>`, "error");
      } else {
        toast(e.message);
        renderPagination();
      }
    } finally {
      if (my === state.req) els.more.hidden = true;
    }
  }

  function renderSummary(data, added, reset) {
    const meta = [`${state.items.length} exibido(s) · página ${state.page}`];
    const total = Number(data.goofish_total || 0); // o site para de contar em 800 mil
    if (total) meta.push(`${total.toLocaleString("pt-BR")}${total >= 800000 ? "+" : ""} no Xianyu`);
    const fonteNomes = { goofish: "Goofish direto", catalogo: "catálogo local", hubbuy: "Hubbuy", cssbuy: "CSSBuy", everyinfra: "EveryInfra", cache: "cache" };
    const fontesLista = (Array.isArray(data.fontes_usadas) && data.fontes_usadas.length ? data.fontes_usadas : [data.fonte]).filter(Boolean);
    meta.push(`fonte: ${fontesLista.map((x) => fonteNomes[x] || x).join(" + ")}`);
    if (state.duplicados) meta.push(`${state.duplicados} duplicado(s) oculto(s)`);
    if (data.usou_ia || data.ia_usada || data.fonte === "ia") meta.push("consulta reescrita pela IA ✨");
    if (data.consulta_traduzida) {
      const modo = data.traducao_remota ? "traduzido" : "em chinês";
      meta.push(`${modo}: ${data.consulta_traduzida}`);
    } else if (data.usar_original) {
      meta.push("termo original sem tradução");
    }
    els.meta.textContent = meta.join(" · ");

    const notes = [];
    const actions = [];
    const hidden = data.ocultados || {};
    const buscadas = Array.isArray(data.consultas_buscadas) ? data.consultas_buscadas.filter(Boolean) : [];
    if (buscadas.length > 1) {
      notes.push(`Busca ampliada em: ${buscadas.join(" · ")}.`);
    } else if (data.usou_similares) {
      notes.push("Inclui resultados de variações do termo.");
    }
    if (data.traducao_en && !buscadas.includes(data.traducao_en)) {
      notes.push(`Variante em inglês: ${data.traducao_en}.`);
    }
    if (data.consulta_traduzida && !state.filters.usar_original) {
      actions.push(`<button type="button" data-search-original>Buscar termo original</button>`);
    } else if (state.filters.usar_original) {
      actions.push(`<button type="button" data-search-translated>Voltar a traduzir (PT/EN→中文)</button>`);
    }
    if (!state.filters.similares && state.items.length < 12) {
      actions.push(`<button type="button" data-expand-search>Ampliar busca (PT/EN/中文)</button>`);
    }
    if (data.filtro_global) notes.push("Somente versões internacionais / Hong Kong, conforme o texto do anúncio. Confirme o modelo antes de pagar.");
    if (hidden.iscas) notes.push(`${hidden.iscas} isca(s) ou aluguel(is) ocultado(s).`);
    if (hidden.capacidade) notes.push(`${hidden.capacidade} anúncio(s) sem a versão ${state.filters.capacidade}`);
    const medBits = [];
    if (medianas.novos) medBits.push(`novos: ¥ ${cny(medianas.novos)}`);
    if (medianas.usados) medBits.push(`usados: ¥ ${cny(medianas.usados)}`);
    if (medBits.length) notes.push(`Mediana (${medBits.join(" · ")}).`);
    else if (medianPrice && state.items.length >= 3) notes.push(`Mediana dos preços exibidos: ¥ ${cny(medianPrice)}.`);
    if (data.filtros_ignorados && data.filtros_ignorados.length) notes.push("Alguns filtros só funcionam com login e foram ignorados.");
    if (data.em_cache_antigo) {
      const seg = Number(data.cache_idade_s || 0);
      const quando = seg >= 3600 ? `há ${Math.round(seg / 3600)} h` : seg >= 60 ? `há ${Math.round(seg / 60)} min` : "recentemente";
      notes.push(`⚠ O Hubbuy oscilou agora — exibindo últimos resultados salvos em cache (${quando}).`);
      actions.push(`<button type="button" data-retry>Tentar atualizar</button>`);
    }
    if (data.goofish_erro) notes.push("O Goofish direto falhou (sessão expirada ou verificação). Usando o Hubbuy.");
    const sugTermos = Array.isArray(data.consultas_sugeridas) && data.consultas_sugeridas.length
      ? data.consultas_sugeridas
      : [data.consulta_traduzida || data.consulta_usada || state.query];
    const gfSearchUrl = (termo) => `https://www.goofish.com/search?q=${encodeURIComponent(termo)}`;
    actions.push(`<a href="${esc(gfSearchUrl(sugTermos[0]))}" target="_blank" rel="noopener">Abrir no Goofish ↗</a>`);

    if (!state.items.length) {
      const total = Object.values(hidden).reduce((a, b) => a + b, 0);
      const hitNum = Number(data.goofish_total || 0);
      const hubbuyAviso = !total && hitNum > 0 && data.fonte === "hubbuy"
        ? `<p>O Xianyu mostra <b>${hitNum.toLocaleString("pt-BR")}</b> anúncios para <b>${esc(sugTermos[0])}</b>, mas o Hubbuy devolveu vazio agora (oscilação/limite temporário).</p>`
        : `<p>O Hubbuy não trouxe resultados agora. Você pode abrir a busca direto no Goofish com os termos otimizados e colar o link de qualquer anúncio aqui para ver reputação do vendedor, alertas, imposto em R$ e link do CSSBuy.</p>`;
      const gfBtns = sugTermos.slice(0, 4).map((tm, idx) =>
        `<a class="btn ${idx === 0 ? "btn-yellow" : "btn-soft"} btn-sm" href="${esc(gfSearchUrl(tm))}" target="_blank" rel="noopener">${idx === 0 ? "Abrir" : ""} “${esc(tm)}” no Goofish ↗</a>`
      ).join("");
      setStatus(
        `<p><b>Nenhum anúncio nesta página para “${esc(state.query)}”.</b></p>` +
          hubbuyAviso +
          (state.page > 1
            ? `<p><button type="button" data-page="1">Voltar para a página 1</button></p>`
            : total
              ? `<p>${total} anúncio(s) ficaram fora pelos filtros. <button type="button" data-clear>Limpar filtros</button></p>`
              : `<div class="goofish-links">${gfBtns}<button type="button" class="btn btn-dark btn-sm" data-open="paste">Colar link p/ analisar</button><button type="button" class="btn btn-soft btn-sm" data-retry>Tentar de novo</button></div>`),
        "empty"
      );
    } else {
      setStatus([notes.map(esc).join(" "), actions.join(" · ")].filter(Boolean).join(" "));
    }
  }

  /* ---------- sugestoes e recentes ---------- */
  function addRecent(q) {
    const list = [q, ...load(RECENT_KEY, []).filter((x) => x.toLowerCase() !== q.toLowerCase())].slice(0, 10);
    save(RECENT_KEY, list);
    renderHot();
  }
  function renderHot() {
    const recent = load(RECENT_KEY, []).slice(0, 4);
    const words = [...recent, ...HOT.filter((h) => !recent.includes(h))].slice(0, 7);
    els.hot.innerHTML = words.map((w) => `<button type="button" data-search="${esc(w)}">${esc(w.slice(0, 18))}</button>`).join("");
  }

  let suggestTimer = null;
  let suggestReq = 0;
  function closeSuggest() {
    clearTimeout(suggestTimer);
    suggestReq++;
    els.suggest.hidden = true;
  }
  function showSuggest(rows) {
    els.suggest.hidden = !rows.length;
    els.suggest.innerHTML = rows
      .map(([text, note]) => `<button type="button" data-search="${esc(text)}">${esc(text)}<small>${esc(note)}</small></button>`)
      .join("");
  }
  function onType() {
    closeSuggest();
    const q = els.q.value.trim();
    const recent = load(RECENT_KEY, []).filter((x) => x.toLowerCase().includes(q.toLowerCase()) && x !== q);
    showSuggest(recent.slice(0, 5).map((t) => [t, "recente"]));
    if (q.length < 2 || looksLikeLink(q)) return;
    const my = suggestReq;
    suggestTimer = setTimeout(async () => {
      try {
        const data = await api("/api/suggest", { q });
        if (my !== suggestReq || document.activeElement !== els.q) return;
        const extra = (data.sugestoes || []).map((s) => [s.text, s.origem === "traducao" ? "tradução PT/EN→中文" : "Goofish"]);
        showSuggest([...recent.slice(0, 3).map((t) => [t, "recente"]), ...extra].slice(0, 8));
      } catch {}
    }, 350);
  }

  /* ---------- modal ---------- */
  let modalToken = 0;
  let lastFocused = null;
  function openModal(html, narrow) {
    modalToken++;
    if (els.modal.hidden) lastFocused = document.activeElement;
    els.body.innerHTML = html;
    const card = $(".modal-card");
    card.classList.toggle("narrow", !!narrow);
    els.modal.hidden = false;
    card.scrollTop = 0;
    document.body.style.overflow = "hidden";
    card.tabIndex = -1;
    try {
      card.focus({ preventScroll: true });
    } catch {}
    return modalToken;
  }
  function closeModal() {
    modalToken++;
    closeLightbox();
    els.modal.hidden = true;
    els.body.innerHTML = "";
    document.body.style.overflow = "";
    if (lastFocused && lastFocused.isConnected) {
      try {
        lastFocused.focus({ preventScroll: true });
      } catch {}
    }
    lastFocused = null;
    modalItemId = null;
    selectedVariant = null;
    pendingVariant = null;
    try {
      const u = new URL(location.href);
      if (u.searchParams.has("item")) {
        u.searchParams.delete("item");
        u.searchParams.delete("ver");
        history.replaceState(null, "", u.pathname + u.search + u.hash);
      }
    } catch {}
  }

  /* ---------- calculadora ---------- */
  const calcDefaults = () => ({ china: 10, taxa: 0, spread: 0, intl: 150, icms: 17, regime: "fora", ...load(CALC_KEY, {}) });

  /* Encomenda fora do Remessa Conforme (padrao p/ redirecionador CSSBuy): II de 60%
     sobre produto + frete + ICMS "por dentro". Opcao Remessa Conforme e apenas referencia. */
  function landedCost({ price, china, taxa, spread = 0, intl, icms, regime = "fora" }, rate) {
    const effRate = rate * (1 + Math.max(0, Number(spread || 0)) / 100);
    const produto = price * effRate;
    const freteChina = china * effRate;
    const agente = ((price + china) * effRate * taxa) / 100;
    const base = produto + freteChina + intl;
    let ii = base * 0.6;
    if (regime === "remessa" && state.usdBrl && state.usdBrl > 0) {
      const baseUsd = base / state.usdBrl;
      ii = baseUsd <= 50 ? base * 0.2 : Math.max(0, base * 0.6 - 20 * state.usdBrl);
    }
    const icmsValor = ((base + ii) / (1 - icms / 100)) * (icms / 100);
    return { produto, freteChina, agente, intl, ii, icms: icmsValor, total: base + agente + ii + icmsValor, effRate, regime };
  }

  function calcHtml(price, freeShipping) {
    const d = calcDefaults();
    const field = (name, label, value) =>
      `<label>${label}<input type="number" min="0" step="any" data-calc="${name}" value="${esc(value)}" /></label>`;
    const icmsOpts = [17, 18, 19, 20, 20.5, 21, 22, 23];
    return `
      <div class="calc" id="calc">
        <div class="calc-fields">
          ${field("price", "Preço (¥)", price || "")}
          ${field("china", "Frete na China (¥)", freeShipping ? 0 : d.china)}
          ${field("intl", "Frete internacional (R$)", d.intl)}
          ${field("taxa", "Taxa do agente (%)", d.taxa)}
          ${field("spread", "Spread / PIX / IOF (%)", d.spread)}
          <label>ICMS do seu estado
            <select data-calc="icms">${icmsOpts.map((v) => `<option value="${v}"${Number(v) === Number(d.icms) ? " selected" : ""}>${String(v).replace(".", ",")}%</option>`).join("")}</select>
          </label>
          <label>Regime tributário
            <select data-calc="regime">
              <option value="fora"${d.regime !== "remessa" ? " selected" : ""}>Fora do Remessa (CSSBuy / padrão)</option>
              <option value="remessa"${d.regime === "remessa" ? " selected" : ""}>Remessa Conforme (referência)</option>
            </select>
          </label>
        </div>
        <table id="calc-result"></table>
        <p class="hint">Estimativa. Frete internacional, taxa do agente e spread/IOF dependem do meio de pagamento: confira no CSSBuy.
        O padrão usa 60% de Imposto de Importação + ICMS (redirecionador, fora do Remessa Conforme).
        A opção Remessa Conforme (20% até US$ 50; 60% − US$ 20 acima) é apenas comparativa e exige cotação do dólar.
        A Receita pode arbitrar outro valor; celular sem homologação da Anatel pode ser retido.</p>
      </div>`;
  }

  function updateCalc(persist) {
    const box = $("#calc");
    if (!box) return;
    const v = {};
    $$("[data-calc]", box).forEach((i) => {
      v[i.dataset.calc] = i.dataset.calc === "regime" ? i.value : num(i.value);
    });
    if (persist) {
      const d = calcDefaults();
      const keep = { china: d.china, taxa: v.taxa, spread: v.spread, intl: v.intl, icms: v.icms, regime: v.regime };
      // com frete gratis o campo vem 0: so grava o frete da China quando foi editado
      if (persist === "china") keep.china = v.china;
      save(CALC_KEY, keep);
    }
    const table = $("#calc-result", box);
    if (!state.cnyBrl) {
      table.innerHTML = `<tr><td>Cotação indisponível agora.</td></tr>`;
      return;
    }
    if (!v.price) {
      table.innerHTML = `<tr><td>Informe o preço em yuan.</td></tr>`;
      return;
    }
    const r = landedCost(v, state.cnyBrl);
    const iiLabel = r.regime === "remessa" && state.usdBrl ? "Imposto de Importação (Remessa)" : "Imposto de Importação (60%)";
    const rows = [
      ["Produto" + (v.spread ? ` (+${v.spread}% câmbio)` : ""), r.produto],
      ["Frete na China", r.freteChina], ["Frete internacional", r.intl],
      ["Taxa do agente", r.agente], [iiLabel, r.ii], [`ICMS (${String(v.icms).replace(".", ",")}%)`, r.icms],
    ];
    table.innerHTML =
      rows.map(([l, x]) => `<tr><td>${l}</td><td>${brl(x)}</td></tr>`).join("") +
      `<tr class="total"><td>Total no Brasil</td><td>${brl(r.total)}</td></tr>`;
  }

  /* ---------- galeria de fotos + detalhe ---------- */
  let gallery = { id: null, imgs: [], idx: 0 };
  let lightboxOpen = false;

  function galleryImgs(it) {
    const list = Array.isArray(it.imagens) && it.imagens.length ? it.imagens : it.imagem ? [it.imagem] : [];
    const seen = new Set();
    return list
      .map(httpsUrl)
      .filter((u) => u && !seen.has(u) && seen.add(u));
  }

  function galleryHtml(it) {
    const imgs = galleryImgs(it);
    if (!imgs.length) return `<div class="ph">🐟</div>`;
    const multi = imgs.length > 1;
    return `
      <div class="gallery" data-gallery>
        <div class="gallery-main">
          <img data-gallery-main src="${esc(imgUrl(imgs[0], 960))}" alt="" decoding="async" />
          ${multi ? `<button type="button" class="gallery-nav prev" data-gallery-nav="-1" aria-label="Foto anterior">‹</button>
          <button type="button" class="gallery-nav next" data-gallery-nav="1" aria-label="Próxima foto">›</button>
          <span class="gallery-count" data-gallery-count>1/${imgs.length}</span>` : ""}
          <button type="button" class="gallery-zoom" data-gallery-zoom aria-label="Ampliar foto">⤢</button>
        </div>
        ${multi ? `<div class="gallery-thumbs">${imgs
          .map((u, i) => `<button type="button" class="gallery-thumb${i === 0 ? " active" : ""}" data-gallery-thumb="${i}"><img src="${esc(imgUrl(u, 160))}" alt="" loading="lazy" decoding="async" /></button>`)
          .join("")}</div>` : ""}
      </div>`;
  }

  function initGallery(it) {
    gallery = { id: String(it.id), imgs: galleryImgs(it), idx: 0 };
    const note = $("#gallery-note");
    if (note) {
      note.hidden = gallery.imgs.length > 1;
      note.innerHTML =
        gallery.imgs.length > 1
          ? ""
          : `Carregando todas as fotos do anúncio…`;
    }
  }

  function setGallery(i) {
    if (!gallery.imgs.length) return;
    const n = gallery.imgs.length;
    gallery.idx = ((i % n) + n) % n;
    const main = $("[data-gallery-main]");
    if (main) main.src = imgUrl(gallery.imgs[gallery.idx], 960);
    const count = $("[data-gallery-count]");
    if (count) count.textContent = `${gallery.idx + 1}/${n}`;
    $$("[data-gallery-thumb]").forEach((b) =>
      b.classList.toggle("active", Number(b.dataset.galleryThumb) === gallery.idx)
    );
    // prefetch das vizinhas para a troca ficar instantanea
    if (!lightboxOpen && n > 1) {
      for (const d of [-1, 1]) {
        const im = new Image();
        im.src = imgUrl(gallery.imgs[(gallery.idx + d + n) % n], 960);
      }
    }
  }

  function openLightbox(i = gallery.idx) {
    if (!gallery.imgs.length) return;
    closeLightbox();
    setGallery(i);
    const el = document.createElement("div");
    el.className = "lightbox";
    el.id = "lightbox";
    el.innerHTML = `
      <button type="button" class="lightbox-close" data-lightbox-close aria-label="Fechar">×</button>
      <button type="button" class="lightbox-nav prev" data-lightbox-nav="-1" aria-label="Foto anterior">‹</button>
      <img src="${esc(imgUrl(gallery.imgs[gallery.idx], 1600))}" alt="" />
      <button type="button" class="lightbox-nav next" data-lightbox-nav="1" aria-label="Próxima foto">›</button>
      <span class="lightbox-count" data-lightbox-count>${gallery.idx + 1}/${gallery.imgs.length}</span>`;
    document.body.appendChild(el);
    lightboxOpen = true;
  }

  function closeLightbox() {
    const el = $("#lightbox");
    if (el) el.remove();
    lightboxOpen = false;
  }

  function lightboxNav(dir) {
    setGallery(gallery.idx + dir);
    const el = $("#lightbox");
    if (!el) return;
    $("img", el).src = imgUrl(gallery.imgs[gallery.idx], 1600);
    $("[data-lightbox-count]", el).textContent = `${gallery.idx + 1}/${gallery.imgs.length}`;
  }

  const detailPrefetch = new Set();
  async function prefetchDetail(id) {
    if (detailPrefetch.has(id)) return;
    const it = findItem(id);
    if (!it || it._detalheCarregado) return;
    detailPrefetch.add(id);
    try {
      const data = await api("/api/item", { id });
      const det = data.item || {};
      const merged = { ...it, ...det, _detalheCarregado: true };
      pool.set(String(id), merged);
    } catch {
      detailPrefetch.delete(id);
    }
  }

  async function loadDetail(it, token, force = false) {
    if (!it || (it._detalheCarregado && !force)) return;
    it._detalheCarregado = true;
    try {
      const data = await api("/api/item", { id: it.id });
      if (token !== modalToken) return;
      const det = data.item || {};
      const descAntes = cleanTitle(it.descricao || it.titulo);
      const merged = { ...it, ...det };
      pool.set(String(it.id), merged);
      // Atualiza descricao, tags, alertas e avaliacao caso a descricao completa revele novos sinais
      const descNova = cleanTitle(merged.descricao || merged.titulo);
      const descEl = $(".item-desc");
      if (descEl && descNova) descEl.textContent = descNova;
      const tagsEl = $("#item-tags-slot");
      if (tagsEl) {
        tagsEl.innerHTML =
          tagsHtml(merged, 12) +
          (merged.frete_gratis ? `<span class="tag tag-good">Frete grátis na China</span>` : "");
      }
      const alertEl = $("#item-alert-slot");
      if (alertEl) {
        const alerts = merged.alertas || [];
        const grave = alerts.some((a) => a.nivel !== "atencao");
        alertEl.innerHTML = alerts.length
          ? `<div class="alert-box${grave ? " grave" : ""}"><b>⚠ Atenção:</b> ${alerts.map((a) => esc(a.texto)).join(" · ")}. Pergunte antes de pagar.</div>`
          : "";
      }
      if (descNova && descNova !== descAntes) translateModal(merged, token);
      if (Array.isArray(det.versoes) && det.versoes.length) renderVariants(merged, token);
      renderSellerInfo(merged);
      if (det.imagens && det.imagens.length > gallery.imgs.length) {
        const media = $(".item-media");
        if (media) {
          media.innerHTML = galleryHtml(merged);
          initGallery(merged);
        }
      }
      const note = $("#gallery-note");
      if (note && Array.isArray(det.imagens)) {
        if (det.imagens.length > 1) {
          note.hidden = true;
        } else {
          note.hidden = false;
          note.innerHTML = `Este anúncio tem apenas 1 foto. <a href="${esc(goofishUrl(it.id))}" target="_blank" rel="noopener">Ver no Goofish ↗</a>`;
        }
      }
      if (det.seller_id) {
        const link = $("#contact-link");
        if (link)
          link.href = `https://www.goofish.com/im?itemId=${encodeURIComponent(it.id)}&peerUserId=${encodeURIComponent(det.seller_id)}`;
      }
      if (data.aviso && note) {
        note.hidden = false;
        note.textContent = data.aviso;
      }
    } catch {
      it._detalheCarregado = false;
      const note = $("#gallery-note");
      if (note) {
        note.hidden = false;
        note.innerHTML = `Não foi possível carregar a galeria agora. <button type="button" class="link-btn" data-gallery-retry>Tentar de novo</button>`;
      }
    }
  }

  function variantStore() {
    const v = load(VARIANT_KEY, {});
    return v && typeof v === "object" ? v : {};
  }

  function renderVariants(it, token) {
    const box = $("#variant-box");
    const chips = $("#variant-chips");
    const note = $("#variant-note");
    if (!box || !chips) return;
    const versoes = Array.isArray(it.versoes) ? it.versoes.filter((v) => v && v.rotulo) : [];
    if (!versoes.length) {
      box.hidden = true;
      chips.innerHTML = "";
      if (note) note.textContent = "";
      const acts = $("#variant-actions");
      if (acts) acts.hidden = true;
      return;
    }
    box.hidden = false;
    const saved = pendingVariant || variantStore()[String(it.id)];
    let idx = versoes.findIndex((v) => v.rotulo === saved);
    if (idx < 0 && saved) {
      const alvo = normCap(saved);
      idx = versoes.findIndex((v) => capsDoRotulo(v.rotulo).includes(alvo) || normCap(v.rotulo).includes(alvo));
    }
    chips.innerHTML = versoes
      .map(
        (v, i) =>
          `<button type="button" class="variant-chip${i === idx ? " active" : ""}" data-variant-index="${i}">${esc(v.rotulo)}${
            v.preco != null ? ` <b>¥ ${cny(v.preco)}</b>` : " <small>preço sob consulta</small>"
          }</button>`
      )
      .join("");
    if (idx >= 0) {
      selectVariant(idx, { silent: true });
      if (pendingVariant) pendingVariant = null;
    } else if (note) note.textContent = "Escolha a versão para atualizar preço, calculadora e recado para o CSSBuy.";
  }

  function selectVariant(index, opts = {}) {
    if (!modalItemId) return;
    const it = findItem(modalItemId);
    if (!it || !Array.isArray(it.versoes) || !it.versoes[index]) return;
    const v = it.versoes[index];
    selectedVariant = v;
    $$("[data-variant-index]").forEach((b) => b.classList.toggle("active", Number(b.dataset.variantIndex) === index));
    const preco = v.preco != null ? Number(v.preco) : Number(it.preco_cny || 0);
    const priceEl = $(".item-info .price");
    if (priceEl) priceEl.innerHTML = `<small>¥</small>${cny(preco)}`;
    const brlEl = $(".item-info .brl");
    if (brlEl && state.cnyBrl) brlEl.textContent = "≈ " + toBrl(preco) + " só o produto";
    const calcPrice = $('[data-calc="price"]');
    if (calcPrice) {
      calcPrice.value = preco;
      updateCalc(false);
    }
    const note = $("#variant-note");
    if (note) {
      note.textContent =
        (v.preco != null
          ? `Versão selecionada: ${v.rotulo} · ¥ ${cny(v.preco)} (preço citado no texto do anúncio — confirme com o vendedor).`
          : `Versão selecionada: ${v.rotulo} · preço não informado no texto — pergunte ao vendedor.`) +
        " O link do CSSBuy é sempre o mesmo do anúncio; a versão vai no recado/observação do pedido.";
    }
    const acts = $("#variant-actions");
    if (acts) {
      acts.hidden = false;
      const btn = $("[data-copy-variant]", acts);
      if (btn) btn.textContent = `Copiar link CSSBuy + recado ${v.rotulo}`;
    }
    const phrase = `【版本】要 ${v.rotulo} 版本${v.preco != null ? `（${Number(v.preco)} 元）` : ""}，请确认有货${v.preco == null ? "和价格" : ""}。`;
    const taNote = $("#note");
    if (taNote) {
      const lines = taNote.value.split("\n").filter((l) => l.trim() && !l.trim().startsWith("【版本】"));
      taNote.value = [phrase, ...lines].join("\n");
    }
    const contact = $("#contact-text");
    if (contact && (!contact.value.trim() || contact.value.startsWith("你好，我要 "))) {
      contact.value = `你好，我要 ${v.rotulo} 版本${v.preco != null ? `（${Number(v.preco)} 元）` : ""}，请问有现货吗？颜色有哪些？`;
    }
    const store = variantStore();
    store[String(it.id)] = v.rotulo;
    save(VARIANT_KEY, store);
    const buyBox = $("#buy-score-slot");
    if (buyBox) buyBox.innerHTML = buyScoreBoxHtml(it, preco);
    syncWatchlistSoon();
    if (!opts.silent) toast(`Versão ${v.rotulo} selecionada${v.preco != null ? " · ¥ " + cny(v.preco) : ""} — recado e calculadora atualizados`);
  }

  function renderSellerInfo(it) {
    const trustBox = $("#seller-trust-slot");
    if (trustBox) trustBox.innerHTML = sellerTrustBoxHtml(it);
    const buyBox = $("#buy-score-slot");
    const vPreco = selectedVariant && selectedVariant.preco != null ? Number(selectedVariant.preco) : null;
    if (buyBox) buyBox.innerHTML = buyScoreBoxHtml(it, vPreco);
    const box = $("#seller-section");
    if (!box) return;
    const itens = Array.isArray(it.vendedor_itens) ? it.vendedor_itens : [];
    const sid = String(it.seller_id || "").trim();
    if (!itens.length && !sid) {
      box.hidden = true;
      return;
    }
    box.hidden = false;
    const infoBox = $("#seller-info");
    if (infoBox) {
      infoBox.innerHTML = sid
        ? `<div class="row seller-actions">
            <button type="button" class="btn btn-yellow btn-sm" data-seller-catalog-open data-seller-id="${esc(sid)}">🏪 Ver catálogo completo do vendedor</button>
            <button type="button" class="btn btn-soft btn-sm" data-seller-import data-seller-id="${esc(sid)}">＋ Importar p/ catálogo local</button>
          </div>`
        : "";
    }
    remember(itens);
    const row = $("#seller-items");
    if (row) {
      row.hidden = !itens.length;
      row.innerHTML = itens.length ? itens.map(cardHtml).join("") : "";
      if (itens.length) translateCards(row);
    }
  }

  function shareItem(id) {
    const it = findItem(id) || {};
    const v = selectedVariant;
    const preco = v && v.preco != null ? Number(v.preco) : it.preco_cny != null ? Number(it.preco_cny) : null;
    const url = `${location.origin}${location.pathname}?item=${encodeURIComponent(id)}${
      v ? `&ver=${encodeURIComponent(v.rotulo)}` : ""
    }`;
    const texto = `${cleanTitle(it.titulo || "Anúncio no Xianyu")} — ${
      preco != null ? "¥" + cny(preco) : "preço a confirmar"
    }${v ? ` (${v.rotulo})` : ""}`;
    if (navigator.share) {
      navigator.share({ title: "Anúncio no Xianyu", text: texto, url }).catch(() => copyText(url, "Link do anúncio copiado!"));
    } else {
      copyText(`${texto}
${url}`, "Link do anúncio copiado!");
    }
  }

  async function maybeOpenDeepLink() {
    const p = new URLSearchParams(location.search);
    const iid = (p.get("item") || "").trim();
    const ver = (p.get("ver") || "").trim();
    if (!iid) return;
    try {
      openModal(`<h2>Carregando anúncio…</h2><p class="hint">Buscando fotos, versões e vendedor…</p>`, true);
      const data = await api("/api/item", { id: iid });
      const item = { ...(data.item || {}) };
      item.id = String(item.id || iid);
      remember([item]);
      pendingVariant = ver || null;
      openItem(item);
    } catch (e) {
      openModal(`<h2>Anúncio indisponível</h2><p class="hint">${esc(e.message)}</p>`, true);
    }
  }

  async function translateModal(it, token) {
    if (!state.autoTranslate) return;
    const box = $("#item-desc-pt");
    if (!box) return;
    const text = cleanTitle(it.descricao || it.titulo);
    if (!text) return;
    const cached = trGet(text);
    if (cached) {
      if (token === modalToken) {
        box.hidden = false;
        box.textContent = cached;
      }
      return;
    }
    try {
      const arr = await translateBatch([text]);
      const tr = arr && arr[0];
      if (token === modalToken && tr && tr !== text) {
        box.hidden = false;
        box.textContent = tr;
      }
    } catch {}
  }

  async function translateContactMessage(btn) {
    const ta = $("#contact-text");
    if (!ta || !ta.value.trim()) return toast("Escreva a mensagem em português primeiro");
    const old = btn.textContent;
    btn.disabled = true;
    btn.textContent = "Traduzindo...";
    try {
      const arr = await translateBatch([ta.value.trim()], "pt", "zh-CN");
      if (arr && arr[0]) {
        ta.value = arr[0];
        toast("Mensagem traduzida para chinês — revise antes de enviar");
      }
    } catch {
      toast("Não foi possível traduzir agora");
    } finally {
      btn.disabled = false;
      btn.textContent = old;
    }
  }

  function copyAsk(id) {
    if (!id) return;
    const ta = $("#contact-text");
    let pergunta = ta && ta.value.trim() ? ta.value.trim() : "";
    if (!pergunta) {
      pergunta = selectedVariant
        ? `你好，我要 ${selectedVariant.rotulo} 版本${selectedVariant.preco != null ? `（${Number(selectedVariant.preco)} 元）` : ""}，请问有现货吗？颜色有哪些？`
        : "你好，请问这个商品还在吗？可以发到巴西吗？";
    }
    const it = findItem(id) || {};
    const linhas = [
      "Olá! Quero comprar este anúncio pelo CSSBuy e preciso que o agente confirme com o vendedor:",
      `Link do anúncio no CSSBuy: ${cssbuyUrl(id)}`,
      `Link original (Goofish): ${goofishUrl(id)}`,
      `Pergunta ao vendedor (em chinês): ${pergunta}`,
    ];
    if (selectedVariant) {
      linhas.push(
        `Versão desejada: ${selectedVariant.rotulo}${selectedVariant.preco != null ? ` — ¥ ${cny(selectedVariant.preco)}` : ""}`
      );
    }
    if (it.loja) linhas.push(`Vendedor: ${it.loja}`);
    copyText(linhas.join("\n"), "Link + pergunta copiados! Cole no atendimento ou na observação do pedido do CSSBuy");
  }

  async function sendMessage(btn) {
    const ta = $("#contact-text");
    const hint = $("#contact-hint");
    const id = btn.dataset.id;
    const texto = ta ? ta.value.trim() : "";
    if (!texto) return toast("Escreva a mensagem primeiro");
    const it = findItem(id) || {};
    const old = btn.textContent;
    btn.disabled = true;
    btn.textContent = "Enviando...";
    try {
      const res = await fetch("/api/message", {
        method: "POST",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify({ id, seller_id: it.seller_id || "", texto }),
      });
      const data = await res.json().catch(() => ({}));
      if (res.ok && data.ok) {
        toast("Mensagem enviada ao vendedor!");
        if (ta) ta.value = "";
        if (hint) hint.textContent = "Mensagem enviada pelo Goofish.";
      } else if (data.error === "login_required") {
        if (hint) hint.textContent = data.detail || "Faça login com node goofish_login.js para enviar pelo app.";
        toast("Envio automático precisa de login — use “Abrir conversa”");
      } else {
        if (hint) hint.textContent = data.detail || data.error || "Falha ao enviar";
        toast(data.error || "Falha ao enviar");
      }
    } catch {
      toast("Erro de conexão ao enviar");
    } finally {
      btn.disabled = false;
      btn.textContent = old;
    }
  }

  /* ---------- anuncio ---------- */
  function openItem(it) {
    if (!it) return;
    pool.set(String(it.id), it);
    const id = String(it.id);
    modalItemId = id;
    selectedVariant = null;
    const title = cleanTitle(it.descricao || it.titulo);
    const alerts = it.alertas || [];
    const grave = alerts.some((a) => a.nivel !== "atencao");
    const saved = inList(id);
    const translate = `https://translate.google.com/?sl=zh-CN&tl=pt&op=translate&text=${encodeURIComponent(title)}`;

    const token = openModal(`
      <div class="item-grid">
        <div class="item-media-col">
          <div class="item-media gallery-box">${galleryHtml(it)}</div>
          <div class="gallery-note" id="gallery-note" hidden></div>
        </div>
        <div class="item-info">
          <div class="price-row">
            <span class="price"><small>¥</small>${cny(it.preco_cny)}</span>
            <span class="brl">${state.cnyBrl ? "≈ " + toBrl(it.preco_cny) + " só o produto" : ""}</span>
          </div>
          <div class="variant-box" id="variant-box" hidden>
            <span class="variant-label">Versão / capacidade</span>
            <div class="variant-chips" id="variant-chips"></div>
            <div class="variant-note" id="variant-note"></div>
            <div class="variant-actions" id="variant-actions" hidden>
              <button type="button" class="btn btn-yellow btn-sm" data-copy-variant>Copiar link CSSBuy + recado</button>
            </div>
          </div>
          <div class="seller"><span class="avatar">${esc((it.loja || "?").slice(0, 1).toUpperCase())}</span><span class="name">${esc(it.loja || "Vendedor não informado")}${it.cidade ? " · " + esc(it.cidade) : ""}</span></div>
          <div id="seller-trust-slot">${sellerTrustBoxHtml(it)}</div>
          <div id="buy-score-slot">${buyScoreBoxHtml(it)}</div>
          <div class="item-desc">${esc(title)}</div>
          <div class="item-desc-pt" id="item-desc-pt" hidden></div>
          <div class="tags" id="item-tags-slot">${tagsHtml(it, 12)}${it.frete_gratis ? `<span class="tag tag-good">Frete grátis na China</span>` : ""}</div>
          <div id="item-alert-slot">${alerts.length ? `<div class="alert-box${grave ? " grave" : ""}"><b>⚠ Atenção:</b> ${alerts.map((a) => esc(a.texto)).join(" · ")}. Pergunte antes de pagar.</div>` : ""}</div>
          <div id="ai-item-box" class="ai-box" hidden></div>
          <div class="buy-row">
            <a class="btn btn-yellow" href="${esc(cssbuyUrl(id))}" target="_blank" rel="noopener">Comprar no CSSBuy ↗</a>
            <button type="button" class="btn btn-dark${saved ? " on" : ""}" data-act="save" data-id="${esc(id)}" data-text="1">${saved ? "♥ Salvo" : "♡ Salvar"}</button>
          </div>
          <div class="copy-row">
            <button type="button" class="btn btn-soft btn-sm" data-act="copy" data-id="${esc(id)}" data-format="cssbuy">Copiar link CSSBuy</button>
            <button type="button" class="btn btn-soft btn-sm" data-act="copy" data-id="${esc(id)}" data-format="goofish">Copiar link Goofish</button>
            <button type="button" class="btn btn-soft btn-sm" data-act="copy" data-id="${esc(id)}" data-format="id">Copiar código</button>
            <button type="button" class="btn btn-soft btn-sm" data-copy-pt>Copiar título em PT</button>
            <button type="button" class="btn btn-soft btn-sm" data-toggle-desc title="Alterna entre chinês original e tradução">Ver só PT</button>
            <button type="button" class="btn btn-soft btn-sm" data-act="compare" data-id="${esc(id)}">⚖ Comparar</button>
            <button type="button" class="btn btn-soft btn-sm btn-ai" data-ai-analyze data-id="${esc(id)}" title="Resumo, riscos e perguntas ao vendedor gerados pela IA">✨ Analisar com IA</button>
            <button type="button" class="btn btn-soft btn-sm" data-share-item>Compartilhar</button>
            <a class="btn btn-soft btn-sm" href="${esc(goofishUrl(id))}" target="_blank" rel="noopener">Ver no Goofish ↗</a>
            <a class="btn btn-soft btn-sm" href="${esc(translate)}" target="_blank" rel="noopener">Traduzir ↗</a>
          </div>
          <div class="contact-wrap">
            <button type="button" class="btn btn-soft btn-sm" data-contact-toggle>💬 Falar com vendedor</button>
            <div class="contact-panel" id="contact-panel" hidden>
              <div class="contact-quick">
                <button type="button" class="tag" data-contact-template="你好，请问这个商品还在吗？">Ainda está disponível?</button>
                <button type="button" class="tag" data-contact-template="你好，可以小刀吗？">Aceita proposta?</button>
                <button type="button" class="tag" data-contact-template="请问可以包邮吗？">Tem frete grátis?</button>
              </div>
              <textarea id="contact-text" maxlength="500" placeholder="Mensagem para o vendedor (em chinês o vendedor entende melhor)..."></textarea>
              <div class="contact-actions">
                <button type="button" class="btn btn-yellow btn-sm" data-copy-ask data-id="${esc(id)}" title="Copia o link do anúncio + sua pergunta em chinês para colar no atendimento/observação do CSSBuy">📋 Copiar pergunta p/ CSSBuy</button>
                ${state.logged ? `<button type="button" class="btn btn-soft btn-sm" data-contact-send data-id="${esc(id)}">Enviar pelo Goofish</button>` : ""}
                <button type="button" class="btn btn-soft btn-sm" data-contact-translate title="Traduz sua mensagem em português para chinês">PT → 中文</button>
                <a class="btn btn-soft btn-sm" id="contact-link" href="${esc(
                  it.seller_id
                    ? `https://www.goofish.com/im?itemId=${encodeURIComponent(id)}&peerUserId=${encodeURIComponent(it.seller_id)}`
                    : goofishUrl(id)
                )}" target="_blank" rel="noopener">Abrir no Goofish ↗</a>
              </div>
              <p class="hint" id="contact-hint">${
                state.logged
                  ? "Com login, dá para enviar direto pelo Goofish ou abrir a conversa. O botão do CSSBuy também funciona."
                  : "Sem conta no Xianyu: escreva a pergunta (ou use um atalho), clique em <b>PT → 中文</b> se precisar e use <b>Copiar pergunta p/ CSSBuy</b>. O CSSBuy (Buy For Me, atendimento ou observação do pedido) fala com o vendedor em chinês por você."
              }</p>
            </div>
          </div>
          <div class="link-box">Para colar na busca do CSSBuy: <code>${esc(goofishUrl(id))}</code></div>
        </div>
      </div>
      <div id="seller-section" hidden>
        <h3>Vendedor · anúncios</h3>
        <div class="seller-info" id="seller-info"></div>
        <div id="seller-items" class="similar-row"></div>
      </div>
      <h3>Quanto chega no Brasil</h3>
      ${calcHtml(it.preco_cny, it.frete_gratis)}
      <h3>Recado para o agente (em chinês)</h3>
      <div class="questions">
        ${QUESTIONS.map(([zh, pt], i) => `<label><input type="checkbox" data-question="${i}" />${esc(pt)}</label>`).join("")}
        <textarea id="note" placeholder="Marque as perguntas. O texto em chinês aparece aqui para você colar na observação do pedido no CSSBuy." aria-label="Recado em chinês"></textarea>
        <div class="row">
          <button type="button" class="btn btn-yellow btn-sm" data-new-item-questions>✓ Perguntas p/ item novo</button>
          <button type="button" class="btn btn-soft btn-sm" data-copy-note>Copiar recado</button>
        </div>
      </div>
      <h3>Similares</h3>
      <div id="similar"><p class="hint">Procurando anúncios parecidos…</p><div class="similar-row">${skeletons(4)}</div></div>`);
    updateCalc(false);
    renderVariants(it, token);
    renderSellerInfo(it);
    initGallery(it);
    loadDetail(it, token);
    loadSimilar(it, token);
    translateModal(it, token);
  }

  const similarCache = new Map();
  async function loadSimilar(it, token) {
    const id = String(it.id);
    try {
      let data = similarCache.get(id);
      if (!data) {
        data = await api("/api/similar", {
          id, title: it.descricao || it.titulo || "", price: it.preco_cny || 0, limit: 36,
        });
        if (data.itens.length) similarCache.set(id, data);
      }
      if (token !== modalToken) return;
      const items = remember(data.itens || []);
      const source = data.fonte === "goofish" ? "recomendação oficial do Goofish" : "busca por variações do modelo";
      $("#similar").innerHTML = items.length
        ? `<p class="hint">${items.length} anúncios · ${source}</p><div class="similar-row">${items.map(cardHtml).join("")}</div>`
        : `<p class="hint">Nenhum anúncio parecido encontrado.</p>`;
      translateCards($("#similar"));
    } catch (e) {
      if (token !== modalToken) return;
      $("#similar").innerHTML = `<p class="hint">Não foi possível carregar: ${esc(e.message)}</p><button type="button" class="btn btn-soft btn-sm" data-similar-retry="${esc(id)}">Tentar de novo</button>`;
    }
  }

  /* ---------- colar link ---------- */
  function looksLikeLink(text) {
    return /https?:\/\/|fleamarket:|goofish\.com|cssbuy\.com|tb\.cn\//i.test(text) || /^\s*\d{11,20}\s*$/.test(text);
  }

  function openPaste(value = "", message = "") {
    openModal(
      `<h2>Colar link ou código</h2>
       <form class="paste-big" data-paste-form>
         <input type="text" value="${esc(value)}" placeholder="Link do Goofish, do app (m.tb.cn), do CSSBuy ou código" aria-label="Link ou código" />
         <button type="submit">Converter</button>
       </form>
       <p class="hint">${esc(message || "No app do Xianyu use Compartilhar → Copiar link e cole o texto inteiro aqui.")}</p>`,
      true
    );
    $("[data-paste-form] input").focus();
  }

  async function convert(text) {
    closeSuggest();
    const token = openModal(`<h2>Lendo o link…</h2>`, true);
    try {
      const data = await api("/api/link", { texto: text });
      if (token !== modalToken) return;
      const id = data.id;
      if (data.item) return openItem(data.item);
      openModal(
        `<h2>Pronto para o CSSBuy</h2>
         <p>Código do anúncio: <code>${esc(id)}</code></p>
         <div class="buy-row">
           <a class="btn btn-yellow" href="${esc(data.url_cssbuy)}" target="_blank" rel="noopener">Comprar no CSSBuy ↗</a>
           <a class="btn btn-soft" href="${esc(data.url_goofish)}" target="_blank" rel="noopener">Ver no Goofish ↗</a>
         </div>
         <div class="copy-row">
           <button type="button" class="btn btn-soft btn-sm" data-act="copy" data-id="${esc(id)}" data-format="cssbuy">Copiar link CSSBuy</button>
           <button type="button" class="btn btn-soft btn-sm" data-act="copy" data-id="${esc(id)}" data-format="goofish">Copiar link Goofish</button>
           <button type="button" class="btn btn-soft btn-sm" data-act="copy" data-id="${esc(id)}" data-format="id">Copiar código</button>
         </div>
         <h3>Quanto chega no Brasil</h3>${calcHtml("", false)}`,
        true
      );
      updateCalc(false);
    } catch (e) {
      if (token !== modalToken) return;
      openPaste(text, e.message);
    }
  }

  /* ---------- lista, calculadora, ajuda ---------- */
  /* ---------- comparador ---------- */
  function syncCompareButtons() {
    $$("[data-act='compare']").forEach((b) => {
      const on = compareIds.includes(String(b.dataset.id));
      b.classList.toggle("on", on);
      if (b.classList.contains("btn")) b.textContent = on ? "⚖ Na comparação" : "⚖ Comparar";
    });
  }

  function toggleCompare(id) {
    id = String(id || "");
    if (!id) return;
    const idx = compareIds.indexOf(id);
    if (idx >= 0) compareIds.splice(idx, 1);
    else {
      if (compareIds.length >= 4) return toast("Máximo de 4 anúncios no comparador");
      if (!findItem(id) && !pool.get(id)) return;
      compareIds.push(id);
    }
    save(COMPARE_KEY, compareIds);
    syncCompareButtons();
    renderCompareBar();
    toast(idx >= 0 ? "Removido da comparação" : "Adicionado à comparação");
  }

  function renderCompareBar() {
    const bar = $("#compare-bar");
    if (!bar) return;
    if (!compareIds.length) {
      bar.hidden = true;
      bar.innerHTML = "";
      return;
    }
    bar.hidden = false;
    bar.innerHTML = `<span>⚖ Comparar (${compareIds.length})</span>
      <button type="button" class="btn btn-yellow btn-sm" data-open-compare>Abrir comparador</button>
      <button type="button" class="btn btn-soft btn-sm" data-clear-compare>Limpar</button>`;
  }

  async function openCompare() {
    if (compareIds.length < 2) return toast("Adicione pelo menos 2 anúncios para comparar");
    const token = openModal(`<h2>Comparando ${compareIds.length} anúncios…</h2><p class="hint">Buscando fotos, versões e vendedor…</p>`, false);
    const items = await Promise.all(
      compareIds.map(async (id) => {
        const base = findItem(id) || { id, titulo: "", preco_cny: null };
        try {
          const data = await api("/api/item", { id });
          const merged = { ...base, ...(data.item || {}) };
          merged.id = String(merged.id || id);
          pool.set(String(id), merged);
          return merged;
        } catch {
          return base;
        }
      })
    );
    if (token !== modalToken) return;
    compareCurrent = items;
    const cell = (it) => {
      const titulo = cleanTitle(it.titulo || it.descricao || "");
      const versoes = Array.isArray(it.versoes) ? it.versoes : [];
      const escolhida = variantStore()[String(it.id)] || "";
      const v1 = versoes.find((v) => /1\s*TB|1\s*T/i.test(v.rotulo) && v.preco != null);
      const linhas = versoes.length
        ? versoes
            .map(
              (v) =>
                `<span class="tag ${v.rotulo === escolhida ? "tag-good" : ""}">${esc(v.rotulo)}${
                  v.preco != null ? ` ¥${cny(v.preco)}` : ""
                }</span>`
            )
            .join("")
        : "—";
      const alertas = (it.alertas || []).map((a) => a.texto).join(" · ") || "—";
      const selos = [
        it.condicao ? condLabel(it.condicao) : "",
        it.daigou ? "Daigou" + (it.daigou_origem ? " · " + it.daigou_origem : "") : "",
        ...(it.destaques || []),
      ]
        .filter(Boolean)
        .join(" · ") || "—";
      return `<td>
        <div class="cmp-head">
          ${it.imagem ? `<img src="${esc(imgUrl(it.imagem, 240))}" alt="" loading="lazy" />` : `<div class="ph">🐟</div>`}
          <b class="cmp-title">${esc(titulo)}</b>
        </div>
        <div class="cmp-price"><span class="price"><small>¥</small>${it.preco_cny != null ? cny(it.preco_cny) : "—"}</span>
          ${v1 ? `<span class="tag tag-ver">1TB ¥${cny(v1.preco)}</span>` : ""}</div>
        <div class="tags">${linhas}</div>
        <div class="cmp-row"><span>Selos:</span> ${esc(selos)}</div>
        <div class="cmp-row"><span>Custo no BR (est.):</span> ${(() => {
          const r = estLandedBrl(it, it.preco_cny);
          if (!r) return "—";
          const ec = brPrice > 0 ? (brPrice >= r.total ? ` <span class="save-pos">-${brl(brPrice - r.total)}</span>` : ` <span class="save-neg">+${brl(r.total - brPrice)}</span>`) : "";
          return `<b>${brl(r.total)}</b>${ec}`;
        })()}</div>
        <div class="cmp-row"><span>Compra:</span> ${(() => {
          const c = scoreCompra(it, it.preco_cny, false);
          const tip = [c.rotulo + ` (${c.score}/100)`, ...(c.motivos || [])].join(" · ");
          return `<span class="buy-score-pill buy-${esc(c.nivel)}" title="${esc(tip)}">★ ${c.score}</span>`;
        })()}</div>
        ${(it.specs || []).length ? `<div class="cmp-row"><span>Specs:</span> ${esc((it.specs || []).join(" · "))}</div>` : ""}
        <div class="cmp-row"><span>Vendedor:</span> ${esc(it.loja || "—")}${it.cidade ? " · " + esc(it.cidade) : ""}</div>
        <div class="cmp-row"><span>Reputação:</span> ${(() => {
          const ts = trustSummary(it);
          if (!ts || !ts.cf || ts.cf.score == null) return "—";
          const { info, cf } = ts;
          const parts = [`${cf.score}/100 (${cf.rotulo})`];
          if (info.vendidos != null) parts.push(`${info.vendidos} vend.`);
          if (info.avaliacao_pct != null) parts.push(`${info.avaliacao_pct}% pos.`);
          if (info.av_ruins) parts.push(`${info.av_ruins} ruins`);
          return `<span class="trust-pill trust-${esc(cf.nivel)}">${esc(parts.join(" · "))}</span>`;
        })()}</div>
        <div class="cmp-row"><span>Alertas:</span> ${esc(alertas)}</div>
        <div class="copy-row">
          <a class="btn btn-yellow btn-sm" href="${esc(cssbuyUrl(it.id))}" target="_blank" rel="noopener">CSSBuy ↗</a>
          <a class="btn btn-soft btn-sm" href="${esc(goofishUrl(it.id))}" target="_blank" rel="noopener">Goofish ↗</a>
          <button type="button" class="btn btn-soft btn-sm" data-compare-remove="${esc(it.id)}">Remover</button>
        </div>
      </td>`;
    };
    openModal(
      `<h2>Comparar anúncios</h2>
       <div class="compare-wrap"><table class="compare-table"><tbody>
         <tr>${items.map(cell).join("")}</tr>
       </tbody></table></div>
       <div id="ai-compare-box" class="ai-box" hidden></div>
       <div class="row">
         <button type="button" class="btn btn-yellow" data-export-compare>Baixar comparação (CSV)</button>
         <button type="button" class="btn btn-ai" data-ai-compare>✨ Comparar com IA</button>
         <button type="button" class="btn btn-soft" data-clear-compare>Limpar comparador</button>
       </div>
       <p class="hint">Dica: escolha a versão no anúncio (ex.: 1TB) antes de comparar — o preço da versão aparece nos selos.</p>`,
      false
    );
    // re-render after openModal increments token
  }

  function exportCompareCsv() {
    const cell = (v) => {
      let x = String(v ?? "");
      if (/^[=+\-@\t]/.test(x)) x = "'" + x;
      return `"${x.replace(/"/g, '""')}"`;
    };
    const rows = [["codigo", "titulo", "preco_base_cny", "custo_br_est", "score_compra", "specs", "versoes", "condicao", "selos", "vendedor", "reputacao_score", "vendidos", "avaliacao_pct", "cidade", "alertas", "goofish", "cssbuy"]];
    for (const it of compareCurrent) {
      const vers = (it.versoes || []).map((v) => `${v.rotulo}${v.preco != null ? "=" + v.preco : ""}`).join(" | ");
      const vinfo = it.vendedor_info || {};
      const rBr = estLandedBrl(it, it.preco_cny);
      const sc = scoreCompra(it, it.preco_cny, false);
      rows.push([
        it.id, cleanTitle(it.titulo || ""), it.preco_cny,
        rBr ? rBr.total.toFixed(2) : "",
        sc && sc.score != null ? sc.score : "",
        (it.specs || []).join(" | "),
        vers, it.condicao || "",
        (it.destaques || []).join(" | "), it.loja || "",
        vinfo.confiabilidade && vinfo.confiabilidade.score != null ? vinfo.confiabilidade.score : "",
        vinfo.vendidos != null ? vinfo.vendidos : "",
        vinfo.avaliacao_pct != null ? vinfo.avaliacao_pct : "",
        it.cidade || "",
        (it.alertas || []).map((a) => a.texto).join(" | "),
        goofishUrl(it.id), cssbuyUrl(it.id),
      ]);
    }
    const blob = new Blob(["\ufeff" + rows.map((r) => r.map(cell).join(",")).join("\r\n")], { type: "text/csv;charset=utf-8" });
    const a = document.createElement("a");
    a.href = URL.createObjectURL(blob);
    a.download = "comparacao-xianyu.csv";
    a.click();
    setTimeout(() => URL.revokeObjectURL(a.href), 1000);
    toast("CSV da comparação baixado!");
  }

  /* ---------- monitor de precos / alertas ---------- */
  function getHist() {
    const h = load(HIST_KEY, {});
    return h && typeof h === "object" ? h : {};
  }
  function pushHist(id, preco) {
    if (preco == null || isNaN(Number(preco))) return;
    const h = getHist();
    const arr = Array.isArray(h[id]) ? h[id] : [];
    arr.push({ ts: Date.now(), p: Number(preco) });
    h[id] = arr.slice(-40);
    save(HIST_KEY, h);
  }
  function sparkline(points) {
    const vals = (points || []).map((x) => Number(x.p)).filter((v) => !isNaN(v));
    if (vals.length < 2) return "";
    const min = Math.min(...vals), max = Math.max(...vals), span = max - min || 1;
    const pts = vals
      .map((v, i) => `${(i / (vals.length - 1)) * 76 + 2},${22 - ((v - min) / span) * 20}`)
      .join(" ");
    return `<svg class="spark" viewBox="0 0 80 24" aria-hidden="true"><polyline points="${pts}" fill="none" stroke="currentColor" stroke-width="2" stroke-linecap="round" stroke-linejoin="round"/></svg>`;
  }
  function watchCfg() {
    const c = load(WATCH_CFG_KEY, {});
    return { auto: c.auto !== false, webhook: c.webhook || "" };
  }
  function saveWatchCfg(patch) {
    save(WATCH_CFG_KEY, { ...watchCfg(), ...patch });
    syncWatchlistSoon();
  }
  let watchTimer = null;
  function syncWatchlistSoon() {
    clearTimeout(watchTimer);
    watchTimer = setTimeout(syncWatchlist, 600);
  }
  async function syncWatchlist() {
    const cfg = watchCfg();
    const vs = variantStore();
    const items = getList().map((x) => {
      const rot = vs[String(x.id)] || "";
      let precoVar = null;
      if (rot && Array.isArray(x.versoes)) {
        const v = x.versoes.find((y) => y.rotulo === rot);
        if (v && v.preco != null) precoVar = Number(v.preco);
      }
      return {
        id: x.id, titulo: x.titulo, rotulo: rot,
        preco: precoVar != null ? precoVar : x.preco_cny,
        preco_base: x.preco_cny, preco_versao: precoVar,
        versoes: x.versoes || [], loja: x.loja, imagem: x.imagem, condicao: x.condicao,
      };
    });
    try {
      await fetch("/api/watchlist", {
        method: "POST", headers: { "Content-Type": "application/json" },
        body: JSON.stringify({ itens: items, webhook: cfg.webhook }),
      });
    } catch {}
  }
  const nowSec = () => Math.floor(Date.now() / 1000);
  const normSeenSec = (v) => {
    const n = Number(v) || 0;
    return n > 1e11 ? Math.floor(n / 1000) : n;
  };
  function notifyAlert(texto) {
    try {
      if ("Notification" in window && Notification.permission === "granted") {
        new Notification("Xianyu BR — alerta de preço", { body: texto, icon: "/icon-192.png" });
      }
    } catch {}
  }
  async function checkPrices(silent = false) {
    const list = getList();
    if (!list.length) return toast("Sua lista está vazia");
    if (!silent) {
      if ("Notification" in window && Notification.permission === "default") Notification.requestPermission().catch(() => {});
      toast("Verificando preços… pode levar alguns segundos");
    }
    await syncWatchlist();
    let data;
    try {
      const res = await fetch("/api/watchlist", {
        method: "POST", headers: { "Content-Type": "application/json" },
        body: JSON.stringify({ acao: "check" }),
      });
      data = await res.json();
      if (!res.ok || data.error) throw new Error(data.error || "erro");
    } catch (e) {
      if (!silent) toast("Falha ao verificar: " + e.message);
      return;
    }
    const byId = new Map((data.resultados || []).map((r) => [String(r.id), r]));
    let baixou = 0, alerts = 0;
    const nova = getList().map((x) => {
      const r = byId.get(String(x.id));
      if (!r) return x;
      const upd = { ...x, status_preco: r.status, tipo_preco: r.tipo, msg_preco: r.mensagem || "", verificado_em: Date.now() };
      if (r.status === "ok") {
        if (r.preco != null) {
          pushHist(x.id, r.preco);
          upd.preco_var = r.preco;
        }
        if (r.preco_base != null) upd.preco_cny = r.preco_base;
        if (Array.isArray(r.versoes)) upd.versoes = r.versoes;
        if (r.tipo === "baixou") baixou++;
        if (r.tipo && r.tipo !== "ok") alerts++;
      } else alerts++;
      return upd;
    });
    save(LIST_KEY, nova);
    renderCount();
    save(SEEN_KEY, Math.max(nowSec(), ...(data.alertas || []).map((a) => normSeenSec(a.ts))));
    for (const a of data.alertas || []) {
      if (!silent) toast(a.texto);
      notifyAlert(a.texto);
    }
    if (!silent) openList();
  }
  async function pollWatchAlerts() {
    try {
      const res = await fetch("/api/watchlist");
      const data = await res.json();
      const alerts = data.alertas || [];
      const seen = normSeenSec(load(SEEN_KEY, 0));
      const novos = alerts.filter((a) => normSeenSec(a.ts) > seen);
      if (novos.length) {
        save(SEEN_KEY, Math.max(...novos.map((a) => normSeenSec(a.ts))));
        for (const a of novos.slice(0, 3).reverse()) {
          toast(a.texto);
          notifyAlert(a.texto);
        }
      }
    } catch {}
  }

  /* ---------- backup ---------- */
  const BACKUP_KEYS = [LIST_KEY, VARIANT_KEY, CALC_KEY, BR_PRICE_KEY, PREF_KEY, PAGE_KEY, TR_PREF_KEY, RECENT_KEY, COMPARE_KEY, HIST_KEY, WATCH_CFG_KEY];
  function exportBackup() {
    const dados = {};
    for (const k of BACKUP_KEYS) dados[k] = load(k, null);
    const obj = { app: "goofish-br", versao: 1, exportado_em: new Date().toISOString(), dados };
    const blob = new Blob([JSON.stringify(obj, null, 2)], { type: "application/json" });
    const a = document.createElement("a");
    a.href = URL.createObjectURL(blob);
    a.download = `goofish-br-backup-${new Date().toISOString().slice(0, 10)}.json`;
    a.click();
    setTimeout(() => URL.revokeObjectURL(a.href), 1000);
    toast("Backup exportado!");
  }
  async function importBackupFile(file) {
    if (!file) return;
    try {
      const txt = await file.text();
      const obj = JSON.parse(txt);
      if (!obj || obj.app !== "goofish-br" || !obj.dados || typeof obj.dados !== "object") {
        throw new Error("Arquivo de backup inválido");
      }
      for (const k of BACKUP_KEYS) if (k in obj.dados && obj.dados[k] !== null) save(k, obj.dados[k]);
      state.pageSize = Number(load(PAGE_KEY, 24)) || 24;
      if (!PAGE_SIZES.includes(state.pageSize)) state.pageSize = 24;
      state.autoTranslate = load(TR_PREF_KEY, true) !== false;
      trCache = null;
      compareIds = load(COMPARE_KEY, []);
      if (els.pageSize) els.pageSize.value = String(state.pageSize);
      if (els.autoTranslate) els.autoTranslate.checked = state.autoTranslate;
      renderCount();
      renderHot();
      renderCompareBar();
      syncCompareButtons();
      syncWatchlistSoon();
      toast("Backup importado com sucesso!");
      openList();
    } catch (e) {
      toast("Falha ao importar: " + e.message);
    }
  }

  /* ---------- busca por imagem ---------- */
  function resizeImageFile(file, maxSide = 900) {
    return new Promise((resolve, reject) => {
      const reader = new FileReader();
      reader.onerror = () => reject(new Error("Não consegui ler o arquivo"));
      reader.onload = () => {
        const img = new Image();
        img.onerror = () => reject(new Error("Arquivo não é uma imagem válida"));
        img.onload = () => {
          const scale = Math.min(1, maxSide / Math.max(img.width, img.height));
          const w = Math.max(1, Math.round(img.width * scale));
          const h = Math.max(1, Math.round(img.height * scale));
          const canvas = document.createElement("canvas");
          canvas.width = w;
          canvas.height = h;
          canvas.getContext("2d").drawImage(img, 0, 0, w, h);
          resolve(canvas.toDataURL("image/jpeg", 0.82));
        };
        img.src = reader.result;
      };
      reader.readAsDataURL(file);
    });
  }
  function openImageSearch() {
    openModal(
      `<h2>Buscar por imagem</h2>
       <div class="img-search-box">
         <input type="file" id="img-file" accept="image/*" />
         <div class="row">
           <input type="text" id="img-url" placeholder="ou cole a URL de uma imagem (https://...)" />
           <button type="button" class="btn btn-yellow btn-sm" data-run-image>Buscar</button>
         </div>
         <p class="hint">A imagem é redimensionada e enviada ao Hubbuy para procurar anúncios parecidos no Xianyu. Se o provedor não retornar resultados, use a busca por texto.</p>
         <div id="img-preview"></div>
       </div>`,
      true
    );
    const file = $("#img-file");
    file?.addEventListener("change", async () => {
      if (!file.files[0]) return;
      try {
        const dataUrl = await resizeImageFile(file.files[0]);
        const prev = $("#img-preview");
        if (prev) {
          prev.innerHTML = `<img src="${dataUrl}" alt="prévia" class="img-preview" />`;
          prev.dataset.dataUrl = dataUrl;
        }
      } catch (e) {
        toast(e.message);
      }
    });
  }
  async function runImageSearch() {
    const preview = $("#img-preview");
    const url = ($("#img-url")?.value || "").trim();
    const dataUrl = preview?.dataset.dataUrl || "";
    if (!url && !dataUrl) return toast("Escolha uma imagem ou cole a URL");
    const token = openModal(`<h2>Buscando por imagem…</h2><p class="hint">Consultando o Xianyu pelo Hubbuy…</p>`, true);
    try {
      const res = await fetch("/api/image-search", {
        method: "POST", headers: { "Content-Type": "application/json" },
        body: JSON.stringify(url ? { imageUrl: url } : { imageBase64: dataUrl }),
      });
      const data = await res.json().catch(() => ({}));
      if (token !== modalToken) return;
      if (!res.ok || data.error) throw new Error(data.error || "Erro na busca");
      const items = remember(data.itens || []);
      if (!items.length) {
        openModal(
          `<h2>Sem resultados por imagem</h2><p class="hint">${esc(data.aviso || "Nenhum anúncio parecido encontrado.")}</p><button type="button" class="btn btn-yellow btn-sm" id="img-try-again">Tentar outra imagem</button>`,
          true
        );
        $("#img-try-again")?.addEventListener("click", openImageSearch);
        return;
      }
      const rtoken = openModal(
        `<h2>Resultados da busca por imagem</h2>
         <p class="hint">${items.length} anúncio(s) parecidos · clique num card para abrir, ver o vendedor e copiar o link do CSSBuy.</p>
         <div class="grid">${items.map(cardHtml).join("")}</div>`,
        false
      );
      if (rtoken === modalToken) {
        syncCompareButtons();
        translateCards($("#modal-body"));
      }
    } catch (e) {
      if (token !== modalToken) return;
      openModal(
        `<h2>Não foi possível buscar por imagem</h2><p class="hint">${esc(e.message)}</p><button type="button" class="btn btn-yellow btn-sm" id="img-try-again">Tentar outra imagem</button>`,
        true
      );
      $("#img-try-again")?.addEventListener("click", openImageSearch);
    }
  }

  function openList() {
    const list = getList();
    const format = copyFormat();
    const cfg = watchCfg();
    const hist = getHist();
    const vs = variantStore();
    let totalCny = 0;
    const linhas = list.map((x) => {
      const rot = vs[String(x.id)] || "";
      const vers = Array.isArray(x.versoes) ? x.versoes : [];
      const v = rot ? vers.find((y) => y.rotulo === rot) : null;
      const precoShow = v && v.preco != null ? Number(v.preco) : x.preco_var != null ? Number(x.preco_var) : Number(x.preco_cny || 0);
      totalCny += precoShow;
      let status = "";
      if (x.tipo_preco === "baixou") status = `<span class="tag tag-good">⬇ ${esc(x.msg_preco || "baixou")}</span>`;
      else if (x.tipo_preco === "subiu") status = `<span class="tag tag-atencao">⬆ ${esc(x.msg_preco || "subiu")}</span>`;
      else if (x.tipo_preco === "versao") status = `<span class="tag tag-good">${esc(x.msg_preco || "versão disponível")}</span>`;
      else if (x.status_preco === "removido") status = `<span class="tag tag-nao_venda">❌ removido</span>`;
      else if (x.status_preco === "erro") status = `<span class="tag tag-atencao">⚠ falha ao verificar</span>`;
      const spark = sparkline(hist[String(x.id)]);
      return `
         <div class="list-item">
           ${x.imagem ? `<img src="${esc(imgUrl(x.imagem, 160))}" alt="" loading="lazy" decoding="async" />` : `<div class="ph">🐟</div>`}
           <div class="info" data-act="open" data-id="${esc(x.id)}">
             <div class="t">${esc(cleanTitle(x.titulo))}</div>
             <span class="price"><small>¥</small>${cny(precoShow)}</span> <span class="brl">${esc(state.cnyBrl ? toBrl(precoShow) : "")}</span>
             ${rot ? `<span class="tag tag-ver">${esc(rot)}</span>` : ""}
             ${spark ? `<span class="spark-wrap" title="Histórico de preços">${spark}</span>` : ""}
             ${status}
           </div>
           <button type="button" class="btn btn-soft btn-sm" data-act="copy" data-id="${esc(x.id)}">Copiar</button>
           <button type="button" class="btn btn-soft btn-sm" data-remove="${esc(x.id)}" aria-label="Remover">×</button>
         </div>`;
    }).join("");
    openModal(
      `<h2>Minha lista</h2>
       ${list.length ? "" : `<p class="hint">Toque em ♡ num anúncio para guardar e comparar aqui.</p>`}
       ${linhas}
       ${list.length ? `
         <div class="list-total"><span>${list.length} item(ns)</span><span>¥ ${cny(totalCny)} ${state.cnyBrl ? "≈ " + toBrl(totalCny) : ""} (só produtos)</span></div>
         <div class="row">
           <button type="button" class="btn btn-yellow" data-check-prices>🔍 Verificar preços agora</button>
           <button type="button" class="btn btn-soft" data-copy-all>Copiar todos os links</button>
           <button type="button" class="btn btn-soft" data-export>Baixar planilha (CSV)</button>
           ${compareIds.length >= 2 ? `<button type="button" class="btn btn-soft" data-open-compare>⚖ Comparar (${compareIds.length})</button>` : ""}
           <button type="button" class="btn btn-soft" data-clear-list>Limpar</button>
         </div>
         <div id="clear-list-confirm" class="confirm-bar" hidden>
           <span>Apagar todos os itens da lista?</span>
           <span>
             <button type="button" class="btn btn-yellow btn-sm" data-clear-list-yes>Apagar tudo</button>
             <button type="button" class="btn btn-soft btn-sm" data-clear-list-no>Cancelar</button>
           </span>
         </div>
         <div class="watch-cfg">
           <label class="check-row-item"><input type="checkbox" id="watch-auto"${cfg.auto ? " checked" : ""} /> Monitorar preços e alertas de busca automaticamente no servidor</label>
           <label class="check-row-item"><input type="checkbox" id="watch-digest" /> Digest diário automático dos melhores anúncios (webhook — 24h)</label>
           <input type="text" id="watch-webhook" value="${esc(cfg.webhook)}" placeholder="Webhook opcional p/ alertas: ntfy, Discord ou Telegram (https://...)" />
         </div>
         <div class="row">
           <button type="button" class="btn btn-yellow btn-sm" data-send-digest title="Envia (ou copia) os 5 melhores anúncios do catálogo local/watchlist">📤 Enviar resumo agora</button>
           <button type="button" class="btn btn-soft btn-sm" data-export-backup>Exportar backup (JSON)</button>
           <button type="button" class="btn btn-soft btn-sm" data-import-backup>Importar backup</button>
           <input type="file" id="import-backup" accept=".json,application/json" hidden />
         </div>` : `<div class="row"><button type="button" class="btn btn-yellow btn-sm" data-send-digest title="Envia (ou copia) os 5 melhores anúncios do catálogo local/watchlist">📤 Enviar resumo agora</button><button type="button" class="btn btn-soft btn-sm" data-export-backup>Exportar backup (JSON)</button><button type="button" class="btn btn-soft btn-sm" data-import-backup>Importar backup</button><input type="file" id="import-backup" accept=".json,application/json" hidden /></div>`}
       <div id="saved-searches-box" class="saved-searches"></div>
       <p class="hint row">O botão “Copiar” copia:
         <select data-format-pref aria-label="Formato ao copiar">
           ${Object.entries(FORMAT_NAME).map(([k, v]) => `<option value="${k}"${k === format ? " selected" : ""}>${v}</option>`).join("")}
         </select></p>`,
      true
    );
    loadSavedSearches();
    translateListTitles();
  }

  async function translateListTitles() {
    if (!state.autoTranslate) return;
    const elsT = $$("#modal-body .list-item .t");
    if (!elsT.length) return;
    const texts = elsT.map((el) => el.textContent.trim());
    try {
      const trs = await translateBatch(texts);
      elsT.forEach((el, i) => {
        const tr = trs[i];
        if (tr && tr !== texts[i] && el.isConnected) {
          el.title = texts[i];
          el.textContent = tr;
        }
      });
    } catch {}
  }

  function openSaveSearchAlert() {
    if (!state.query) return toast("Faça uma busca primeiro");
    const cond = state.filters.cond || "novo";
    const defScore = trustedOnly ? 80 : 70;
    openModal(
      `<h2>🔔 Novo alerta de busca</h2>
       <form class="inline-form" id="search-alert-form">
         <label>Termo monitorado
           <input type="text" name="q" value="${esc(state.query)}" maxlength="120" required />
         </label>
         <label>Condição
           <select name="cond">
             <option value=""${cond === "" ? " selected" : ""}>Qualquer estado</option>
             <option value="lacrado"${cond === "lacrado" ? " selected" : ""}>Somente lacrado (全新未拆)</option>
             <option value="novo"${cond === "novo" ? " selected" : ""}>Somente novo (全新)</option>
             <option value="99"${cond === "99" ? " selected" : ""}>99新 ou melhor</option>
             <option value="95"${cond === "95" ? " selected" : ""}>95新 ou melhor</option>
             <option value="usado"${cond === "usado" ? " selected" : ""}>Usado / retirada</option>
           </select>
         </label>
         <label>Teto de preço em ¥ (CNY, vazio = qualquer)
           <input type="number" name="max_cny" min="0" step="any" value="${esc(state.filters.max || "")}" placeholder="Ex.: 1300" />
         </label>
         <label>Nota mínima do vendedor (0 a 100)
           <input type="number" name="min_score" min="0" max="100" step="1" value="${defScore}" />
         </label>
         <div class="row">
           <button type="submit" class="btn btn-yellow">Salvar alerta</button>
           <button type="button" class="btn btn-soft" data-close>Cancelar</button>
         </div>
       </form>
       <p class="hint">O servidor verifica automaticamente suas buscas salvas e envia notificação no navegador (e webhook, se configurado).</p>`,
      true
    );
  }

  async function loadSavedSearches() {
    const box = $("#saved-searches-box");
    if (!box) return;
    try {
      const data = await api("/api/watchlist");
      const dg = $("#watch-digest");
      if (dg) dg.checked = Number(data.digest_intervalo || 0) > 0;
      const buscas = Array.isArray(data.buscas) ? data.buscas : [];
      if (!buscas.length) {
        box.innerHTML = `<h3>Alertas de busca</h3><p class="hint">Nenhum alerta salvo. Na tela de busca, clique em <b>🔔 Alerta desta busca</b> para monitorar novos anúncios dentro do seu teto.</p>`;
        return;
      }
      box.innerHTML = `<h3>Alertas de busca (${buscas.length})</h3>` +
        buscas.map((b) => `<div class="saved-search-row">
          <span><b>${esc(b.q)}</b>${b.cond ? ` · ${esc(b.cond)}` : ""}${b.max_cny ? ` · até ¥${cny(b.max_cny)}` : ""}${b.min_score ? ` · vend. ${b.min_score}+` : ""}</span>
          <span>
            <button type="button" class="btn btn-soft btn-sm" data-search="${esc(b.q)}">Abrir</button>
            <button type="button" class="btn btn-soft btn-sm" data-remove-search="${esc(b.id)}">Remover</button>
          </span>
        </div>`).join("") +
        `<div class="row" style="margin-top:8px"><button type="button" class="btn btn-yellow btn-sm" data-check-searches>Verificar buscas agora</button></div>`;
    } catch {
      box.innerHTML = "";
    }
  }

  function exportCsv() {
    const cell = (v) => {
      let s = String(v ?? "");
      if (/^[=+\-@\t]/.test(s)) s = "'" + s; // titulo de vendedor nao vira formula
      return `"${s.replace(/"/g, '""')}"`;
    };
    const vs = variantStore();
    const rows = [["codigo", "titulo", "versao", "preco_cny", "preco_brl_aprox", "custo_br_est", "score_compra", "condicao", "vendedor", "reputacao_score", "goofish", "cssbuy"]];
    for (const x of getList()) {
      const rot = vs[String(x.id)] || "";
      const vers = Array.isArray(x.versoes) ? x.versoes : [];
      const v = rot ? vers.find((y) => y.rotulo === rot) : null;
      const preco = v && v.preco != null ? Number(v.preco) : x.preco_var != null ? Number(x.preco_var) : Number(x.preco_cny || 0);
      const rBr = estLandedBrl(x, preco);
      const sc = scoreCompra(x, preco, false);
      const vscore = x.vendedor_info && x.vendedor_info.confiabilidade ? x.vendedor_info.confiabilidade.score : "";
      rows.push([
        x.id, cleanTitle(x.titulo), rot, preco,
        state.cnyBrl ? (preco * state.cnyBrl).toFixed(2) : "",
        rBr ? rBr.total.toFixed(2) : "",
        sc && sc.score != null ? sc.score : "",
        x.condicao || "", x.loja || "", vscore ?? "",
        goofishUrl(x.id), cssbuyUrl(x.id),
      ]);
    }
    const blob = new Blob(["\ufeff" + rows.map((r) => r.map(cell).join(",")).join("\r\n")], { type: "text/csv;charset=utf-8" });
    const a = document.createElement("a");
    a.href = URL.createObjectURL(blob);
    a.download = "minha-lista-xianyu.csv";
    a.click();
    setTimeout(() => URL.revokeObjectURL(a.href), 1000);
  }

  function openCalc() {
    openModal(`<h2>Quanto chega no Brasil</h2>${calcHtml("", false)}`, true);
    updateCalc(false);
  }

  function openGuide(section) {
    const terms = [
      ["全新 / 未拆封", "Novo / lacrado"], ["99新 / 95成新", "Quase novo (quanto maior, melhor)"],
      ["国行", "Versão da China"], ["港版 / 港行", "Versão de Hong Kong"], ["包邮", "Frete grátis dentro da China"],
      ["卡贴机 / 有锁", "Bloqueado em operadora: evite"], ["监管机", "Bloqueio de empresa (MDM): evite"],
      ["ID锁", "Trava de conta: evite"], ["拆修 / 换屏", "Já consertado / tela trocada"], ["后压屏", "Tela recondicionada"],
      ["定金", "Sinal: o preço não é o total"], ["回收 / 求购", "Quer comprar, não vender"],
    ];
    openModal(
      `<h2>Como comprar pelo Brasil</h2>
       <ol class="steps">
         <li><b>Busque</b> aqui (pode escrever em português; categorias comuns viram chinês).</li>
         <li><b>Leia os alertas</b> do anúncio e desconfie de preço muito abaixo dos outros.</li>
         <li><b>Abra no CSSBuy</b> pelo botão, ou copie o link e cole na busca do site.</li>
         <li><b>Cole o recado em chinês</b> na observação do pedido, para o agente perguntar ao vendedor.</li>
         <li><b>Confira as fotos</b> quando o item chegar ao armazém, antes do envio internacional.</li>
         <li><b>Envie e pague os impostos</b> na chegada ao Brasil (veja a calculadora).</li>
       </ol>
       <h3 id="guide-cssbuy">Sem conta no Xianyu? Fale pelo CSSBuy</h3>
       <ol class="steps">
         <li>No anúncio, use <b>Falar com vendedor → Copiar pergunta p/ CSSBuy</b> (já sai link + pergunta em chinês; use PT → 中文 se você escrever em português).</li>
         <li>No CSSBuy, cole o link no campo de busca / pedido (ou use a página <b>Buy For Me</b> para uma encomenda personalizada) e cole a pergunta na <b>observação do pedido</b> ou envie ao <b>atendimento</b>.</li>
         <li>O agente do CSSBuy fala com o vendedor em chinês, confirma estoque, versão (ex.: 1TB), preço e diferença, e responde para você antes de comprar.</li>
         <li>Depois de confirmar, pague o pedido/diferença; o CSSBuy compra, recebe no armazém e envia para o Brasil.</li>
       </ol>
       <h3 id="guide-login">Ativar a busca oficial do Goofish (opcional)</h3>
       <p>Precisa de uma conta Xianyu/Taobao (o cadastro pode pedir SMS, que nem sempre chega a número brasileiro). Se você já tem conta, pode abrir a janela de login daqui mesmo:</p>
       <div class="row">
         <button type="button" class="btn btn-yellow btn-sm" data-login-start>🖥 Abrir login no Chromium (QR Code)</button>
         <button type="button" class="btn btn-soft btn-sm" data-login-status>Atualizar status</button>
       </div>
       <p id="login-status-line" class="hint">Verificando status de login…</p>
       <p class="hint">Alternativa pelo terminal: <code>cd ~/Projects/goofish-br &amp;&amp; node goofish_login.js</code>. Entre na conta na janela que abrir (QR Code do app Xianyu) e depois recarregue esta página. Os cookies ficam só no seu computador.</p>
       <h3>Palavras que valem dinheiro</h3>
       <table class="terms">${terms.map(([a, b]) => `<tr><td>${a}</td><td>${b}</td></tr>`).join("")}</table>`,
      true
    );
    if (section === "login") $("#guide-login").scrollIntoView();
    refreshLoginStatus();
  }

  /* ---------- IA (opcional, chave configurada no ⚙) ---------- */
  async function loadAiConfig() {
    try {
      state.ai = await api("/api/ai/config");
    } catch {
      state.ai = null;
    }
    updateAiButton();
  }

  function updateAiButton() {
    const ok = !!(state.ai && state.ai.has_key);
    const btn = $("#ai-enhance-btn");
    if (btn) {
      btn.classList.toggle("ai-configured", ok);
      btn.title = ok
        ? `IA configurada (${state.ai.model}) — reordena os anúncios e sugere buscas melhores`
        : "Configure sua chave de API no ⚙ para usar a IA";
    }
    const gear = $("#settings-btn");
    if (gear) gear.classList.toggle("ai-configured", ok);
  }

  function aiConfigStatus(text, cls = "") {
    const el = $("#ai-config-status");
    if (!el) return;
    el.className = `ai-status ${cls}`;
    el.textContent = text;
  }

  const AI_PRESETS = {
    "opencode-go": { base_url: "https://opencode.ai/inference/go/openai/v1", model: "deepseek-v4.1-flash" },
    "opencode-go-fast": { base_url: "https://opencode.ai/inference/go/openai/v1", model: "deepseek-v4.1-flash-fast" },
    "opencode-console": { base_url: "https://opencode.ai/inference/openai/v1", model: "deepseek-v4.1-flash" },
    experientiallabs: { base_url: "https://api.experientiallabs.ai/v1", model: "deepseek-v4.1-flash-1214" },
    custom: null,
  };

  function aiPresetOf(cfg) {
    const u = String((cfg && cfg.base_url) || "");
    if (u.includes("opencode.ai/inference/go") || u.includes("opencode.ai/zen/go")) return /fast/i.test(String((cfg && cfg.model) || "")) ? "opencode-go-fast" : "opencode-go";
    if (u.includes("opencode.ai/inference/openai") || u.includes("opencode.ai/zen")) return "opencode-console";
    if (u.includes("experientiallabs.ai")) return "experientiallabs";
    return "custom";
  }

  function openAiSettings(statusMsg = "", statusCls = "") {
    const cfg = state.ai || {};
    const ok = !!cfg.has_key;
    const preset = aiPresetOf(cfg);
    openModal(
      `<div class="ai-config">
        <h2>⚙ Configurações · IA</h2>
        <p class="hint">A chave fica salva somente no seu computador em <code>${esc(cfg.config_path || "~/.config/goofish-br/ai.json")}</code> (permissão 600) e é usada pelo servidor local. Ela não é devolvida ao navegador depois de salva.</p>
        <form id="ai-settings-form" autocomplete="off">
          <label class="ai-field">Provedor
            <select id="ai-provider-preset">
              <option value="opencode-go"${preset === "opencode-go" ? " selected" : ""}>OpenCode Go (assinatura Go · deepseek-v4.1-flash)</option>
              <option value="opencode-go-fast"${preset === "opencode-go-fast" ? " selected" : ""}>OpenCode Go · rápido (deepseek-v4.1-flash-fast)</option>
              <option value="opencode-console"${preset === "opencode-console" ? " selected" : ""}>OpenCode Console (pay-as-you-go · deepseek-v4.1-flash)</option>
              <option value="experientiallabs"${preset === "experientiallabs" ? " selected" : ""}>Experiential Labs (deepseek-v4.1-flash-1214)</option>
              <option value="custom"${preset === "custom" ? " selected" : ""}>Personalizado (URL base + modelo manuais)</option>
            </select>
          </label>
          <label class="ai-field">URL base (API OpenAI-compatible)
            <input id="ai-base-url" type="url" spellcheck="false" placeholder="${esc(cfg.default_base_url || "https://opencode.ai/inference/go/openai/v1")}" value="${esc(cfg.base_url || "")}" />
          </label>
          <label class="ai-field">Modelo
            <input id="ai-model" type="text" spellcheck="false" placeholder="${esc(cfg.default_model || "deepseek-v4.1-flash")}" value="${esc(cfg.model || "")}" />
          </label>
          <label class="ai-field">Chave API do opencode-go
            <input id="ai-api-key" type="password" autocomplete="new-password" spellcheck="false" placeholder="${
              ok ? `Chave salva (${esc(cfg.key_hint || "••••")}) — deixe em branco para manter` : "Cole sua chave aqui (ex.: sk-...)"
            }" />
          </label>
          <div class="row ai-config-actions">
            <button type="submit" class="btn btn-yellow btn-sm">Salvar</button>
            <button type="button" class="btn btn-soft btn-sm" data-ai-test>Testar conexão</button>
            ${ok ? `<button type="button" class="btn btn-soft btn-sm danger" data-ai-clear>Remover chave</button>` : ""}
            <button type="button" class="btn btn-soft btn-sm" data-close>Fechar</button>
          </div>
          <div id="ai-config-status" class="ai-status ${esc(statusCls)}">${esc(
            statusMsg || (ok ? `Chave configurada: ${cfg.key_hint || "••••"} · Modelo: ${cfg.model || ""} · Uso hoje: ${cfg.uso_hoje ?? 0}/${cfg.limite_diario ?? "∞"}` : "Nenhuma chave configurada ainda.")
          )}</div>
        </form>
        <p class="hint">A IA só interpreta a busca, reordena os anúncios reais e analisa o anúncio — ids, preços e links continuam vindo do Goofish/Hubbuy. Sem chave, o resto do app funciona igual.</p>
        <hr class="ai-sep" />
        <div class="cssbuy-config">
          <h3>🏪 CSSBuy (busca ampliada)</h3>
          <p class="hint">Use sua conta CSSBuy como provedor extra do Xianyu: entra como fallback quando o Hubbuy falha e soma resultados no <b>“Ampliar busca”</b>. A sessão fica só no servidor local em <code>~/.config/goofish-br/cssbuy_session.json</code> (600) e nunca é devolvida ao navegador.</p>
          <div id="cssbuy-status" class="ai-status">Verificando status do CSSBuy…</div>
          <div class="row">
            <button type="button" class="btn btn-yellow btn-sm" data-cssbuy-login>🖥 Abrir login CSSBuy no Chromium</button>
            <button type="button" class="btn btn-soft btn-sm" data-cssbuy-test title="Abre o Chromium com sua sessão CSSBuy; se pedir verificação Cloudflare, clique nela e o resultado volta automaticamente">🔎 Testar busca CSSBuy</button>
            <button type="button" class="btn btn-soft btn-sm" data-cssbuy-status>Atualizar status</button>
            <button type="button" class="btn btn-soft btn-sm danger" data-cssbuy-logout hidden>Desconectar</button>
          </div>
          <label class="check-row-item" style="margin-top:8px" title="Desligado (padrão): buscas normais nunca abrem janela. O Chromium só abre no botão 🏪 Buscar no CSSBuy ou 🔎 Testar. Ligado: abre sozinho quando o Hubbuy falhar e o CSSBuy exigir verificação.">
            <input type="checkbox" id="cssbuy-auto" /> Abrir o Chromium automaticamente quando o CSSBuy exigir verificação (senão, só no botão 🏪 Buscar no CSSBuy)
          </label>
        </div>
      </div>`,
      true
    );
    refreshCssbuyStatus();
  }

  function cssbuyStatusText(st) {
    if (!st) return "Não foi possível consultar o status do CSSBuy.";
    if (st.conectado) {
      return `Conectado${st.usuario ? " como " + st.usuario : ""} · token ${st.token_hint || "••••"}${st.saude === false ? " · ⚠ sessão pode ter expirado (refaça o login)" : " · ✓ pronto para ampliar buscas (se o CSSBuy pedir verificação Cloudflare, uma janela do Chromium abre para você clicar)"}`;
    }
    if (st.login_rodando) return "⏳ Janela de login do CSSBuy aberta no Chromium — entre na sua conta e aguarde o token ser salvo; depois clique em Atualizar status.";
    return "Não conectado. Clique em “Abrir login CSSBuy no Chromium”, entre na sua conta e aguarde salvar.";
  }

  async function refreshCssbuyStatus() {
    const el = $("#cssbuy-status");
    if (!el) return;
    try {
      const st = await api("/api/cssbuy/status");
      el.textContent = cssbuyStatusText(st);
      el.className = `ai-status ${st.conectado ? "ok" : ""}`;
      const out = $("[data-cssbuy-logout]");
      if (out) out.hidden = !st.conectado;
      const loginBtn = $("[data-cssbuy-login]");
      if (loginBtn) loginBtn.disabled = !!st.conectado || !!st.login_rodando;
      const auto = $("#cssbuy-auto");
      if (auto) auto.checked = !!st.auto_browser;
      if (st.login_rodando) setTimeout(refreshCssbuyStatus, 3000);
    } catch (e) {
      el.textContent = `Erro ao consultar CSSBuy: ${e.message}`;
      el.className = "ai-status err";
    }
  }

  async function cssbuyLoginStart() {
    try {
      const res = await fetch("/api/cssbuy/login/start", { method: "POST", headers: { "Content-Type": "application/json" }, body: "{}" });
      const data = await res.json().catch(() => ({}));
      if (!res.ok || data.error) throw new Error(data.error || `HTTP ${res.status}`);
      toast(data.ja_conectado ? "CSSBuy já está conectado!" : "Janela de login do CSSBuy aberta — entre na sua conta");
      refreshCssbuyStatus();
    } catch (e) {
      toast(`CSSBuy: ${e.message}`);
    }
  }

  async function saveCssbuyAuto(checked) {
    try {
      const res = await fetch("/api/cssbuy/settings", {
        method: "POST",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify({ auto_browser: !!checked }),
      });
      const data = await res.json().catch(() => ({}));
      if (!res.ok || data.error) throw new Error(data.error || `HTTP ${res.status}`);
      toast(checked ? "CSSBuy abrirá o Chromium automaticamente quando precisar" : "CSSBuy só abrirá o Chromium no botão 🏪 Buscar no CSSBuy");
      refreshCssbuyStatus();
    } catch (e) {
      toast(`CSSBuy: ${e.message}`);
    }
  }

  async function cssbuySearchExplicit() {
    if (state.view !== "search" || !state.query) return toast("Faça uma busca primeiro");
    const btn = $("#cssbuy-search-btn");
    const old = btn ? btn.textContent : "";
    if (btn) {
      btn.disabled = true;
      btn.textContent = "🏪 Buscando no CSSBuy…";
    }
    const q = state.consultaUsada || state.query;
    const prevStatus = els.status.innerHTML;
    const prevHidden = els.status.hidden;
    setStatus(
      `🏪 <b>Buscando no CSSBuy</b> (“${esc(q)}”)… Se abrir uma janela do Chromium com “human verification”, clique na verificação; o resultado volta sozinho para o projeto.`
    );
    try {
      const res = await fetch("/api/cssbuy/search", {
        method: "POST",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify({ q }),
      });
      const data = await res.json().catch(() => ({}));
      if (!res.ok || data.error) throw new Error(data.error || `HTTP ${res.status}`);
      if (!data.ok) throw new Error(data.error || "CSSBuy não retornou anúncios");
      const existentes = new Set(state.items.map((x) => String(x.id)));
      const novosRaw = (data.itens || []).filter((x) => x && !existentes.has(String(x.id)));
      remember(data.itens || []);
      if (!novosRaw.length) {
        setStatus(`🏪 <b>CSSBuy:</b> ${data.total || 0} anúncio(s) encontrado(s), mas todos já estavam na lista atual.`);
        toast("CSSBuy: anúncios já estavam na lista");
        return;
      }
      const prep = prepareItemsForRanking([...state.items, ...novosRaw]);
      state.items = remember(prep.items);
      state.duplicados = (state.duplicados || 0) + prep.duplicados;
      medianas = calcMedianas(state.items);
      medianPrice = medianas.geral;
      for (const it of state.items) it.compra = scoreCompra(it);
      const f = state.filters;
      if (f.sort === "best" || f.sort === "best_ai") state.items.sort((a, b) => finalScore(b) - finalScore(a) || precoExibicao(a) - precoExibicao(b));
      else if (f.sort === "price" || f.sort === "-price") {
        const dir = f.sort === "price" ? 1 : -1;
        state.items.sort((a, b) => dir * (precoExibicao(a) - precoExibicao(b)));
      }
      els.grid.innerHTML = state.items.map(cardHtml).join("");
      syncCompareButtons();
      translateCards();
      applyTrustedFilter();
      applyAiFilters();
      setStatus(`🏪 <b>CSSBuy:</b> +${novosRaw.length} anúncio(s) do Xianyu adicionado(s) a esta busca (total ${state.items.length} na página).`);
      toast(`CSSBuy: +${novosRaw.length} anúncio(s)!`);
    } catch (e) {
      if (els.status.hidden && !prevHidden) els.status.hidden = false;
      setStatus(`🏪 <b>CSSBuy:</b> ${esc(e.message)}. A busca normal continua disponível.`, "error");
      toast(`CSSBuy: ${e.message}`);
    } finally {
      if (btn) {
        btn.disabled = false;
        btn.textContent = old;
      }
    }
  }

  async function cssbuyTestSearch() {
    const el = $("#cssbuy-status");
    const btn = $("[data-cssbuy-test]");
    if (btn) {
      btn.disabled = true;
      btn.textContent = "🔎 Abrindo Chromium…";
    }
    if (el) {
      el.className = "ai-status";
      el.textContent = "Abrindo o Chromium com sua sessão CSSBuy… Se aparecer a janela “human verification”, clique na verificação e aguarde — o resultado volta sozinho.";
    }
    try {
      const res = await fetch("/api/cssbuy/test", {
        method: "POST",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify({ q: "llano散热器v12" }),
      });
      const data = await res.json().catch(() => ({}));
      if (!res.ok || data.error) throw new Error(data.error || `HTTP ${res.status}`);
      if (data.ok) {
        const ex = (data.amostra || []).slice(0, 2).map((x) => `${String(x.titulo).slice(0, 38)} (¥${x.preco})`).join(" · ");
        if (el) {
          el.className = "ai-status ok";
          el.textContent = `✓ Busca CSSBuy funcionando: ${data.total} anúncio(s) para "${data.q}". Ex.: ${ex}`;
        }
        toast(`CSSBuy OK: ${data.total} anúncio(s)!`);
      } else {
        if (el) {
          el.className = "ai-status err";
          el.textContent = `CSSBuy respondeu sem resultados: ${data.error || "verifique a sessão"}`;
        }
        toast("CSSBuy não retornou anúncios agora");
      }
    } catch (e) {
      if (el) {
        el.className = "ai-status err";
        el.textContent = `Falha no teste CSSBuy: ${e.message}`;
      }
      toast(`CSSBuy: ${e.message}`);
    } finally {
      if (btn) {
        btn.disabled = false;
        btn.textContent = "🔎 Testar busca CSSBuy";
      }
    }
  }

  async function cssbuyLogout() {
    if (!confirm("Desconectar a conta CSSBuy salva neste computador?")) return;
    try {
      const res = await fetch("/api/cssbuy/logout", { method: "POST", headers: { "Content-Type": "application/json" }, body: "{}" });
      const data = await res.json().catch(() => ({}));
      if (!res.ok || data.error) throw new Error(data.error || `HTTP ${res.status}`);
      toast("CSSBuy desconectado");
      refreshCssbuyStatus();
    } catch (e) {
      toast(`CSSBuy: ${e.message}`);
    }
  }

  function aiFormPayload() {
    const payload = {
      base_url: ($("#ai-base-url")?.value || "").trim(),
      model: ($("#ai-model")?.value || "").trim(),
    };
    const key = ($("#ai-api-key")?.value || "").trim();
    if (key) payload.api_key = key;
    return payload;
  }

  async function saveAiSettings() {
    const res = await fetch("/api/ai/config", {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify(aiFormPayload()),
    });
    const data = await res.json().catch(() => ({}));
    if (!res.ok || data.error) throw new Error(data.error || `HTTP ${res.status}`);
    state.ai = data.config;
    updateAiButton();
    return data.config;
  }

  async function aiSaveClick() {
    try {
      const cfg = await saveAiSettings();
      openAiSettings(`Configuração salva! ${cfg.has_key ? `Chave: ${cfg.key_hint}` : "Sem chave"} · Modelo: ${cfg.model}`, "ok");
      toast("Configuração de IA salva!");
    } catch (e) {
      aiConfigStatus(`Erro ao salvar: ${e.message}`, "err");
    }
  }

  async function aiTestClick() {
    const payload = aiFormPayload();
    if (!payload.api_key && !(state.ai && state.ai.has_key)) {
      aiConfigStatus("Cole a chave antes de testar.", "err");
      return;
    }
    const btn = $("[data-ai-test]");
    if (btn) {
      btn.disabled = true;
      btn.textContent = "Testando…";
    }
    aiConfigStatus("Testando conexão com a API de IA…");
    try {
      const res = await fetch("/api/ai/test", {
        method: "POST",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify(payload),
      });
      const data = await res.json().catch(() => ({}));
      if (!res.ok || data.error || data.ok === false) throw new Error(data.error || `HTTP ${res.status}`);
      aiConfigStatus(`Conexão OK ✓ · modelo ${data.model} · ${data.ms} ms${payload.api_key ? " — clique em Salvar para usar essa chave" : ""}`, "ok");
    } catch (e) {
      aiConfigStatus(`Falha no teste: ${e.message}`, "err");
    } finally {
      if (btn) {
        btn.disabled = false;
        btn.textContent = "Testar conexão";
      }
    }
  }

  async function aiClearKey() {
    try {
      const res = await fetch("/api/ai/config", {
        method: "POST",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify({ clear_key: true, base_url: ($("#ai-base-url")?.value || "").trim() || undefined, model: ($("#ai-model")?.value || "").trim() || undefined }),
      });
      const data = await res.json().catch(() => ({}));
      if (!res.ok || data.error) throw new Error(data.error || `HTTP ${res.status}`);
      state.ai = data.config;
      updateAiButton();
      openAiSettings("Chave removida. O app continua funcionando sem IA.", "ok");
    } catch (e) {
      aiConfigStatus(`Erro ao remover: ${e.message}`, "err");
    }
  }

  function compactItemForAi(it, full = false) {
    const v = (it && it.vendedor_info) || {};
    return {
      id: String((it && it.id) || ""),
      titulo: it.titulo || "",
      descricao: String(it.descricao || "").slice(0, full ? 1400 : 400),
      preco_cny: it.preco_cny,
      loja: it.loja || "",
      cidade: it.cidade || "",
      condicao: it.condicao || "",
      tags: it.tags || [],
      alertas: (it.alertas || []).map((a) => a.texto || a.id),
      vendedor_info: v,
      compra: it.compra || null,
    };
  }

  function applyAiFilters() {
    const cb = $("#ai-main-only");
    const active = !!(cb && cb.checked);
    const excl = (state.aiExcluir || []).map((x) => String(x || "").toLowerCase()).filter(Boolean);
    let hidden = 0;
    $$("#grid .card").forEach((card) => {
      const it = pool.get(String(card.dataset.id));
      let hide = false;
      if (active && it) {
        if (it.ia && it.ia.produto_principal === false) hide = true;
        if (!hide && excl.length) {
          const titulo = String(it.titulo || "").toLowerCase();
          if (excl.some((t) => titulo.includes(t))) hide = true;
        }
      }
      card.classList.toggle("ai-hidden", hide);
      if (hide) hidden++;
    });
    const count = $("#ai-hidden-count");
    if (count) count.textContent = hidden ? `(${hidden} oculto${hidden > 1 ? "s" : ""})` : "";
  }

  function renderAiBox(data, deals = []) {
    const box = els.aiBox;
    if (!box) return;
    const parts = [];
    if (data.resumo) parts.push(`<div class="ai-summary"><b>✨ IA:</b> ${esc(data.resumo)}</div>`);
    if (data.explicacao) parts.push(`<div class="hint">${esc(data.explicacao)}</div>`);
    const consultas = data.consultas || [];
    if (consultas.length) {
      parts.push(
        `<div class="ai-suggestions"><button type="button" class="btn btn-yellow btn-sm ai-search-btn" data-ai-query="${esc(consultas[0])}">🔎 Buscar com a consulta da IA: ${esc(consultas[0])}</button>${consultas
          .slice(1)
          .map((c) => `<button type="button" class="tag ai-query" data-ai-query="${esc(c)}">${esc(c)}</button>`)
          .join("")}</div>`
      );
    }
    if (deals.length) {
      parts.push(
        `<div class="ai-deals"><b>💎 Oportunidades IA:</b> ${deals
          .map((it) => `<button type="button" class="tag ai-deal" data-ai-open="${esc(it.id)}">¥${cny(it.preco_cny)} · ${esc(cleanTitle(it.titulo).slice(0, 46))} · ★${finalScore(it)}</button>`)
          .join("")}</div>`
      );
    }
    if ((data.excluir || []).length) {
      parts.push(`<div class="hint">A IA sugere evitar: ${data.excluir.map((x) => `<code>${esc(x)}</code>`).join(" ")}</div>`);
    }
    if ((data.erros || []).length) parts.push(`<div class="hint ai-warn">${esc(data.erros.join(" · "))}</div>`);
    box.innerHTML = parts.join("");
    box.hidden = !parts.length;
  }

  async function aiEnhanceSearch() {
    if (!state.ai || !state.ai.has_key) {
      toast("Configure sua chave de API no ⚙ para usar a IA");
      openAiSettings();
      return;
    }
    if (state.view !== "search" || !state.items.length) {
      toast("Faça uma busca primeiro para a IA avaliar os anúncios");
      return;
    }
    if (state.aiLoading) return;
    state.aiLoading = true;
    const btn = $("#ai-enhance-btn");
    if (btn) {
      btn.disabled = true;
      btn.textContent = "✨ Analisando…";
    }
    try {
      const res = await fetch("/api/ai/melhorar", {
        method: "POST",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify({
          q: state.query,
          itens: state.items.slice(0, 40).map((it) => compactItemForAi(it, false)),
        }),
      });
      const data = await res.json().catch(() => ({}));
      if (!res.ok || data.error) throw new Error(data.error || `HTTP ${res.status}`);
      const byId = new Map((data.avaliacoes || []).map((a) => [String(a.id), a]));
      let marked = 0;
      for (const it of state.items) {
        const a = byId.get(String(it.id));
        if (a) {
          it.ia = a;
          marked++;
        }
      }
      state.aiExcluir = data.excluir || [];
      state.aiMainOnly = true;
      const cb = $("#ai-main-only");
      if (cb) cb.checked = true;
      const lbl = $("#ai-main-only-label");
      if (lbl) lbl.hidden = false;
      if (marked) {
        state.items.sort((a, b) => finalScore(b) - finalScore(a) || (b.ia?.relevancia ?? -1) - (a.ia?.relevancia ?? -1));
        els.grid.innerHTML = state.items.map(cardHtml).join("");
        syncCompareButtons();
        translateCards();
        applyTrustedFilter();
        applyAiFilters();
      }
      const deals = state.items
        .filter((it) => it.ia && it.ia.relevancia >= 80 && it.ia.produto_principal !== false)
        .slice(0, 3);
      renderAiBox(data, deals);
      toast(marked ? `IA: ${marked} anúncio(s) avaliado(s) · ordenados por melhor compra (IA + custo + vendedor)` : "IA respondeu, mas sem avaliações dos anúncios");
    } catch (e) {
      toast(`IA: ${e.message}`);
    } finally {
      state.aiLoading = false;
      if (btn && btn.isConnected) {
        btn.disabled = false;
        btn.textContent = "✨ Melhorar com IA";
      }
    }
  }

  async function aiAnalyzeItem(id) {
    if (!state.ai || !state.ai.has_key) {
      toast("Configure sua chave de API no ⚙ para usar a IA");
      openAiSettings();
      return;
    }
    const it = findItem(id) || { id };
    const box = $("#ai-item-box");
    if (box) {
      box.hidden = false;
      box.innerHTML = `<div class="hint">✨ Analisando anúncio com IA…</div>`;
    }
    const btn = $(`[data-ai-analyze][data-id="${CSS.escape(String(id))}"]`);
    if (btn) btn.disabled = true;
    try {
      const res = await fetch("/api/ai/analisar", {
        method: "POST",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify({ item: compactItemForAi(it, true) }),
      });
      const data = await res.json().catch(() => ({}));
      if (!res.ok || data.error) throw new Error(data.error || `HTTP ${res.status}`);
      const a = data.analise || {};
      const boxNow = $("#ai-item-box");
      if (!boxNow || modalItemId !== String(id)) return;
      const rec = String(a.recomendacao || "avaliar");
      const recCls = rec === "comprar" ? "otima" : rec === "evitar" ? "cuidado" : "avaliar";
      boxNow.hidden = false;
      boxNow.innerHTML = `<div class="ai-analysis">
        <div class="seller-trust-head"><b>✨ Análise da IA</b><span class="buy-score-pill buy-${esc(recCls)}">${esc(rec)}</span></div>
        ${a.resumo ? `<p>${esc(a.resumo)}</p>` : ""}
        ${a.produto_principal === false ? `<div class="alert-box grave"><b>⚠ A IA acha que este anúncio não é o produto principal.</b> Confira antes de comprar.</div>` : ""}
        ${(a.pontos_positivos || []).length ? `<div><b>Pontos positivos</b><ul>${a.pontos_positivos.map((x) => `<li>${esc(x)}</li>`).join("")}</ul></div>` : ""}
        ${(a.riscos || []).length ? `<div><b>Riscos / atenção</b><ul>${a.riscos.map((x) => `<li>${esc(x)}</li>`).join("")}</ul></div>` : ""}
        ${(a.perguntas_vendedor || []).length ? `<div><b>Perguntas para o vendedor</b><div class="ai-questions">${a.perguntas_vendedor.map((q) => `<button type="button" class="tag" data-ai-copy-question="${esc(q)}">${esc(q)}</button>`).join("")}</div></div>` : ""}
        ${a.justificativa ? `<p class="hint">${esc(a.justificativa)}</p>` : ""}
      </div>`;
    } catch (e) {
      const boxNow = $("#ai-item-box");
      if (boxNow) {
        boxNow.hidden = false;
        boxNow.innerHTML = `<div class="hint ai-warn">Erro na IA: ${esc(e.message)}</div>`;
      }
    } finally {
      if (btn) btn.disabled = false;
    }
  }

  async function importSearchSellers() {
    if (state.view !== "search" || !state.items.length) return toast("Faça uma busca primeiro");
    const btn = $("#import-search-sellers-btn");
    const old = btn ? btn.textContent : "";
    if (btn) {
      btn.disabled = true;
      btn.textContent = "🏪 Obtendo vendedores…";
    }
    try {
      const ids = state.items.slice(0, 24).map((x) => String(x.id));
      const resp = await fetch("/api/sellers", {
        method: "POST",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify({ ids }),
      });
      const data = await resp.json().catch(() => ({}));
      if (!resp.ok) throw new Error(data.error || `HTTP ${resp.status}`);
      const sids = [...new Set(Object.values(data.vendedores || {}).map((v) => String(v.seller_id || "").trim()).filter(Boolean))].slice(0, 20);
      if (!sids.length) throw new Error("Não encontrei vendedores com seller_id agora (o Goofish pode ter limitado).");
      if (btn) btn.textContent = `🏪 Importando ${sids.length} vendedor(es)…`;
      const r2 = await fetch("/api/catalog/import", {
        method: "POST",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify({ ids: sids, pages: 1 }),
      });
      const d2 = await r2.json().catch(() => ({}));
      if (!r2.ok || d2.error) throw new Error(d2.error || `HTTP ${r2.status}`);
      const add = (d2.adicionados || []).length;
      toast(`${add} vendedor(es) importado(s) para o catálogo local${(d2.erros || []).length ? ` · ${d2.erros.length} erro(s)` : ""}`);
      loadCatalogSellers();
    } catch (e) {
      toast(`Importar vendedores: ${e.message}`);
    } finally {
      if (btn) {
        btn.disabled = false;
        btn.textContent = old;
      }
    }
  }

  async function syncAllSellers() {
    if (!sellerState.sellers.length) return toast("Importe vendedores primeiro");
    const btn = $("#sync-all-sellers-btn");
    if (btn) btn.disabled = true;
    let totalAdd = 0, erros = 0;
    for (const s of sellerState.sellers) {
      try {
        const res = await fetch("/api/seller/sync", {
          method: "POST",
          headers: { "Content-Type": "application/json" },
          body: JSON.stringify({ id: String(s.seller_id), pages: 5 }),
        });
        const data = await res.json().catch(() => ({}));
        if (!res.ok || data.error) erros++;
        else totalAdd += Number(data.resultado?.adicionados || 0);
      } catch {
        erros++;
      }
    }
    if (btn) btn.disabled = false;
    toast(`Sincronização geral: +${totalAdd} novo(s)${erros ? ` · ${erros} erro(s)` : ""}`);
    await loadCatalogSellers();
    if (sellerState.currentId) loadSeller(sellerState.currentId, 1);
    if (sellerState.catalog.shown) searchCatalog(1, true);
  }

  async function syncSellerGroups() {
    if (!sellerState.sellers.length) return toast("Importe vendedores primeiro");
    const btn = $("#migrate-groups-btn");
    if (btn) btn.disabled = true;
    let ok = 0, totalAdd = 0, erros = 0;
    for (const s of sellerState.sellers.slice(0, 8)) {
      try {
        const id = String(s.seller_id);
        const info = await api("/api/seller", { id, page: "1" });
        const grupos = (info.groups || []).filter((g) => g.group_name && !["全部", "在售", "已售出"].includes(g.group_name));
        const feitos = Object.keys((s.sync_grupos || {})).map(String);
        const alvo = grupos.find((g) => !feitos.includes(String(g.group_id))) || grupos[0];
        if (!alvo) continue;
        const res = await fetch("/api/seller/sync", {
          method: "POST",
          headers: { "Content-Type": "application/json" },
          body: JSON.stringify({ id, pages: 5, grupo: alvo.group_id, grupo_nome: alvo.group_name }),
        });
        const data = await res.json().catch(() => ({}));
        if (!res.ok || data.error) erros++;
        else {
          ok++;
          totalAdd += Number(data.resultado?.adicionados || 0);
        }
      } catch {
        erros++;
      }
    }
    if (btn) btn.disabled = false;
    toast(`Grupos: ${ok} grupo(s) sincronizado(s), +${totalAdd} novo(s)${erros ? ` · ${erros} erro(s)` : ""}`);
    await loadCatalogSellers();
    if (sellerState.currentId) loadSeller(sellerState.currentId, 1);
    if (sellerState.catalog.shown) searchCatalog(1, true);
  }

  function compareSellers() {
    const list = [...(sellerState.sellers || [])];
    if (list.length < 2) return toast("Importe ao menos 2 vendedores para comparar");
    const sc = (s) => (s.vendedor_info && s.vendedor_info.confiabilidade && s.vendedor_info.confiabilidade.score != null ? s.vendedor_info.confiabilidade.score : -1);
    list.sort((a, b) => sc(b) - sc(a));
    const rows = list
      .map((s) => `<tr>
        <td><b>${esc(s.nick || s.seller_id)}</b> ${sellerTrustScoreHtml(s)}</td>
        <td>${s.items_total != null ? esc(s.items_total) : "—"}</td>
        <td>${s.followers != null ? esc(s.followers) : "—"}</td>
        <td>${s.praise_pct != null ? esc(s.praise_pct) + "%" : "—"}</td>
        <td>${s.reviews != null ? esc(s.reviews) : "—"}</td>
        <td>${esc(s.level || "—")}</td>
        <td>${s.cached_items != null ? esc(s.cached_items) : esc(s.sync?.items_cached || 0)}</td>
        <td>${s.monitorar ? "🔔" : "—"}</td>
      </tr>`)
      .join("");
    openModal(
      `<h2>⚖ Comparar vendedores</h2>
       <div class="compare-wrap"><table class="compare-table seller-compare-table">
         <thead><tr><th>Vendedor</th><th>Anúncios</th><th>Seguidores</th><th>Positivo</th><th>Avaliações</th><th>Nível</th><th>No catálogo</th><th>Monitor</th></tr></thead>
         <tbody>${rows}</tbody>
       </table></div>
       <p class="hint">Ordenado pela nota de confiabilidade (perfil + avaliações + verificação). Clique em “Ver anúncios” na lista de vendedores para abrir o catálogo de cada um.</p>`,
      false
    );
  }

  async function toggleSellerWatch(id, monitorar) {
    try {
      const res = await fetch("/api/catalog/watch", {
        method: "POST",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify({ id: String(id), monitorar: !!monitorar }),
      });
      const data = await res.json().catch(() => ({}));
      if (!res.ok || data.error) throw new Error(data.error || `HTTP ${res.status}`);
      toast(monitorar ? "Monitorando novos anúncios deste vendedor 🔔" : "Monitoramento desativado");
      await loadCatalogSellers();
      renderSellerDetail();
    } catch (e) {
      toast(`Monitorar vendedor: ${e.message}`);
    }
  }

  async function aiSellerSummary(id) {
    if (!state.ai || !state.ai.has_key) {
      toast("Configure sua chave de API no ⚙ para usar a IA");
      openAiSettings();
      return;
    }
    const box = $("#seller-ai-box");
    if (box) {
      box.hidden = false;
      box.innerHTML = `<div class="hint">✨ Analisando vendedor com IA…</div>`;
    }
    const cur = sellerState.current || {};
    const btn = $(`[data-seller-ai="${CSS.escape(String(id))}"]`);
    if (btn) btn.disabled = true;
    try {
      const res = await fetch("/api/ai/vendedor", {
        method: "POST",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify({ id: String(id), seller: cur.seller || undefined, itens: (cur.itens || []).slice(0, 20).map((it) => compactItemForAi(it, false)) }),
      });
      const data = await res.json().catch(() => ({}));
      if (!res.ok || data.error) throw new Error(data.error || `HTTP ${res.status}`);
      const a = data.analise || {};
      const recCls = a.recomendacao === "confiar" ? "otima" : a.recomendacao === "evitar" ? "cuidado" : "avaliar";
      const boxNow = $("#seller-ai-box");
      if (!boxNow) return;
      boxNow.hidden = false;
      boxNow.innerHTML = `<div class="ai-analysis">
        <div class="seller-trust-head"><b>✨ Resumo do vendedor pela IA</b><span class="buy-score-pill buy-${esc(recCls)}">${esc(a.recomendacao || "atencao")}</span></div>
        ${a.resumo ? `<p>${esc(a.resumo)}</p>` : ""}
        ${a.faixa_preco ? `<p class="hint">Faixa de preço: ${esc(a.faixa_preco)}</p>` : ""}
        ${(a.pontos_fortes || []).length ? `<div><b>Pontos fortes</b><ul>${a.pontos_fortes.map((x) => `<li>${esc(x)}</li>`).join("")}</ul></div>` : ""}
        ${(a.riscos || []).length ? `<div><b>Riscos / atenção</b><ul>${a.riscos.map((x) => `<li>${esc(x)}</li>`).join("")}</ul></div>` : ""}
        ${a.justificativa ? `<p class="hint">${esc(a.justificativa)}</p>` : ""}
      </div>`;
    } catch (e) {
      const boxNow = $("#seller-ai-box");
      if (boxNow) {
        boxNow.hidden = false;
        boxNow.innerHTML = `<div class="hint ai-warn">Erro na IA: ${esc(e.message)}</div>`;
      }
    } finally {
      if (btn) btn.disabled = false;
    }
  }

  async function aiCompare() {
    if (!state.ai || !state.ai.has_key) {
      toast("Configure sua chave de API no ⚙ para usar a IA");
      openAiSettings();
      return;
    }
    if (compareCurrent.length < 2) return toast("Selecione ao menos 2 anúncios");
    const box = $("#ai-compare-box");
    if (box) {
      box.hidden = false;
      box.innerHTML = `<div class="hint">✨ Comparando com IA…</div>`;
    }
    const btn = $("[data-ai-compare]");
    if (btn) btn.disabled = true;
    try {
      const res = await fetch("/api/ai/comparar", {
        method: "POST",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify({ q: state.query || "", itens: compareCurrent.map((it) => compactItemForAi(it, true)) }),
      });
      const data = await res.json().catch(() => ({}));
      if (!res.ok || data.error) throw new Error(data.error || `HTTP ${res.status}`);
      const boxNow = $("#ai-compare-box");
      if (!boxNow) return;
      const titulo = (id) => {
        const it = compareCurrent.find((x) => String(x.id) === String(id));
        return it ? cleanTitle(it.titulo || "").slice(0, 70) : id;
      };
      boxNow.hidden = false;
      boxNow.innerHTML = `<div class="ai-analysis">
        <div class="seller-trust-head"><b>✨ Comparação pela IA</b>${data.melhor_id ? `<span class="buy-score-pill buy-otima">Melhor: ${esc(titulo(data.melhor_id))}</span>` : ""}</div>
        ${data.resumo ? `<p>${esc(data.resumo)}</p>` : ""}
        ${data.alerta ? `<div class="alert-box"><b>⚠ Atenção:</b> ${esc(data.alerta)}</div>` : ""}
        ${(data.ranking || []).length ? `<div><b>Ranking</b><ol>${data.ranking.map((r) => `<li><b>${esc(titulo(r.id))}</b> — ${esc(r.motivo || "")}</li>`).join("")}</ol></div>` : ""}
        ${(data.pros_contras || []).length ? `<div class="ai-pc-grid">${data.pros_contras.map((p) => `<div class="ai-pc-card"><b>${esc(titulo(p.id))}</b>
          ${(p.pros || []).length ? `<div><span class="ai-pro">✔</span> ${p.pros.map(esc).join(" · ")}</div>` : ""}
          ${(p.contras || []).length ? `<div><span class="ai-con">✘</span> ${p.contras.map(esc).join(" · ")}</div>` : ""}
        </div>`).join("")}</div>` : ""}
      </div>`;
    } catch (e) {
      const boxNow = $("#ai-compare-box");
      if (boxNow) {
        boxNow.hidden = false;
        boxNow.innerHTML = `<div class="hint ai-warn">Erro na IA: ${esc(e.message)}</div>`;
      }
    } finally {
      if (btn) btn.disabled = false;
    }
  }

  async function sendDigestNow() {
    const btn = $("[data-send-digest]");
    if (btn) btn.disabled = true;
    try {
      const res = await fetch("/api/watchlist", {
        method: "POST",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify({ acao: "digest", limit: 5 }),
      });
      const data = await res.json().catch(() => ({}));
      if (!res.ok || data.error) throw new Error(data.error || `HTTP ${res.status}`);
      if (data.enviado) toast("Resumo enviado ao webhook!");
      else copyText(data.texto || "", "Sem webhook — resumo copiado para a área de transferência!");
    } catch (e) {
      toast(`Resumo: ${e.message}`);
    } finally {
      if (btn) btn.disabled = false;
    }
  }

  async function toggleDigestDaily(checked) {
    try {
      await fetch("/api/watchlist", {
        method: "POST",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify({ acao: "digest-cfg", digest_intervalo: checked ? 86400 : 0 }),
      });
      toast(checked ? "Digest diário automático ativado (24h)" : "Digest diário desativado");
    } catch {
      toast("Não foi possível salvar o digest");
    }
  }

  async function refreshLoginStatus() {
    const line = $("#login-status-line");
    if (!line) return;
    try {
      const st = await api("/api/login/status");
      const extra = st.logado ? "✅ Logado no Goofish — busca oficial direta ativa." : st.rodando ? "⏳ Janela de login aberta. Escaneie o QR Code no app Xianyu e aguarde o cookie `unb`." : "Nenhum login ativo. Você pode usar o app sem conta ou abrir a janela de login.";
      line.innerHTML = extra;
    } catch {
      line.textContent = "Não foi possível consultar o status de login.";
    }
  }

  async function startGoofishLogin() {
    const line = $("#login-status-line");
    try {
      const res = await fetch("/api/login/start", {
        method: "POST",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify({}),
      });
      const data = await res.json().catch(() => ({}));
      if (!res.ok || data.error) throw new Error(data.error || `HTTP ${res.status}`);
      if (data.ja_logado) toast("Você já está logado no Goofish!");
      else {
        toast("Janela de login aberta no Chromium — escaneie o QR Code");
        if (line) line.textContent = "⏳ Janela de login aberta. Escaneie o QR Code no app Xianyu e aguarde; depois clique em Atualizar status (e recarregue a página).";
      }
      setTimeout(refreshLoginStatus, 2000);
    } catch (e) {
      toast(`Login: ${e.message}`);
    }
  }

  function openPanel(name) {
    if (name === "list") openList();
    else if (name === "calc") openCalc();
    else if (name === "guide" || name === "login") openGuide(name);
    else if (name === "paste") openPaste();
    else if (name === "sellers") openSellersView("");
    else if (name === "settings") openAiSettings();
    else if (name === "top") window.scrollTo({ top: 0, behavior: "smooth" });
  }

  /* ---------- eventos ---------- */
  $("#search-form").addEventListener("submit", (e) => {
    e.preventDefault();
    closeSuggest();
    goSearch(els.q.value);
  });
  $("#paste-form").addEventListener("submit", (e) => {
    e.preventDefault();
    const v = $("#paste-input").value.trim();
    if (v) convert(v);
  });
  $("#price-form").addEventListener("submit", (e) => {
    e.preventDefault();
    changeFilters({ min: els.min.value.trim(), max: els.max.value.trim() });
  });
  els.q.addEventListener("input", onType);
  els.q.addEventListener("focus", onType);
  els.q.addEventListener("keydown", (e) => {
    if (e.key === "Escape") closeSuggest();
    if (e.key !== "ArrowDown" && e.key !== "ArrowUp") return;
    const rows = $$("button", els.suggest);
    if (els.suggest.hidden || !rows.length) return;
    e.preventDefault();
    const cur = rows.findIndex((r) => r.classList.contains("active"));
    const next = (cur + (e.key === "ArrowDown" ? 1 : -1) + rows.length) % rows.length;
    rows.forEach((r, i) => r.classList.toggle("active", i === next));
    els.q.value = rows[next].dataset.search;
  });

  document.addEventListener("change", (e) => {
    if (e.target.id === "ai-main-only") {
      state.aiMainOnly = !!e.target.checked;
      applyAiFilters();
      return;
    }
    if (e.target.id === "watch-digest") {
      toggleDigestDaily(!!e.target.checked);
      return;
    }
    if (e.target.id === "cssbuy-auto") {
      saveCssbuyAuto(!!e.target.checked);
      return;
    }
    if (e.target.id !== "ai-provider-preset") return;
    const preset = AI_PRESETS[e.target.value];
    if (!preset) return;
    const base = $("#ai-base-url");
    const model = $("#ai-model");
    if (base) base.value = preset.base_url;
    if (model) model.value = preset.model;
    aiConfigStatus("Provedor preenchido — confira a chave e clique em Testar conexão / Salvar.");
  });

  document.addEventListener("submit", (e) => {
    if (e.target.id === "search-alert-form") {
      e.preventDefault();
      const fd = new FormData(e.target);
      const q = String(fd.get("q") || "").trim();
      if (!q) return toast("Informe o termo da busca");
      fetch("/api/watchlist", {
        method: "POST",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify({
          acao: "save-search",
          q,
          cond: String(fd.get("cond") || ""),
          max_cny: String(fd.get("max_cny") || ""),
          min_score: String(fd.get("min_score") || "0"),
        }),
      })
        .then((r) => r.json())
        .then((d) => {
          if (d.ok) {
            toast("Alerta de busca salvo em Minha lista!");
            openList();
          } else toast(d.error || "Erro ao salvar");
        })
        .catch(() => toast("Erro ao salvar alerta"));
      return;
    }
    if (e.target.id === "ai-settings-form") {
      e.preventDefault();
      aiSaveClick();
      return;
    }
    if (e.target.id === "seller-import-form") {
      e.preventDefault();
      importSellersFromForm();
      return;
    }
    if (e.target.id === "catalog-search-form") {
      e.preventDefault();
      searchCatalog(1, true);
      return;
    }
    if (!e.target.matches("[data-paste-form]")) return;
    e.preventDefault();
    const v = $("input", e.target).value.trim();
    if (v) convert(v);
  });

  document.addEventListener("click", (e) => {
    const t = e.target;
    if (!t.closest(".search-container")) closeSuggest();

    // menus suspensos: abre no clique e fecha depois de escolher
    const dd = t.closest(".dropdown");
    $$(".dropdown").forEach((d) => {
      if (d !== dd) d.classList.remove("open", "closed");
    });
    if (dd) {
      const chose = !!t.closest(".menu button");
      dd.classList.toggle("closed", chose);
      dd.classList.toggle("open", !chose);
      if (chose) document.activeElement?.blur();
    }

    if (t.closest("[data-close]")) return closeModal();

    // IA
    if (t.closest("#ai-enhance-btn")) return aiEnhanceSearch();
    const aiQueryBtn = t.closest("[data-ai-query]");
    if (aiQueryBtn) return goSearch(aiQueryBtn.dataset.aiQuery, null, { keepAiExclude: true });
    const aiOpenBtn = t.closest("[data-ai-open]");
    if (aiOpenBtn) return openItem(findItem(aiOpenBtn.dataset.aiOpen));
    if (t.closest("#cssbuy-search-btn")) return cssbuySearchExplicit();
    if (t.closest("[data-cssbuy-login]")) return cssbuyLoginStart();
    if (t.closest("[data-cssbuy-test]")) return cssbuyTestSearch();
    if (t.closest("[data-cssbuy-status]")) return refreshCssbuyStatus();
    if (t.closest("[data-cssbuy-logout]")) return cssbuyLogout();
    if (t.closest("[data-ai-test]")) return aiTestClick();
    if (t.closest("[data-ai-clear]")) return aiClearKey();
    const aiAnalyze = t.closest("[data-ai-analyze]");
    if (aiAnalyze) return aiAnalyzeItem(aiAnalyze.dataset.id || modalItemId);
    const aiQ = t.closest("[data-ai-copy-question]");
    if (aiQ) return copyText(aiQ.dataset.aiCopyQuestion || "", "Pergunta copiada!");

    if (t.closest("[data-copy-variant]")) {
      if (!modalItemId || !selectedVariant) return toast("Selecione uma versão primeiro");
      const v = selectedVariant;
      const phrase = `【版本】要 ${v.rotulo} 版本${v.preco != null ? `（${Number(v.preco)} 元）` : ""}，请确认有货${v.preco == null ? "和价格" : ""}。`;
      const text = `${cssbuyUrl(modalItemId)}\n${phrase}`;
      return copyText(text, `Link CSSBuy + recado ${v.rotulo} copiados!`);
    }
    if (t.closest("[data-share-item]")) return shareItem(modalItemId || $("#modal-body .buy-row a")?.href?.match(/id=(\d+)/)?.[1]);
    if (t.closest("[data-toggle-desc]")) {
      const box = $(".item-info");
      const btn = t.closest("[data-toggle-desc]");
      if (box) {
        const on = box.classList.toggle("desc-pt-only");
        btn.textContent = on ? "Ver original 中文" : "Ver só PT";
      }
      return;
    }
    if (t.closest("[data-copy-pt]")) {
      const box = $("#item-desc-pt");
      const text = box && !box.hidden && box.textContent.trim() ? box.textContent.trim() : ($(".item-desc")?.textContent.trim() || "");
      return text ? copyText(text, "Título traduzido copiado!") : toast("Tradução ainda carregando…");
    }

    const vbtn = t.closest("[data-variant-index]");
    if (vbtn) return selectVariant(Number(vbtn.dataset.variantIndex));

    // galeria / lightbox
    if (t.closest("[data-gallery-retry]")) return loadDetail(findItem(gallery.id), modalToken, true);
    const gNav = t.closest("[data-gallery-nav]");
    if (gNav) return setGallery(gallery.idx + Number(gNav.dataset.galleryNav));
    const gThumb = t.closest("[data-gallery-thumb]");
    if (gThumb) return setGallery(Number(gThumb.dataset.galleryThumb));
    if (t.closest("[data-gallery-zoom]") || t.closest(".gallery-main")) return openLightbox();
    if (t.closest("[data-lightbox-close]") || (t.classList && t.classList.contains("lightbox"))) return closeLightbox();
    const lbNav = t.closest("[data-lightbox-nav]");
    if (lbNav) return lightboxNav(Number(lbNav.dataset.lightboxNav));

    // falar com o vendedor
    if (t.closest("[data-contact-toggle]")) {
      const panel = $("#contact-panel");
      if (panel) {
        panel.hidden = !panel.hidden;
        if (!panel.hidden) $("#contact-text")?.focus();
      }
      return;
    }
    const tpl = t.closest("[data-contact-template]");
    if (tpl) {
      const ta = $("#contact-text");
      if (ta) {
        ta.value = tpl.dataset.contactTemplate;
        ta.focus();
      }
      return;
    }
    const ask = t.closest("[data-copy-ask]");
    if (ask) return copyAsk(ask.dataset.id || modalItemId);
    const send = t.closest("[data-contact-send]");
    if (send) return sendMessage(send);
    const contactTr = t.closest("[data-contact-translate]");
    if (contactTr) return translateContactMessage(contactTr);

    // vendedores / catálogo local
    const sellerOpen = t.closest("[data-seller-catalog-open]");
    if (sellerOpen) return openSellersView(sellerOpen.dataset.sellerId || "");
    const sellerImp = t.closest("[data-seller-import]");
    if (sellerImp) return importSellerQuick(sellerImp.dataset.sellerId);
    const sellerView = t.closest("[data-seller-view]");
    if (sellerView) {
      const sid = sellerView.dataset.sellerView;
      sellerState.currentId = sid;
      sellerState.pendingSeller = "";
      history.replaceState(null, "", urlFor());
      loadSeller(sid, 1);
      return;
    }
    if (t.closest("[data-seller-close]")) {
      sellerState.currentId = "";
      sellerState.current = null;
      history.replaceState(null, "", `${location.pathname}?vendedores=1`);
      renderSellerDetail();
      renderSellersListActive();
      return;
    }
    const sellerSync = t.closest("[data-seller-sync]");
    if (sellerSync) {
      return syncSeller(
        sellerSync.dataset.sellerSync,
        Number(sellerSync.dataset.pages) || 5,
        sellerSync.dataset.reset === "1",
        sellerSync.dataset.grupo || "",
        sellerSync.dataset.grupoNome || ""
      );
    }
    const sellerWatch = t.closest("[data-seller-watch]");
    if (sellerWatch) return toggleSellerWatch(sellerWatch.dataset.sellerWatch, sellerWatch.dataset.monitorar === "1");
    const sellerAi = t.closest("[data-seller-ai]");
    if (sellerAi) return aiSellerSummary(sellerAi.dataset.sellerAi);
    if (t.closest("#compare-sellers-btn")) return compareSellers();
    if (t.closest("#sync-all-sellers-btn")) return syncAllSellers();
    if (t.closest("#migrate-groups-btn")) return syncSellerGroups();
    if (t.closest("#import-search-sellers-btn")) return importSearchSellers();
    if (t.closest("[data-ai-compare]")) return aiCompare();
    if (t.closest("[data-send-digest]")) return sendDigestNow();
    if (t.closest("[data-login-start]")) return startGoofishLogin();
    if (t.closest("[data-login-status]")) return refreshLoginStatus();
    const sellerRemove = t.closest("[data-seller-remove]");
    if (sellerRemove) return removeSeller(sellerRemove.dataset.sellerRemove);
    const sellerGroup = t.closest("[data-seller-group]");
    if (sellerGroup) {
      return loadSeller(sellerState.currentId, 1, {
        grupo: sellerGroup.dataset.sellerGroup,
        grupoNome: sellerGroup.dataset.sellerGroupName || "",
      });
    }
    if (t.closest("#seller-load-more")) {
      if (sellerState.current && !sellerState.loadingSeller) {
        loadSeller(sellerState.currentId, Number(sellerState.current.page || 1) + 1);
      }
      return;
    }
    if (t.closest("#catalog-more")) {
      if (!sellerState.catalog.loading) searchCatalog((sellerState.catalog.page || 1) + 1, false);
      return;
    }

    const pageBtn = t.closest("[data-page]");
    if (pageBtn) {
      const n = Number(pageBtn.dataset.page);
      if (n >= 1 && n !== state.page) {
        state.page = n;
        history.replaceState(null, "", urlFor());
        els.grid.scrollIntoView({ behavior: "smooth", block: "start" });
        search(false);
      }
      return;
    }

    if (t.closest("[data-home]")) {
      e.preventDefault();
      return goHome();
    }

    const act = t.closest("[data-act]");
    if (act) {
      const { id, format } = act.dataset;
      if (act.dataset.act === "buy") return;
      if (act.dataset.act === "copy") return copyItem(id, format);
      if (act.dataset.act === "save") return toggleList(findItem(id));
      if (act.dataset.act === "compare") return toggleCompare(id);
      if (act.dataset.act === "open") return openItem(findItem(id));
    }

    const open = t.closest("[data-open]");
    if (open) return openPanel(open.dataset.open);
    const s = t.closest("[data-search]");
    if (s) return goSearch(s.dataset.search, s.dataset.global === "1" ? { global: true } : null);
    const tab = t.closest("[data-tab]");
    if (tab) return loadTab(tab.dataset.tab);

    const sort = t.closest("[data-sort]");
    if (sort) {
      const v = sort.dataset.sort;
      return changeFilters({ sort: v === "reduce" && state.filters.sort === "reduce" ? "relevance" : v });
    }
    const cond = t.closest("[data-cond]");
    if (cond) return changeFilters({ cond: cond.dataset.cond });
    const cap = t.closest("[data-cap]");
    if (cap) return changeFilters({ capacidade: cap.dataset.cap || "" });
    const pub = t.closest("[data-published]");
    if (pub) return changeFilters({ published: Number(pub.dataset.published) });
    if (t.closest("#global-toggle")) return changeFilters({ global: !state.filters.global });
    if (t.closest("#safe-new-btn")) {
      trustedOnly = true;
      const box = $("#trusted-only");
      if (box) box.checked = true;
      changeFilters({ cond: "novo", ocultar_iscas: true, sem_alertas: true, similares: true, sort: "best" });
      toast("Modo Compra segura (novo) ativado!");
      return;
    }
    if (t.closest("#save-search-alert-btn")) return openSaveSearchAlert();
    if (t.closest("[data-new-item-questions]")) {
      const note = $("#note");
      if (note) {
        note.value = [
          "请问是全新原封未拆封的吗？不是官翻、不是展示机、也不是拆封未用吧？",
          "价格是实价吗？不是定金吧？",
          "有官方发票和质保吗？保修期还有多久？",
          "请实拍未拆封包装盒和序列号标签的照片。",
        ].join("\n");
        toast("Perguntas para item novo preenchidas!");
      }
      return;
    }
    const rmSearch = t.closest("[data-remove-search]");
    if (rmSearch) {
      fetch("/api/watchlist", {
        method: "POST",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify({ acao: "remove-search", id: rmSearch.dataset.removeSearch }),
      }).then(() => loadSavedSearches());
      return;
    }
    if (t.closest("[data-check-searches]")) {
      toast("Verificando alertas de busca…");
      fetch("/api/watchlist", {
        method: "POST",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify({ acao: "check-searches" }),
      })
        .then((r) => r.json())
        .then((d) => {
          const n = (d.alertas || []).length;
          toast(n ? `${n} nova(s) oferta(s) encontrada(s)!` : "Nenhuma oferta nova dentro dos critérios agora.");
          loadSavedSearches();
        })
        .catch(() => toast("Erro ao verificar alertas de busca"));
      return;
    }
    if (t.closest("#check-sellers-btn")) return checkSellersBatch(state.items.map((x) => x.id), { manual: true });
    if (t.closest("#expand-toggle")) return changeFilters({ similares: !state.filters.similares });
    if (t.closest("[data-expand-search]")) return changeFilters({ similares: true });
    if (t.closest("[data-search-original]")) return changeFilters({ usar_original: true });
    if (t.closest("[data-search-translated]")) return changeFilters({ usar_original: false });
    if (t.closest("#load-more")) {
      state.page += 1;
      return search(false);
    }
    if (t.closest("[data-retry]")) return state.view === "search" ? search(true, { force: true }) : loadTab(state.tab);
    if (t.closest("[data-clear]")) return changeFilters({ ...DEFAULT_FILTERS(), ocultar_iscas: false });

    const retry = t.closest("[data-similar-retry]");
    if (retry) {
      $("#similar").innerHTML = `<div class="similar-row">${skeletons(4)}</div>`;
      return loadSimilar(findItem(retry.dataset.similarRetry), modalToken);
    }
    if (t.closest("[data-copy-note]")) {
      const note = $("#note").value.trim();
      return note ? copyText(note, "Recado copiado!") : toast("Marque uma pergunta ou selecione uma versão");
    }
    const remove = t.closest("[data-remove]");
    if (remove) {
      setList(getList().filter((x) => x.id !== remove.dataset.remove));
      $$(`.card [data-act="save"][data-id="${CSS.escape(remove.dataset.remove)}"]`).forEach((b) => {
        b.classList.remove("on");
        b.textContent = "♡";
      });
      return openList();
    }
    if (t.closest("[data-copy-all]")) {
      return copyText(getList().map((x) => textFor(x.id)).join("\n"), "Todos copiados!");
    }
    if (t.closest("[data-export]")) return exportCsv();
    if (t.closest("[data-open-compare]")) return openCompare();
    if (t.closest("[data-clear-compare]")) {
      compareIds = [];
      save(COMPARE_KEY, compareIds);
      syncCompareButtons();
      renderCompareBar();
      if ($(".compare-table")) closeModal();
      return;
    }
    if (t.closest("[data-export-compare]")) return exportCompareCsv();
    const crem = t.closest("[data-compare-remove]");
    if (crem) {
      toggleCompare(crem.dataset.compareRemove);
      if (compareIds.length >= 2) openCompare();
      else closeModal();
      return;
    }
    if (t.closest("[data-check-prices]")) return checkPrices(false);
    if (t.closest("[data-export-backup]")) return exportBackup();
    if (t.closest("[data-import-backup]")) return $("#import-backup")?.click();
    if (t.closest("#img-search-btn")) return openImageSearch();
    if (t.closest("[data-run-image]")) return runImageSearch();
    if (t.closest("[data-clear-list]")) {
      const bar = $("#clear-list-confirm");
      if (bar) bar.hidden = false;
      return;
    }
    if (t.closest("[data-clear-list-no]")) {
      const bar = $("#clear-list-confirm");
      if (bar) bar.hidden = true;
      return;
    }
    if (t.closest("[data-clear-list-yes]")) {
      setList([]);
      $$('.card [data-act="save"]').forEach((b) => {
        b.classList.remove("on");
        b.textContent = "♡";
      });
      return openList();
    }
  });

  document.addEventListener("change", (e) => {
    const t = e.target;
    if (t.id === "page-size") {
      const v = Number(t.value);
      state.pageSize = PAGE_SIZES.includes(v) ? v : 24;
      save(PAGE_KEY, state.pageSize);
      if (state.view === "search") {
        history.replaceState(null, "", urlFor());
        search(true);
      } else loadTab(state.tab);
      return;
    }
    if (t.id === "br-price") {
      brPrice = Math.max(0, num(t.value));
      save(BR_PRICE_KEY, brPrice || "");
      refreshBuyScores();
      return;
    }
    if (t.id === "trusted-only") {
      trustedOnly = !!t.checked;
      applyTrustedFilter();
      if (trustedOnly) checkSellersBatch(state.items.map((x) => x.id), { manual: true });
      return;
    }
    if (t.id === "auto-translate") {
      state.autoTranslate = !!t.checked;
      save(TR_PREF_KEY, state.autoTranslate);
      if (state.autoTranslate) {
        translateCards();
        refreshModalTranslation();
      } else {
        restoreCardTranslations();
        const box = $("#item-desc-pt");
        if (box) box.hidden = true;
      }
      return;
    }
    if (t.matches("[data-quick]")) {
      const quick = $$("[data-quick]").filter((c) => c.checked).map((c) => c.dataset.quick);
      changeFilters({ quick });
    } else if (t.matches("[data-flag]")) {
      changeFilters({ [t.dataset.flag]: t.checked });
    } else if (t.matches("[data-question]")) {
      $("#note").value = $$("[data-question]")
        .filter((c) => c.checked)
        .map((c) => QUESTIONS[Number(c.dataset.question)][0])
        .join("\n");
    } else if (t.matches("[data-format-pref]")) {
      save(PREF_KEY, t.value);
    } else if (t.matches("[data-calc]")) {
      updateCalc(t.dataset.calc);
    } else if (t.id === "import-backup") {
      importBackupFile(t.files && t.files[0]);
    } else if (t.id === "watch-webhook") {
      saveWatchCfg({ webhook: t.value.trim() });
    } else if (t.id === "watch-auto") {
      saveWatchCfg({ auto: t.checked });
    }
  });
  document.addEventListener("input", (e) => {
    if (e.target.matches("[data-calc]")) updateCalc(e.target.dataset.calc);
  });

  let touchStart = null;
  document.addEventListener(
    "touchstart",
    (e) => {
      const zone = e.target.closest && e.target.closest(".gallery-main, .lightbox");
      if (!zone || gallery.imgs.length < 2) return;
      const t = e.touches[0];
      touchStart = { x: t.clientX, y: t.clientY };
    },
    { passive: true }
  );
  document.addEventListener(
    "touchend",
    (e) => {
      if (!touchStart) return;
      const t = e.changedTouches[0];
      const dx = t.clientX - touchStart.x;
      const dy = t.clientY - touchStart.y;
      touchStart = null;
      if (Math.abs(dx) < 40 || Math.abs(dx) < Math.abs(dy)) return;
      if (lightboxOpen) lightboxNav(dx < 0 ? 1 : -1);
      else setGallery(gallery.idx + (dx < 0 ? 1 : -1));
    },
    { passive: true }
  );

  document.addEventListener("keydown", (e) => {
    if (
      e.key === "/" &&
      !e.ctrlKey && !e.metaKey && !e.altKey &&
      els.modal.hidden &&
      !/INPUT|TEXTAREA|SELECT/.test(document.activeElement?.tagName || "")
    ) {
      e.preventDefault();
      els.q.focus();
      if (els.q.select) els.q.select();
      return;
    }
    if (lightboxOpen) {
      if (e.key === "Escape") return closeLightbox();
      if (e.key === "ArrowLeft") return lightboxNav(-1);
      if (e.key === "ArrowRight") return lightboxNav(1);
    }
    if (e.key === "Escape" && !els.modal.hidden) return closeModal();
    if (
      !els.modal.hidden &&
      gallery.imgs.length > 1 &&
      (e.key === "ArrowLeft" || e.key === "ArrowRight") &&
      !/INPUT|TEXTAREA/.test(document.activeElement?.tagName || "")
    ) {
      e.preventDefault();
      return setGallery(gallery.idx + (e.key === "ArrowLeft" ? -1 : 1));
    }
    if ((e.key === "Enter" || e.key === " ") && e.target.matches(".card")) {
      e.preventDefault();
      openItem(findItem(e.target.dataset.id));
    }
  });

  // ao passar o mouse no card, ja busca o detalhe (galeria completa) para abrir instantaneo
  document.addEventListener("pointerover", (e) => {
    const card = e.target.closest && e.target.closest(".card[data-id]");
    if (card) prefetchDetail(card.dataset.id);
  });

  // imagem quebrada vira o marcador (sem handlers inline)
  document.addEventListener(
    "error",
    (e) => {
      if (e.target.tagName !== "IMG") return;
      const ph = document.createElement("div");
      ph.className = "ph";
      ph.textContent = "🐟";
      e.target.replaceWith(ph);
    },
    true
  );

  $$(".dropdown").forEach((d) => d.addEventListener("mouseleave", () => d.classList.remove("closed")));

  window.addEventListener("popstate", () => {
    closeModal();
    readUrl();
    render();
  });

  async function refreshModalTranslation() {
    if (els.modal.hidden || !state.autoTranslate) return;
    const box = $("#item-desc-pt");
    const descEl = $(".item-desc");
    if (!box || !descEl) return;
    const text = descEl.textContent.trim();
    if (!text) return;
    const cached = trGet(text);
    if (cached) {
      box.hidden = false;
      box.textContent = cached;
      return;
    }
    try {
      const arr = await translateBatch([text]);
      if (els.modal.hidden || !box.isConnected || descEl.textContent.trim() !== text) return;
      if (arr && arr[0]) {
        box.hidden = false;
        box.textContent = arr[0];
      }
    } catch {}
  }

  /* ---------- inicio ---------- */
  async function boot() {
    state.pageSize = Number(load(PAGE_KEY, 24)) || 24;
    if (!PAGE_SIZES.includes(state.pageSize)) state.pageSize = 24;
    state.autoTranslate = load(TR_PREF_KEY, true) !== false;
    brPrice = Math.max(0, num(load(BR_PRICE_KEY, 0)));
    if (els.pageSize) els.pageSize.value = String(state.pageSize);
    if (els.autoTranslate) els.autoTranslate.checked = state.autoTranslate;
    $("#categories").innerHTML = CATEGORIES.map(
      ([icon, links]) =>
        `<div class="cate-row"><span class="icon">${icon}</span>${links
          .map(([label, q]) => `<button type="button" data-search="${esc(q)}">${esc(label)}</button>`)
          .join("<i>/</i>")}</div>`
    ).join("");
    renderHot();
    renderCount();
    loadAiConfig();
    const [rate, status] = await Promise.allSettled([api("/api/rate"), api("/api/status")]);
    if (rate.status === "fulfilled" && rate.value.cny_brl) {
      state.cnyBrl = rate.value.cny_brl;
      state.usdBrl = rate.value.usd_brl;
      els.rateNote.textContent = `¥1 ≈ ${brl(state.cnyBrl)} · ${rate.value.fonte}`;
    }
    state.logged = status.status === "fulfilled" && !!status.value.goofish.direct_available;
    if (status.status === "fulfilled" && status.value.catalogo) {
      sellerState.meta = { vendedores: status.value.catalogo.vendedores || 0, itens: status.value.catalogo.itens || 0 };
      if (els.sellersCount) {
        els.sellersCount.hidden = !sellerState.meta.vendedores;
        els.sellersCount.textContent = String(sellerState.meta.vendedores);
      }
    }
    compareIds = load(COMPARE_KEY, []).filter(Boolean);
    applyLoginState();
    readUrl();
    renderCompareBar();
    render();
    maybeOpenDeepLink();
    if ("serviceWorker" in navigator && location.protocol.startsWith("http")) {
      navigator.serviceWorker.register("/sw.js").catch(() => {});
    }
    // O servidor ja verifica watchlist e buscas-alvo em background; aqui so lemos novos alertas.
    setInterval(() => {
      if (watchCfg().auto && !document.hidden) pollWatchAlerts();
    }, 60 * 1000);
    setTimeout(pollWatchAlerts, 3000);
  }

  boot();
})();
