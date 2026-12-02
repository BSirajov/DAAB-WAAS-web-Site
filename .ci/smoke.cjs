'use strict';
// npm run smoke; CI_RUNTIME overrides release/runtime. Never sends a real POST.
const fs = require('node:fs');
const path = require('node:path');
const os = require('node:os');
const http = require('node:http');
const { chromium } = require('playwright');
const policy = require('./policy.json');
const rootArg = process.argv.indexOf('--root');
const root = path.resolve(rootArg >= 0 ? process.argv[rootArg + 1] : (process.env.CI_RUNTIME || path.join(__dirname, '../release/runtime')));
const output = process.env.CI_ARTIFACTS || path.join(os.tmpdir(), 'daab-smoke-failures');
const failures = [];
const results = [];
const mocks = [];
const mime = {'.html':'text/html; charset=utf-8','.js':'text/javascript','.css':'text/css','.json':'application/json','.svg':'image/svg+xml','.jpg':'image/jpeg','.png':'image/png','.webp':'image/webp','.xml':'application/xml','.woff2':'font/woff2'};
function assert(value, code) { if (!value) throw new Error(code); }
function emit(result) {
  fs.mkdirSync(output, {recursive:true});
  fs.writeFileSync(path.join(output, 'smoke.json'), JSON.stringify(result));
  process.stdout.write(JSON.stringify(result) + '\n');
}
function safePath(url) {
  const name = decodeURIComponent(new URL(url, 'http://local').pathname);
  const resolved = path.resolve(root, '.' + name);
  if (resolved !== root && !resolved.startsWith(root + path.sep)) return null;
  return resolved;
}
async function main() {
  assert(fs.existsSync(root), 'runtime.missing');
  const server = http.createServer((req, res) => {
    if (!['GET','HEAD'].includes(req.method)) { res.writeHead(405); return res.end(); }
    const u = new URL(req.url, 'http://local');
    const mock = policy.csrf_mock;
    if (mock && u.pathname === mock.path && u.search === mock.query) {
      mocks.push('csrf.get.synthetic');
      res.writeHead(200, {'Content-Type':'application/json','Cache-Control':'no-store'});
      return res.end(JSON.stringify(mock.response));
    }
    let file;
    try { file = safePath(req.url); } catch { res.writeHead(400); return res.end(); }
    if (!file) { res.writeHead(403); return res.end(); }
    if (fs.existsSync(file) && fs.statSync(file).isDirectory()) file = path.join(file, 'index.html');
    let status = 200;
    if (!fs.existsSync(file) || file.endsWith('.php')) { file = path.join(root, '404.html'); status = 404; }
    if (!fs.existsSync(file)) { res.writeHead(404); return res.end(); }
    res.writeHead(status, {'Content-Type':mime[path.extname(file)] || 'application/octet-stream','Cache-Control':'no-store'});
    if (req.method === 'HEAD') return res.end();
    fs.createReadStream(file).pipe(res);
  });
  await new Promise(resolve => server.listen(0, '127.0.0.1', resolve));
  const origin = `http://127.0.0.1:${server.address().port}`;
  let browser;
  try {
    browser = await chromium.launch({headless:true, ...(process.env.CI_BROWSER_CHANNEL ? {channel:process.env.CI_BROWSER_CHANNEL} : {})});
    for (const width of [1400,420]) {
      const context = await browser.newContext({viewport:{width,height:900},serviceWorkers:'block'});
      let active, phase = 'assertion', caseName = '';
      await context.route('**/*', async route => {
        const req = route.request();
        if (!['GET','HEAD'].includes(req.method())) {
          if (active) active.push('network.write_blocked');
          return route.abort();
        }
        // Keep all same-origin production references inside this runtime.
        const url = new URL(req.url());
        if (policy.same_origin_hosts.includes(url.hostname)) return route.continue({url:origin + url.pathname + url.search});
        if (url.origin !== origin && !['data:','blob:'].includes(url.protocol)) {
          return route.fulfill({status:200,contentType:'text/plain',body:''});
        }
        return route.continue();
      });
      const page = await context.newPage();
      page.setDefaultTimeout(8000);
      page.on('pageerror', error => {
        const frame = String(error.stack).match(/\/js\/([a-z0-9-]+\.js)(?:\?[^\s:)]*)?:(\d+):\d+/i);
        active?.push(frame ? `js.exception.${frame[1]}.line${frame[2]}` : 'js.exception');
      });
      page.on('console', msg => {
        // Chromium reports the intentionally missing navigation as a resource error.
        const expected404 = caseName === '404' && msg.location().url === origin + '/ci-intentionally-missing.html' && /^Failed to load resource:.*404/.test(msg.text());
        if (msg.type() === 'error' && !expected404) active?.push('console.error');
      });
      page.on('response', response => {
        if (response.status() >= 400 && !response.request().isNavigationRequest()) active?.push('resource.http_error');
      });
      const visit = async route => {
        const response = await page.goto(origin + route, {waitUntil:'load'});
        assert((response && response.status() === 200) || (!response && new URL(page.url()).pathname === new URL(origin + route).pathname), 'page.status');
        await page.locator('body').waitFor();
      };
      const run = async (id, task) => {
        active = []; phase = 'assertion'; caseName = id;
        try { await task(); } catch (error) {
          active.push(/^[a-z][a-z0-9_.]+$/.test(error.message) ? error.message : phase + '.timeout_or_failed');
        }
        // Allow deferred rendering and pending console events to settle.
        await page.waitForTimeout(250);
        const overflow = await page.evaluate(() => document.documentElement.scrollWidth > innerWidth + 2).catch(() => false);
        if (overflow) active.push('layout.horizontal_overflow');
        const codes = [...new Set(active)];
        const caseId = `${width}.${id}`;
        if (codes.length) {
          fs.mkdirSync(output, {recursive:true});
          const screenshot = path.join(output, caseId + '.png');
          await page.screenshot({path:screenshot,fullPage:false,mask:[page.locator('input, textarea, .card, .scientist-card, #tableBody, .footer-item, .footer-address, .footer-leader')]}).catch(() => {});
          failures.push({case:caseId,codes,screenshot:path.basename(screenshot)});
        }
        results.push({case:caseId,ok:!codes.length});
        active = null;
      };
      for (const lang of ['en','az']) {
        for (const [id, route] of Object.entries({home:'index.html',activities:'activities.html',forum2026:'forum/2026/index.html',feedback:'feedback.html',list:'scientists/list.html',profiles:'scientists/profiles.html',sitemap:'sitemap.html',photos:'forum/2024/photos_gallery.html',videos:'forum/2024/video_gallery.html'})) {
          await run(`${lang}.${id}`, async () => {
            await visit(`/${lang}/${route}`);
            assert(await page.locator('main, [role="main"]').count() > 0, 'page.main_missing');
            if (id === 'photos') {
              const thumb = page.locator('img[data-thumb-src]').first();
              await thumb.scrollIntoViewIfNeeded();
              await page.waitForFunction(() => { const i=document.querySelector('img[data-thumb-src]'); return i?.complete && i.naturalWidth > 0; });
              await thumb.click();
              const full = page.locator('#photosGalleryLightboxImg');
              await full.waitFor({state:'visible'});
              await page.waitForFunction(() => {const i=document.querySelector('#photosGalleryLightboxImg');return i?.complete && i.naturalWidth > 0;});
              assert(!/%3fv(?:%3d|=)/i.test(await full.getAttribute('src')), 'gallery.encoded_version');
              await page.keyboard.press('Escape');
            }
            if (id === 'videos') {
              assert(await page.locator('a[href*="youtu"] img').count() > 0, 'gallery.video_empty');
            }
          });
        }
        await run(`${lang}.navigation`, async () => {
          await visit(`/${lang}/index.html`);
          const link = page.locator(`a[href$="activities.html"]:visible`).first();
          if (!(await link.count())) await page.locator('.mobile-menu-toggle').click();
          await page.locator(`a[href$="activities.html"]:visible`).first().click();
          await page.waitForURL(`**/${lang}/activities.html*`);
          const previous = page.url();
          const other = lang === 'en' ? 'az' : 'en';
          await page.locator(`a[href*="/${other}/activities.html"]:visible`).first().click();
          await page.waitForURL(`**/${other}/activities.html*`);
          await page.goBack();
          assert(page.url() === previous, 'navigation.history');
        });
        await run(`${lang}.search`, async () => {
          await visit(`/${lang}/index.html`);
          await page.locator('#nav-search-btn').click();
          await page.locator('#search-input').fill('forum');
          const result = page.locator('#search-results a.search-result-item').first();
          await result.waitFor({state:'visible'});
          const href = await result.getAttribute('href');
          assert(!!href && !href.startsWith('#'), 'search.result_link');
          await result.click();
          await page.waitForURL(url => url.pathname !== `/${lang}/index.html`);
        });
        await run(`${lang}.preferences`, async () => {
          await visit(`/${lang}/scientists/list.html`);
          phase = 'preferences.view';
          await page.locator('#viewTableBtn').click();
          phase = 'preferences.group';
          await page.locator('#groupBy').selectOption('yasadigi_olke');
          phase = 'preferences.sort';
          await page.locator('#sortBy').selectOption('yasadigi_olke');
          await page.locator('#sortDescBtn').click();
          const allCount = await page.locator('#resultCount').innerText();
          const country = page.locator('#filterCountry');
          phase = 'filters.select';
          const filterToggle = page.locator('[aria-controls="catalogFilterPanel"]');
          if (await filterToggle.count() && await filterToggle.getAttribute('aria-expanded') !== 'true') await filterToggle.click();
          // Both UIs must actually change the selected filter and rendered count.
          if (!(await page.locator('#filterCountryMsTrigger').count())) {
            const value = await country.locator('option').nth(1).getAttribute('value');
            await country.selectOption(value);
          } else {
            await page.locator('#filterCountryMsTrigger').click();
            const options = page.locator('.ms-filter-panel:visible input[type=checkbox]:not([data-ms-select-all])');
            assert(await options.count() > 1, 'filters.checkbox_options');
            // Click the visible label: older UI hides the native checkbox itself.
            const checked = await options.first().isChecked();
            await options.first().locator('..').click();
            assert(await options.first().isChecked() !== checked, 'filters.checkbox_not_changed');
            await page.keyboard.press('Escape');
          }
          phase = 'filters.results';
          await page.waitForFunction(before => document.querySelector('#resultCount').innerText !== before, allCount);
          await page.locator('#searchInput').fill('zzzz-ci-no-match');
          await page.reload({waitUntil:'load'});
          phase = 'preferences.restore';
          await page.waitForFunction(() => document.querySelector('#resultCount')?.innerText.trim());
          assert(await page.locator('#searchInput').inputValue() === '', 'filters.search_restored');
          assert(await country.inputValue() === '', 'filters.country_restored');
          assert(await page.evaluate(() => ['filterCountry','filterIxtilas','filterDegree','filterCins'].every(id => !document.getElementById(id).value && !window.DAABScientistsMultiSelect?.isActive(id))), 'filters.checkbox_restored');
          assert(await page.locator('#resultCount').innerText() === allCount, 'filters.results_not_reset');
          assert(await page.locator('#groupBy').inputValue() === 'yasadigi_olke', 'preferences.group');
          assert(await page.locator('#sortBy').inputValue() === 'yasadigi_olke', 'preferences.sort');
          assert(await page.locator('#sortDescBtn').getAttribute('aria-pressed') === 'true', 'preferences.direction');
          assert(await page.locator('#scientists-catalog').getAttribute('data-catalog-view') === 'table', 'preferences.view');
        });
        await run(`${lang}.deep_anchor`, async () => {
          await visit(`/${lang}/scientists/profiles.html`);
          await page.locator('.card[id]').first().waitFor();
          const id = await page.locator('.card[id]').nth(2).getAttribute('id');
          await visit(`/${lang}/scientists/profiles.html#${encodeURIComponent(id)}`);
          await page.waitForFunction(id => {
            const node = document.getElementById(id); if (!node) return false;
            const r=node.getBoundingClientRect();return r.top >= 0 && r.top < innerHeight;
          }, id);
          assert(decodeURIComponent(new URL(page.url()).hash.slice(1)) === id, 'profile.hash');
        });
        await run(`${lang}.invalid_form`, async () => {
          await visit(`/${lang}/feedback.html`);
          await page.locator('#appSubmitBtn').click();
          await page.waitForFunction(() => !!document.querySelector('[aria-invalid="true"], .field-error:not(:empty), .app-error:not(:empty)'));
          assert(new URL(page.url()).pathname === `/${lang}/feedback.html`, 'form.navigated');
        });
      }
      await run('404', async () => {
        const response = await page.goto(origin + '/ci-intentionally-missing.html');
        assert(response.status() === 404, '404.status');
        assert(await page.locator('body a[href]').count() > 0, '404.recovery_link');
      });
      await context.close();
    }
  } finally {
    await browser?.close();
    await new Promise(resolve => server.close(resolve));
  }
  emit({ok:!failures.length,backendTested:false,php:'unavailable-static-server',externalNetwork:'stubbed',csrfMock: [...new Set(mocks)],cases:results.length,passed:results.filter(r=>r.ok).length,failures});
  process.exitCode = failures.length ? 1 : 0;
}
if (require.main === module) main().catch(error => {
  emit({ok:false,backendTested:false,code:error.message === 'runtime.missing' ? error.message : 'smoke.infrastructure_failure'});
  process.exitCode = 1;
});
module.exports = {safePath};
