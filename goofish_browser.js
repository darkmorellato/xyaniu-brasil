#!/usr/bin/env node
/*
 * Executa chamadas mtop assinadas de dentro da própria página do Goofish
 * (fetch in-page), para o baxia anexar sozinho bx-ua/bx-umidtoken/bx_et.
 * É o mesmo caminho que o site usa; use quando `GOOFISH_BROWSER=1`.
 *
 * Uso:
 *   node goofish_browser.js feed
 *   node goofish_browser.js hitnum "荣耀Magic9 Pro Max"
 *   node goofish_browser.js search "荣耀Magic9 Pro Max" [--page 1]
 *   node goofish_browser.js recommend <itemId>
 *   node goofish_browser.js raw <api> '<payload-json>' [spm_cnt] [spm_pre]
 *
 * Opções: --cookies <arquivo.json> --proxy <url> --headed
 * Saída: JSON no stdout {ok, ret, data} ou {ok:false, error, ret}.
 */
const fs = require('fs');
const os = require('os');
const path = require('path');
const crypto = require('crypto');

const APP_KEY = '34839810';
const H5API_ORIGIN = 'https://h5api.m.goofish.com';
const UA = 'Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/131.0.0.0 Safari/537.36';
const md5 = (s) => crypto.createHash('md5').update(s).digest('hex');

function loadPlaywright() {
  for (const c of [process.env.PLAYWRIGHT_PATH, 'playwright', '/home/dark/.local/share/olimpo-tools/node/node_modules/playwright'].filter(Boolean)) {
    try { return require(c); } catch (_) {}
  }
  throw new Error('Playwright nao encontrado');
}

function argVal(name, def) {
  const i = process.argv.indexOf(name);
  return i >= 0 && process.argv[i + 1] && !process.argv[i + 1].startsWith('--') ? process.argv[i + 1] : def;
}

function parseProxy(raw) {
  if (!raw) return undefined;
  try {
    const u = new URL(raw);
    return { server: `${u.protocol}//${u.host}`, username: decodeURIComponent(u.username || ''), password: decodeURIComponent(u.password || '') };
  } catch (_) { return { server: raw }; }
}

function loadCookies(p) {
  if (!p) return [];
  if (!fs.existsSync(p)) return [];
  try {
    const raw = fs.readFileSync(p, 'utf8').replace(/^\uFEFF/, '').trim();
    if (!raw.startsWith('[') && !raw.startsWith('{')) {
      return raw.split(';').filter((s) => s.includes('=')).map((s) => {
        const i = s.indexOf('=');
        return { name: s.slice(0, i).trim(), value: s.slice(i + 1).trim(), domain: '.goofish.com', path: '/' };
      });
    }
    const j = JSON.parse(raw);
    if (Array.isArray(j)) return j.filter((c) => c && c.name).map((c) => ({ name: c.name, value: String(c.value ?? ''), domain: c.domain || '.goofish.com', path: c.path || '/', secure: c.secure !== false, httpOnly: !!c.httpOnly, sameSite: c.sameSite || 'None' }));
    if (Array.isArray(j.cookies)) return j.cookies.filter((c) => c && c.name).map((c) => ({ name: c.name, value: String(c.value ?? ''), domain: c.domain || '.goofish.com', path: c.path || '/', secure: c.secure !== false, httpOnly: !!c.httpOnly, sameSite: c.sameSite || 'None' }));
    return Object.entries(j).filter(([, v]) => typeof v !== 'object' && v != null).map(([name, value]) => ({ name, value: String(value), domain: '.goofish.com', path: '/', secure: true, sameSite: 'None' }));
  } catch (e) {
    console.error('Falha ao ler cookies:', e.message);
    return [];
  }
}

function buildUrl(api, dataJson, token, spmCnt, spmPre) {
  const t = Date.now();
  const sign = md5(`${token}&${t}&${APP_KEY}&${dataJson}`);
  const parts = [`jsv=2.7.2`, `appKey=${APP_KEY}`, `v=1.0`, `type=originaljson`, `accountSite=xianyu`, `dataType=json`, `timeout=20000`, `api=${api}`, `sessionOption=AutoLoginOnly`];
  if (spmCnt) parts.push(`spm_cnt=${spmCnt}`);
  if (spmPre) parts.push(`spm_pre=${spmPre}`);
  parts.push(`t=${t}`, `sign=${sign}`);
  return `${H5API_ORIGIN}/h5/${api}/1.0/?${parts.join('&')}`;
}

async function main() {
  const { chromium } = loadPlaywright();
  const args = process.argv.slice(2);
  const cmd = args[0];
  if (!cmd) throw new Error('comando ausente');
  const cookiesFile = argVal('--cookies', process.env.GOOFISH_COOKIES_FILE || path.join(os.homedir(), '.config', 'goofish-br', 'cookies.json'));
  const proxy = parseProxy(argVal('--proxy', process.env.GOOFISH_PROXY || ''));
  const headed = args.includes('--headed');
  const pageFlag = Number(argVal('--page', '1')) || 1;

  let api, payload, spmCnt = null, spmPre = null;
  if (cmd === 'search') {
    const q = args[1];
    api = 'mtop.taobao.idlemtopsearch.pc.search';
    payload = { pageNumber: pageFlag, keyword: q, fromFilter: false, rowsPerPage: 30, sortValue: '', sortField: '', customDistance: '', gps: '', propValueStr: {}, customGps: '', searchReqFromPage: 'pcSearch', extraFilterValue: '{}', userPositionJson: '{}' };
    spmCnt = 'a21ybx.search.0.0'; spmPre = 'a21ybx.home.searchInput.0';
  } else if (cmd === 'recommend') {
    api = 'mtop.taobao.idle.item.web.recommend.list';
    payload = { itemId: String(args[1] || '').replace(/\D/g, ''), categoryId: '', pageNum: pageFlag, pageSize: 30, reqFrom: 'xianyuweb' };
    spmCnt = 'a21ybx.item.0.0';
  } else if (cmd === 'hitnum') {
    api = 'mtop.taobao.idle.filter.hitnum.pc.get';
    payload = { pageNumber: 1, keyword: args[1] || '', rowsPerPage: 30, searchReqFromPage: 'pcSearch', extraFilterValue: '{}', userPositionJson: '{}', customDistance: '', customGps: '', gps: '' };
    spmCnt = 'a21ybx.search.0.0'; spmPre = 'a21ybx.home.searchInput.0';
  } else if (cmd === 'suggest') {
    api = 'mtop.taobao.idlemtopsearch.pc.search.suggest';
    payload = { inputWords: args[1] || '', searchReqFromPage: 'xyPcHome', bucketId: 30, type: 0 };
    spmCnt = 'a21ybx.search.0.0'; spmPre = 'a21ybx.home.searchInput.0';
  } else if (cmd === 'feed') {
    api = 'mtop.taobao.idlehome.home.webpc.feed';
    payload = { pageNumber: pageFlag };
    spmCnt = 'a21ybx.home.0.0';
  } else if (cmd === 'raw') {
    api = args[1];
    payload = JSON.parse(args[2] || '{}');
    spmCnt = args[3] || null;
    spmPre = args[4] || null;
  } else {
    throw new Error('comando desconhecido: ' + cmd);
  }

  const launchOpts = { headless: !headed, channel: 'chromium', args: ['--disable-blink-features=AutomationControlled', '--no-sandbox'] };
  if (proxy) launchOpts.proxy = proxy;
  const browser = await chromium.launch(launchOpts);
  try {
    const ctx = await browser.newContext({
      viewport: { width: 1366, height: 900 },
      locale: 'zh-CN',
      timezoneId: 'America/Sao_Paulo',
      userAgent: UA,
      extraHTTPHeaders: { 'Accept-Language': 'zh-CN,zh;q=0.9,pt-BR;q=0.8' },
    });
    await ctx.addInitScript(() => { try { Object.defineProperty(navigator, 'webdriver', { get: () => undefined }); } catch (_) {} });
    const cookies = loadCookies(cookiesFile);
    if (cookies.length) await ctx.addCookies(cookies);
    const page = await ctx.newPage();
    await page.goto('https://www.goofish.com/', { waitUntil: 'domcontentloaded', timeout: 60000 });

    let token = '';
    const started = Date.now();
    while (Date.now() - started < 20000) {
      const tk = (await ctx.cookies()).find((c) => c.name === '_m_h5_tk');
      if (tk && tk.value) { token = tk.value.split('_')[0]; break; }
      await page.waitForTimeout(500);
    }
    if (!token) throw new Error('token _m_h5_tk nao apareceu (pagina bloqueada?)');

    const dataJson = JSON.stringify(payload);
    const url = buildUrl(api, dataJson, token, spmCnt, spmPre);
    const body = 'data=' + encodeURIComponent(dataJson);
    const result = await page.evaluate(async ({ url, body }) => {
      const race = (p, ms) => Promise.race([p, new Promise((r) => setTimeout(() => r({ timeout: true }), ms))]);
      try {
        const res = await race(fetch(url, {
          method: 'POST', credentials: 'include', cache: 'no-store',
          headers: { 'content-type': 'application/x-www-form-urlencoded', accept: 'application/json' },
          body,
        }), 22000);
        if (res && res.timeout) return { ok: false, error: 'timeout', ret: '' };
        const text = await race(res.text(), 6000);
        if (text && text.timeout) return { ok: false, error: 'timeout_body', ret: '' };
        let j = null;
        try { j = JSON.parse(text); } catch (_) { return { ok: false, error: 'non_json', ret: String(text).slice(0, 300) }; }
        const ret = Array.isArray(j.ret) ? j.ret.join(' | ') : String(j.ret || '');
        const ok = ret.includes('SUCCESS');
        return { ok, ret, data: j.data ?? null, error: ok ? undefined : (ret.includes('RGV587') || ret.includes('SESSION_EXPIRED') || ret.includes('USER_VALIDATE') ? 'login_required' : ret) };
      } catch (e) {
        return { ok: false, error: String(e), ret: '' };
      }
    }, { url, body });
    console.log(JSON.stringify(result));
    process.exitCode = result.ok ? 0 : 3;
  } finally {
    await browser.close();
  }
}

main().catch((e) => {
  console.log(JSON.stringify({ ok: false, error: String(e && e.message ? e.message : e), ret: '' }));
  process.exit(1);
});
