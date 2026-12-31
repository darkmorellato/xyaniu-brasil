#!/usr/bin/env node
/*
 * Envia uma mensagem ao vendedor pelo chat web do Goofish (IM) usando Chromium
 * com os cookies salvos por goofish_login.js.
 *
 * Uso:
 *   node goofish_im.js <itemId> <sellerId> "<mensagem>"
 *   node goofish_im.js <itemId> <sellerId> "<mensagem>" --headed
 *   node goofish_im.js <itemId> <sellerId> "<mensagem>" --cookies /caminho.json
 *
 * Saída: JSON {ok, error?, enviado?, url?}. Código 0=ok, 3=login necessário, 1=erro.
 */
const fs = require('fs');
const os = require('os');
const path = require('path');

const UA =
  'Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/131.0.0.0 Safari/537.36';

function loadPlaywright() {
  for (const c of [
    process.env.PLAYWRIGHT_PATH,
    'playwright',
    '/home/dark/.local/share/olimpo-tools/node/node_modules/playwright',
  ].filter(Boolean)) {
    try {
      return require(c);
    } catch (_) {}
  }
  throw new Error('Playwright não encontrado. Instale com: npm i playwright && npx playwright install chromium');
}

function argVal(name, def) {
  const i = process.argv.indexOf(name);
  return i >= 0 && process.argv[i + 1] && !process.argv[i + 1].startsWith('--') ? process.argv[i + 1] : def;
}

function parseProxy(raw) {
  if (!raw) return undefined;
  try {
    const u = new URL(raw);
    return {
      server: `${u.protocol}//${u.host}`,
      username: decodeURIComponent(u.username || ''),
      password: decodeURIComponent(u.password || ''),
    };
  } catch (_) {
    return { server: raw };
  }
}

function loadCookies(p) {
  if (!p || !fs.existsSync(p)) return [];
  try {
    const raw = fs.readFileSync(p, 'utf8').replace(/^\uFEFF/, '').trim();
    if (!raw.startsWith('[') && !raw.startsWith('{')) {
      return raw
        .split(';')
        .filter((s) => s.includes('='))
        .map((s) => {
          const i = s.indexOf('=');
          return { name: s.slice(0, i).trim(), value: s.slice(i + 1).trim(), domain: '.goofish.com', path: '/' };
        });
    }
    const j = JSON.parse(raw);
    const arr = Array.isArray(j) ? j : Array.isArray(j.cookies) ? j.cookies : null;
    if (arr) {
      return arr
        .filter((c) => c && c.name)
        .map((c) => ({
          name: c.name,
          value: String(c.value ?? ''),
          domain: c.domain || '.goofish.com',
          path: c.path || '/',
          secure: c.secure !== false,
          httpOnly: !!c.httpOnly,
          sameSite: c.sameSite || 'None',
        }));
    }
    return Object.entries(j)
      .filter(([, v]) => typeof v !== 'object' && v != null)
      .map(([name, value]) => ({ name, value: String(value), domain: '.goofish.com', path: '/', secure: true, sameSite: 'None' }));
  } catch (e) {
    return [];
  }
}

function hasLoginCookie(cookies) {
  return cookies.some((c) => c.name === 'unb' && String(c.value || '').trim());
}

(async () => {
  const itemId = String(process.argv[2] || '').replace(/\D/g, '');
  const sellerId = String(process.argv[3] || '').trim();
  const texto = String(process.argv[4] || '').trim();
  if (!itemId || !sellerId || !texto) {
    console.log(JSON.stringify({ ok: false, error: 'uso: node goofish_im.js <itemId> <sellerId> "<mensagem>"' }));
    process.exit(1);
  }

  const cookiesFile =
    argVal('--cookies', process.env.GOOFISH_COOKIES_FILE || process.env.GOOFISH_COOKIES || '') ||
    path.join(os.homedir(), '.config', 'goofish-br', 'cookies.json');
  const proxy = parseProxy(argVal('--proxy', process.env.GOOFISH_PROXY || ''));
  const headed = process.argv.includes('--headed');
  const timeoutMs = Number(argVal('--timeout', '60000')) || 60000;

  const cookies = loadCookies(cookiesFile);
  if (!hasLoginCookie(cookies)) {
    console.log(
      JSON.stringify({
        ok: false,
        error: 'login_required',
        detail: 'Cookies de login (unb) não encontrados. Rode: node goofish_login.js',
      })
    );
    process.exit(3);
  }

  const { chromium } = loadPlaywright();
  const launchOpts = {
    headless: !headed,
    channel: 'chromium',
    args: ['--disable-blink-features=AutomationControlled', '--no-sandbox'],
  };
  if (proxy) launchOpts.proxy = proxy;

  const browser = await chromium.launch(launchOpts);
  try {
    const ctx = await browser.newContext({
      viewport: { width: 1366, height: 900 },
      locale: 'zh-CN',
      timezoneId: 'Asia/Shanghai',
      userAgent: UA,
      extraHTTPHeaders: { 'Accept-Language': 'zh-CN,zh;q=0.9' },
    });
    await ctx.addInitScript(() => {
      try {
        Object.defineProperty(navigator, 'webdriver', { get: () => undefined });
      } catch (_) {}
    });
    await ctx.addCookies(cookies);
    const page = await ctx.newPage();
    const url = `https://www.goofish.com/im?itemId=${encodeURIComponent(itemId)}&peerUserId=${encodeURIComponent(sellerId)}`;
    await page.goto(url, { waitUntil: 'domcontentloaded', timeout: timeoutMs });

    // Se foi parar no login, avisa
    await page.waitForTimeout(3500);
    const current = page.url();
    if (/login|passport/i.test(current)) {
      console.log(JSON.stringify({ ok: false, error: 'login_required', detail: `Redirecionado para login: ${current}` }));
      process.exit(3);
    }

    // Caixa de mensagem: tenta seletores comuns do chat web
    const selectors = [
      'textarea',
      '[contenteditable="true"][role="textbox"]',
      '[contenteditable="true"]',
      '.chat-input textarea',
      '[class*="chat"] textarea',
      '[class*="input"] [contenteditable="true"]',
      '[class*="editor"] [contenteditable="true"]',
    ];
    let input = null;
    const started = Date.now();
    while (Date.now() - started < 15000 && !input) {
      for (const sel of selectors) {
        const loc = page.locator(sel).first();
        try {
          if ((await loc.count()) && (await loc.isVisible())) {
            input = loc;
            break;
          }
        } catch (_) {}
      }
      if (!input) await page.waitForTimeout(500);
    }
    if (!input) {
      const bodyText = (await page.evaluate(() => document.body.innerText)).replace(/\s+/g, ' ').slice(0, 180);
      console.log(
        JSON.stringify({
          ok: false,
          error: 'input_not_found',
          detail: `Não achei a caixa de mensagem do chat (página: ${bodyText})`,
          url,
        })
      );
      process.exit(1);
    }

    await input.click();
    await page.keyboard.insertText(texto);
    await page.waitForTimeout(400);

    // Botão enviar (texto 发送) ou Enter
    let sent = false;
    const sendSelectors = [
      'button:has-text("发送")',
      '[role="button"]:has-text("发送")',
      'button[class*="send"]',
      '[class*="send"]:has-text("发送")',
    ];
    for (const sel of sendSelectors) {
      const b = page.locator(sel).first();
      try {
        if ((await b.count()) && (await b.isVisible()) && (await b.isEnabled())) {
          await b.click();
          sent = true;
          break;
        }
      } catch (_) {}
    }
    if (!sent) {
      await page.keyboard.press('Enter');
      sent = true;
    }

    await page.waitForTimeout(2200);
    // Verifica se a mensagem aparece no corpo ou se o input foi limpo
    let verificou = false;
    try {
      const body = await page.evaluate(() => document.body.innerText);
      if (body.includes(texto)) verificou = true;
    } catch (_) {}
    console.log(JSON.stringify({ ok: true, enviado: texto, verificado: verificou, url }));
  } finally {
    await browser.close();
  }
})().catch((e) => {
  console.log(JSON.stringify({ ok: false, error: String(e && e.message ? e.message : e) }));
  process.exit(1);
});
