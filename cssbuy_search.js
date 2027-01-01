#!/usr/bin/env node
/*
 * Busca assistida no Xianyu pelo CSSBuy (quando a API direta pede verificação Cloudflare/Turnstile).
 *
 * Abre um Chromium já com a sessão salva (~/.config/goofish-br/cssbuy_session.json), vai para a
 * busca do CSSBuy, clica na aba 闲鱼 e aguarda o resultado da API /api/v3/search/result.
 * Se aparecer a janelinha "human verification", basta clicar nela na janela que abrir.
 *
 * Uso:
 *   node cssbuy_search.js "llano散热器v12" [--page 1] [--timeout 120] [--headless]
 * Saída: última linha do stdout é JSON {ok:true, itens:[...]} ou {ok:false, error:"..."}
 */
const fs = require('fs');
const os = require('os');
const path = require('path');

function loadPlaywright() {
  const candidates = [
    process.env.PLAYWRIGHT_PATH,
    'playwright',
    '/home/dark/.local/share/olimpo-tools/node/node_modules/playwright',
  ].filter(Boolean);
  for (const c of candidates) {
    try { return require(c); } catch (_) {}
  }
  throw new Error('Playwright nao encontrado');
}

function argVal(name, def) {
  const i = process.argv.indexOf(name);
  return i >= 0 && process.argv[i + 1] && !process.argv[i + 1].startsWith('--') ? process.argv[i + 1] : def;
}

function parseIdFromUrl(u) {
  const m = String(u || '').match(/[?&](?:id|itemId)=(\d{5,})/);
  return m ? m[1] : '';
}

function normalize(x) {
  if (!x || typeof x !== 'object') return null;
  let oid = String(x.itemId || x.item_id || x.id || '').trim();
  if (!oid) oid = parseIdFromUrl(x.itemUrl);
  if (!oid) return null;
  const price = x.itemPrice !== undefined && x.itemPrice !== null ? x.itemPrice : (x.price !== undefined && x.price !== null ? x.price : 0);
  return {
    offerId: oid,
    title: String(x.itemName || x.title || ''),
    price,
    platform: 'xianyu',
    image: String(x.itemImage || x.image || x.picUrl || ''),
    storeName: String(x.sellerName || x.seller_name || x.shopName || x.nick || ''),
    city: String(x.area || x.city || x.province || ''),
    source: 'cssbuy',
  };
}

(async () => {
  const q = process.argv[2] && !process.argv[2].startsWith('--') ? process.argv[2] : argVal('--q', '');
  const pageNum = Number(argVal('--page', '1')) || 1;
  const timeoutSec = Number(argVal('--timeout', '120')) || 120;
  const headless = process.argv.includes('--headless');
  const sessionFile = argVal('--session', process.env.GOOFISH_CSSBUY_SESSION || path.join(os.homedir(), '.config', 'goofish-br', 'cssbuy_session.json'));

  const finish = (obj, code = 0) => {
    process.stdout.write(JSON.stringify(obj) + '\n');
    process.exit(code);
  };

  if (!q) return finish({ ok: false, error: 'informe o termo de busca' }, 2);
  let sess;
  try { sess = JSON.parse(fs.readFileSync(sessionFile, 'utf8')); } catch (e) { return finish({ ok: false, error: 'sessao CSSBuy nao encontrada: ' + e.message }, 2); }
  if (!sess || !sess.token) return finish({ ok: false, error: 'sessao CSSBuy sem token' }, 2);

  let chromium;
  try { ({ chromium } = loadPlaywright()); } catch (e) { return finish({ ok: false, error: e.message }, 2); }

  const browser = await chromium.launch({
    headless,
    channel: 'chromium',
    args: ['--disable-blink-features=AutomationControlled', '--no-sandbox'],
  });
  try {
    const ctx = await browser.newContext({
      viewport: { width: 1280, height: 900 },
      locale: 'en-US',
      userAgent: 'Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/131.0.0.0 Safari/537.36',
    });
    await ctx.addInitScript((s) => {
      try {
        localStorage.setItem('css-token', s.token);
        if (s.refresh_token) localStorage.setItem('css-refresh-token', s.refresh_token);
        if (s.device_id) localStorage.setItem('device_id', s.device_id);
        if (s.lang) localStorage.setItem('lang', s.lang);
      } catch (_) {}
      try { Object.defineProperty(navigator, 'webdriver', { get: () => undefined }); } catch (_) {}
    }, sess);
    const cookies = (sess.cookies || [])
      .filter((c) => c && c.name && c.domain && String(c.domain).includes('cssbuy'))
      .map((c) => ({ name: c.name, value: c.value, domain: c.domain, path: c.path || '/', expires: c.expires, httpOnly: !!c.httpOnly, secure: c.secure !== false, sameSite: c.sameSite || 'Lax' }));
    if (cookies.length) await ctx.addCookies(cookies);

    const page = await ctx.newPage();
    let captured = [];
    page.on('response', async (res) => {
      const u = res.url();
      if (!u.includes('/api/v3/search/keyword') && !u.includes('/api/v3/search/result')) return;
      try {
        const j = await res.json();
        const d = j && j.data;
        if (d && Array.isArray(d.searchTaskResultVOList) && d.searchTaskResultVOList.length) {
          captured = d.searchTaskResultVOList;
        }
      } catch (_) {}
    });
    const url = `https://www.cssbuy.com/shop/shopSearch?search=${encodeURIComponent(q)}&type=text`;
    console.error(`[cssbuy_search] abrindo CSSBuy para "${q}"...`);
    await page.goto(url, { waitUntil: 'domcontentloaded', timeout: 60000 }).catch(() => {});
    await page.waitForTimeout(3500);
    // fecha popups iniciais
    for (let i = 0; i < 3; i++) {
      await page.keyboard.press('Escape').catch(() => {});
      const btns = page.locator('.el-dialog__headerbtn');
      const n = await btns.count().catch(() => 0);
      for (let k = 0; k < Math.min(n, 3); k++) await btns.nth(k).click({ force: true }).catch(() => {});
      await page.waitForTimeout(250);
    }
    if (pageNum > 1) console.error('[cssbuy_search] atencao: pagina >1 usa o paginador do site (nao implementado no modo assistido)');
    const tab = page.locator('.el-tabs__item').filter({ hasText: '闲鱼' }).first();
    if (await tab.count().catch(() => 0)) {
      await tab.click({ force: true }).catch(async () => {
        await page.getByText('闲鱼', { exact: true }).first().click({ force: true }).catch(() => {});
      });
    } else {
      await page.getByText('闲鱼', { exact: true }).first().click({ force: true }).catch(() => {});
    }
    console.error('[cssbuy_search] se aparecer "human verification", clique na verificacao na janela aberta.');
    const started = Date.now();
    while (Date.now() - started < timeoutSec * 1000) {
      if (captured.length) break;
      if (page.isClosed()) break;
      await page.waitForTimeout(1000).catch(() => {});
    }
    if (!captured.length) return finish({ ok: false, error: 'sem resultados dentro do tempo (verificacao Cloudflare nao concluida ou busca vazia)' }, 3);
    const itens = captured.map(normalize).filter(Boolean);
    return finish({ ok: true, itens });
  } catch (e) {
    return finish({ ok: false, error: String(e && e.message ? e.message : e) }, 1);
  } finally {
    await browser.close().catch(() => {});
  }
})();
