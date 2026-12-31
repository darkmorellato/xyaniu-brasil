#!/usr/bin/env node
/*
 * Abre o goofish.com num Chromium real para você entrar na sua conta Xianyu/Taobao
 * (QR code no app Xianyu, senha ou SMS) e salva os cookies em
 * ~/.config/goofish-br/cookies.json para o goofish_direct.py usar na busca direta.
 *
 * Uso:
 *   node goofish_login.js
 *   node goofish_login.js --out /caminho/cookies.json
 *   GOOFISH_PROXY=http://user:pass@host:port node goofish_login.js
 *   node goofish_login.js --headless   (só se você for exportar cookies de outro jeito)
 *
 * Segurança: o arquivo salvo contém seus cookies de sessão. Não compartilhe.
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

function arg(name, def) {
  const i = process.argv.indexOf(name);
  return i >= 0 && process.argv[i + 1] ? process.argv[i + 1] : def;
}

(async () => {
  const { chromium } = loadPlaywright();
  const out = arg('--out', process.env.GOOFISH_COOKIES_FILE || path.join(os.homedir(), '.config', 'goofish-br', 'cookies.json'));
  const headless = process.argv.includes('--headless');
  const timeoutSec = Number(arg('--timeout', '300')) || 300;
  const proxy = parseProxy(arg('--proxy', process.env.GOOFISH_PROXY || ''));

  const launchOpts = {
    headless,
    channel: 'chromium',
    args: ['--disable-blink-features=AutomationControlled', '--no-sandbox'],
  };
  if (proxy) launchOpts.proxy = proxy;

  console.log('Abrindo o Goofish em um Chromium...');
  if (!headless) console.log('Entre com sua conta Xianyu/Taobao na janela que abrir (QR code no app Xianyu, senha ou SMS).');
  console.log('O script espera o cookie de login (`unb`) aparecer e salva tudo automaticamente.');

  const browser = await chromium.launch(launchOpts);
  const ctx = await browser.newContext({
    viewport: { width: 1280, height: 900 },
    locale: 'zh-CN',
    userAgent: 'Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/131.0.0.0 Safari/537.36',
  });
  await ctx.addInitScript(() => {
    try { Object.defineProperty(navigator, 'webdriver', { get: () => undefined }); } catch (_) {}
  });
  const page = await ctx.newPage();
  await page.goto('https://www.goofish.com/', { waitUntil: 'domcontentloaded', timeout: 60000 }).catch(() => {});

  const started = Date.now();
  let saved = false;
  while (Date.now() - started < timeoutSec * 1000) {
    const cookies = await ctx.cookies();
    const names = new Set(cookies.map((c) => c.name));
    if (names.has('unb')) {
      const dir = path.dirname(out);
      fs.mkdirSync(dir, { recursive: true });
      const rows = cookies.map((c) => ({
        name: c.name,
        value: c.value,
        domain: c.domain,
        path: c.path,
        expires: c.expires,
        httpOnly: c.httpOnly,
        secure: c.secure,
        sameSite: c.sameSite,
      }));
      fs.writeFileSync(out, JSON.stringify(rows, null, 2), { encoding: 'utf8', mode: 0o600 });
      try { fs.chmodSync(out, 0o600); } catch (_) {}
      console.log(`Login detectado (cookie unb). ${rows.length} cookies salvos em ${out}`);
      console.log('Pronto. Agora a busca direta do Goofish fica disponível no Goofish BR.');
      saved = true;
      break;
    }
    await page.waitForTimeout(2000);
  }
  if (!saved) {
    console.error(`Tempo esgotado (${timeoutSec}s) aguardando o cookie de login (unb). Nada foi salvo.`);
    await browser.close();
    process.exit(2);
  }
  await page.waitForTimeout(800);
  await browser.close();
})();
