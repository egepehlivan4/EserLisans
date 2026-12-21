// Lighthouse masaüstü ölçümü (NFR-PER-1: LCP < 2 sn, NFR-KAL-3: erişilebilirlik >= 90).
// Sayfalar: giriş (/login), eser arama (/buyer, katalog sekmesi), talepler (/buyer?sozlesme=0 → talepler sekmesi).
// Arayüzden giriş yapılır (belirteç sekmenin sessionStorage'ında), aynı sekmede ölçülür. Her sayfa OLCUM_TEKRAR
// kez (varsayılan 3) ölçülür; medyan raporlanır. Her ölçümden sonra doğru sekmenin dolu açıldığı denetlenir.
//   cd scripts/olcum && npm install && node lighthouse.mjs
// Ortam: OLCUM_ADRESI (https://localhost), CHROME_YOLU (macOS Chrome), hesap: hesap.json (hazirla.py yazar).
import fs from 'node:fs';
import puppeteer from 'puppeteer-core';
import { startFlow, desktopConfig } from 'lighthouse';

const BASE = process.env.OLCUM_ADRESI ?? 'https://localhost';
const RUNS = Number(process.env.OLCUM_TEKRAR ?? 3);
const CHROME = process.env.CHROME_YOLU ?? '/Applications/Google Chrome.app/Contents/MacOS/Google Chrome';
const { email, password } = JSON.parse(fs.readFileSync(new URL('./hesap.json', import.meta.url), 'utf8'));
const config = {
  ...desktopConfig,
  settings: { ...desktopConfig.settings, disableStorageReset: true, onlyCategories: ['performance', 'accessibility'] },
};

const browser = await puppeteer.launch({
  executablePath: CHROME, headless: true, args: ['--ignore-certificate-errors'], acceptInsecureCerts: true,
});
const results = {};
const add = (name, lhr, check) => {
  const a11yIds = new Set(lhr.categories.accessibility.auditRefs.map((r) => r.id));
  (results[name] ??= []).push({
    lcp: lhr.audits['largest-contentful-paint'].numericValue,
    a11y: Math.round(lhr.categories.accessibility.score * 100),
    perf: Math.round(lhr.categories.performance.score * 100),
    failed: Object.values(lhr.audits).filter((a) => a.score === 0 && a11yIds.has(a.id)).map((a) => a.id),
    check,
  });
};
// Ölçülen sekme gerçekten açık ve dolu mu (oturum düşerse /login'e döner, sekme boş kalırsa satır olmaz)
const pageState = (page) => page.evaluate(() => ({
  path: location.pathname,
  tab: document.querySelector('[aria-selected="true"], .tab.active, button.active')?.textContent.trim() ?? null,
  rows: document.querySelectorAll('tbody tr').length,
}));

for (let i = 0; i < RUNS; i++) {
  const page = await browser.newPage();
  let flow = await startFlow(page, { config });
  await flow.navigate(`${BASE}/login`);
  add('giris', (await flow.createFlowResult()).steps[0].lhr, await pageState(page));

  await page.type('#login-email', email);
  await page.type('#login-password', password);
  await page.click('button[type=submit]');
  await page.waitForFunction(() => location.pathname.startsWith('/buyer'), { timeout: 15000 });

  flow = await startFlow(page, { config });
  await flow.navigate(`${BASE}/buyer`);
  const catalogState = await pageState(page);
  await flow.navigate(`${BASE}/buyer?sozlesme=0`);
  const requestsState = await pageState(page);
  const fr = await flow.createFlowResult();
  add('eser_arama', fr.steps[0].lhr, catalogState);
  add('talepler', fr.steps[1].lhr, requestsState);
  await page.close();
}
await browser.close();

const med = (a) => [...a].sort((x, y) => x - y)[Math.floor(a.length / 2)];
for (const [name, rs] of Object.entries(results)) {
  console.log(JSON.stringify({
    sayfa: name,
    lcp_ms: rs.map((r) => Math.round(r.lcp)),
    lcp_medyan_ms: Math.round(med(rs.map((r) => r.lcp))),
    erisilebilirlik: rs.map((r) => r.a11y),
    performans: rs.map((r) => r.perf),
    basarisiz_erisilebilirlik_denetimleri: [...new Set(rs.flatMap((r) => r.failed))],
    sayfa_durumu: rs[0].check,
  }));
}
