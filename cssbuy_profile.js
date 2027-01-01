#!/usr/bin/env node
/*
 * Semeia o perfil persistente do Chromium (~/.config/goofish-br/cssbuy_profile) com a sessão salva
 * em cssbuy_session.json (token, refresh token, device_id e cookies do CSSBuy).
 * Assim o navegador aberto pelo servidor (sem automação/CDP) já entra logado no CSSBuy.
 *
 * Uso: node cssbuy_profile.js [--session arquivo.json] [--profile pasta]
 */
const fs = require('fs');
const os = require('os');
const path = require('path');

function loadPlaywright() {
  for (const c of [process.env.PLAYWRIGHT_PATH, 'playwright', '/home/dark/.local/share/olimpo-tools/node/node_modules/playwright'].filter(Boolean)) {
    try { return require(c); } catch (_) {}
  }
  throw new Error('Playwright nao encontrado');
}
function arg(name, def) {
  const i = process.argv.indexOf(name);
  return i >= 0 && process.argv[i + 1] && !process.argv[i + 1].startsWith('--') ? process.argv[i + 1] : def;
}

(async () => {
  const sessionFile = arg('--session', process.env.GOOFISH_CSSBUY_SESSION || path.join(os.homedir(), '.config', 'goofish-br', 'cssbuy_session.json'));
  const profileDir = arg('--profile', process.env.GOOFISH_CSSBUY_PROFILE || path.join(os.homedir(), '.config', 'goofish-br', 'cssbuy_profile'));
  let sess;
  try { sess = JSON.parse(fs.readFileSync(sessionFile, 'utf8')); } catch (e) {
    console.log(JSON.stringify({ ok: false, error: 'sessao CSSBuy nao encontrada: ' + e.message }));
    process.exit(2);
  }
  if (!sess || !sess.token) { console.log(JSON.stringify({ ok: false, error: 'sessao CSSBuy sem token' })); process.exit(2); }
  const { chromium } = loadPlaywright();
  fs.mkdirSync(profileDir, { recursive: true, mode: 0o700 });
  const ctx = await chromium.launchPersistentContext(profileDir, {
    headless: true,
    channel: 'chromium',
    args: ['--no-sandbox', '--disable-blink-features=AutomationControlled'],
    viewport: { width: 1280, height: 900 },
    locale: 'en-US',
  });
  try {
    const cookies = (sess.cookies || [])
      .filter((c) => c && c.name && c.domain && String(c.domain).includes('cssbuy'))
      .map((c) => ({ name: c.name, value: c.value, domain: c.domain, path: c.path || '/', expires: c.expires, httpOnly: !!c.httpOnly, secure: c.secure !== false, sameSite: c.sameSite || 'Lax' }));
    if (cookies.length) await ctx.addCookies(cookies);
    const page = ctx.pages()[0] || await ctx.newPage();
    await page.goto('https://www.cssbuy.com/', { waitUntil: 'domcontentloaded', timeout: 45000 }).catch(() => {});
    await page.evaluate((s) => {
      try {
        localStorage.setItem('css-token', s.token);
        if (s.refresh_token) localStorage.setItem('css-refresh-token', s.refresh_token);
        if (s.device_id) localStorage.setItem('device_id', s.device_id);
        localStorage.setItem('lang', s.lang || 'en');
      } catch (_) {}
    }, sess);
    await page.waitForTimeout(500);
    const st = fs.statSync(sessionFile);
    fs.writeFileSync(path.join(profileDir, '.goofish-session-mtime'), String(st.mtimeMs || st.mtime.getTime() || Date.now()));
    console.log(JSON.stringify({ ok: true, profile: profileDir }));
  } catch (e) {
    console.log(JSON.stringify({ ok: false, error: String(e && e.message ? e.message : e) }));
    process.exitCode = 1;
  } finally {
    await ctx.close().catch(() => {});
  }
})();
