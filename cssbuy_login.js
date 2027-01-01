#!/usr/bin/env node
/*
 * Abre o cssbuy.com num Chromium real para você entrar na sua conta CSSBuy e salva a
 * sessão (token do localStorage `css-token`, refresh token, device id e cookies) em
 * ~/.config/goofish-br/cssbuy_session.json (permissão 600) para o Goofish BR usar a
 * busca do Xianyu do CSSBuy como provedor extra.
 *
 * Uso:
 *   node cssbuy_login.js
 *   node cssbuy_login.js --out /caminho/sessao.json
 *   node cssbuy_login.js --timeout 300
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
  console.error('Playwright não encontrado. Instale com: npm i playwright && npx playwright install chromium');
  process.exit(1);
}

function arg(name, def) {
  const i = process.argv.indexOf(name);
  return i >= 0 && process.argv[i + 1] ? process.argv[i + 1] : def;
}

(async () => {
  const { chromium } = loadPlaywright();
  const out = arg('--out', process.env.GOOFISH_CSSBUY_SESSION || path.join(os.homedir(), '.config', 'goofish-br', 'cssbuy_session.json'));
  const timeoutSec = Number(arg('--timeout', '300')) || 300;
  const headless = process.argv.includes('--headless');

  console.log('Abrindo o CSSBuy em um Chromium...');
  if (!headless) console.log('Clique em "Login" no site e entre na sua conta CSSBuy normalmente (não compartilhe sua senha).');
  console.log('O script espera o token `css-token` aparecer no localStorage e salva a sessão automaticamente.');

  const browser = await chromium.launch({
    headless,
    channel: 'chromium',
    args: ['--disable-blink-features=AutomationControlled', '--no-sandbox'],
  });
  const ctx = await browser.newContext({
    viewport: { width: 1280, height: 900 },
    locale: 'en-US',
    userAgent: 'Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/131.0.0.0 Safari/537.36',
  });
  await ctx.addInitScript(() => {
    try { Object.defineProperty(navigator, 'webdriver', { get: () => undefined }); } catch (_) {}
  });
  const page = await ctx.newPage();
  await page.goto('https://www.cssbuy.com/', { waitUntil: 'domcontentloaded', timeout: 60000 }).catch(() => {});

  const started = Date.now();
  let saved = false;
  while (Date.now() - started < timeoutSec * 1000) {
    let data = null;
    try {
      data = await page.evaluate(() => ({
        token: localStorage.getItem('css-token') || '',
        refresh: localStorage.getItem('css-refresh-token') || '',
        device_id: localStorage.getItem('device_id') || '',
        lang: localStorage.getItem('lang') || '',
        userinfo: localStorage.getItem('userinfo') || localStorage.getItem('userInfo') || '',
      }));
    } catch (_) { /* navegando entre páginas */ }
    if (data && data.token) {
      const cookies = await ctx.cookies();
      const dir = path.dirname(out);
      fs.mkdirSync(dir, { recursive: true });
      const payload = {
        token: data.token,
        refresh_token: data.refresh || '',
        device_id: data.device_id || '',
        lang: data.lang || 'en',
        userinfo: (() => { try { return JSON.parse(data.userinfo || '{}'); } catch (_) { return {}; } })(),
        saved_at: Math.floor(Date.now() / 1000),
        cookies: cookies.map((c) => ({
          name: c.name, value: c.value, domain: c.domain, path: c.path,
          expires: c.expires, httpOnly: c.httpOnly, secure: c.secure, sameSite: c.sameSite,
        })),
      };
      fs.writeFileSync(out, JSON.stringify(payload, null, 2), { encoding: 'utf8', mode: 0o600 });
      try { fs.chmodSync(out, 0o600); } catch (_) {}
      console.log(`Login detectado (css-token). Sessão salva em ${out} (${cookies.length} cookies).`);
      console.log('Pronto. O Goofish BR já pode usar o CSSBuy como provedor extra (veja ⚙ Configurações).');
      saved = true;
      break;
    }
    await page.waitForTimeout(2000);
  }
  if (!saved) {
    console.error(`Tempo esgotado (${timeoutSec}s) aguardando o login do CSSBuy (css-token). Nada foi salvo.`);
    await browser.close();
    process.exit(2);
  }
  await page.waitForTimeout(800);
  await browser.close();
})();
