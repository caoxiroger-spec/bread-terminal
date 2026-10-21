import assert from 'node:assert/strict';
import { createRequire } from 'node:module';
import { mkdir, writeFile } from 'node:fs/promises';
import path from 'node:path';

const require = createRequire(import.meta.url);
const { chromium } = require(process.env.PLAYWRIGHT_MODULE || 'playwright');
const base = process.argv[2] || 'http://127.0.0.1:3027';
const backend = process.argv[3] || 'http://127.0.0.1:8027';
const output = path.resolve('artifacts/functional-audit');
await mkdir(output, { recursive: true });
const report = { started_at: new Date().toISOString(), base, backend, api: [], models: [], pages: [], checks: [] };
const record = (name, passed, detail) => { report.checks.push({ name, passed, detail }); console.log(JSON.stringify({ name, passed, detail })); };
const request = async (url, body) => {
  const start = performance.now();
  const response = await fetch(backend + '/api' + url, { method: body ? 'POST' : 'GET', headers: { 'Content-Type': 'application/json' }, body: body ? JSON.stringify(body) : undefined, signal: AbortSignal.timeout(45000) });
  const data = await response.json();
  report.api.push({ url, status: response.status, milliseconds: Math.round(performance.now() - start), available: data.data_available, is_demo: data.is_demo, source: data.source, count: Array.isArray(data) ? data.length : data.articles?.length ?? data.points?.length });
  return { response, data };
};

for (const ticker of ['NVDA', 'MSFT', 'GOOG', 'AAPL', 'TSLA', 'TSM', 'ARM', 'MU', 'GLW', 'MRVL', 'BRK.B', 'PDD']) {
  try {
    const { data: defaults } = await request(`/dcf/default-assumptions?ticker=${ticker}`);
    assert.ok(defaults.available && defaults.dcf_request, `${ticker}: missing linked request`);
    const { response, data } = await request('/dcf/calculate', defaults.dcf_request);
    assert.equal(response.status, 200, JSON.stringify(data));
    const delta = Math.abs(data.base.intrinsic_per_share - defaults.base_intrinsic);
    report.models.push({ ticker, currency: data.currency, model_type: data.model_type, years: data.forecast_years, intrinsic: data.base.intrinsic_per_share, workbook_intrinsic: defaults.base_intrinsic, delta, scenario_errors: data.scenario_errors, price_comparison: data.price_comparison });
    assert.ok(delta < 1e-7, `${ticker} base mismatch ${delta}`);
  } catch (error) { report.models.push({ ticker, error: error.message }); }
}
record('12 linked workbooks reproduce base valuation', report.models.length === 12 && report.models.every((m) => !m.error), report.models);

for (const route of ['/company/NVDA/market', '/company/BRK.B/market', '/company/PDD/market', '/company/NVDA/financials', '/company/NVDA/earnings', '/company/NVDA/estimates', '/company/NVDA/price-history?range=1Y', '/company/NVDA/news', '/company/MSFT/news', '/company/NVDA/management-discussion', '/news/macro?limit=9', '/company/search?q=unmatchedzzyyxx', '/system/providers']) {
  try { await request(route); } catch (error) { report.api.push({ url: route, error: error.message }); }
}

const browser = await chromium.launch({ channel: 'msedge', headless: true });
const page = await browser.newPage({ viewport: { width: 1440, height: 1000 } });
const errors = [];
const urls = [];
page.on('pageerror', (error) => errors.push(error.message));
page.on('request', (request) => { if (request.url().includes('/api/')) urls.push(request.url()); });
try {
  await page.goto(base + '/company/NVDA/news', { waitUntil: 'domcontentloaded', timeout: 120000 });
  await page.getByRole('article').first().waitFor({ timeout: 60000 });
  record('live news renders', await page.getByRole('article').count() > 0, (await page.locator('main').innerText()).slice(0, 1400));
  await page.getByLabel('搜索新闻', { exact: true }).fill('zzzz-no-news-match');
  await page.getByText('没有符合当前分类或搜索条件的新闻').waitFor();
  await page.getByRole('button', { name: '清除筛选' }).click();
  record('news search and reset', await page.getByRole('article').count() > 0);
  for (const [width, height] of [[1440, 1000], [390, 844]]) {
    await page.setViewportSize({ width, height });
    await page.screenshot({ path: path.join(output, `live-news-${width}.png`), fullPage: false });
    const overflow = await page.evaluate(() => document.documentElement.scrollWidth - innerWidth);
    record(`news width ${width}`, overflow <= 1, { overflow });
  }
  await page.setViewportSize({ width: 1440, height: 1000 });
  await page.goto(base, { waitUntil: 'domcontentloaded', timeout: 120000 });
  await page.waitForResponse((r) => r.url().endsWith('/dcf/calculate') && r.status() === 200, { timeout: 60000 });
  await page.getByText('DCF Valuation (FCFF)', { exact: true }).waitFor();
  await page.screenshot({ path: path.join(output, 'home-desktop.png'), fullPage: false });
  record('home no longer requests X', !urls.some((url) => /\/x\//.test(url)), urls.filter((url) => /\/x\//.test(url)));
  await page.getByRole('button', { name: 'DCF Model', exact: true }).click();
  const changed = page.waitForRequest((r) => r.url().endsWith('/dcf/calculate') && r.method() === 'POST' && r.postDataJSON()?.assumptions.some((a) => a.key === 'revenue_growth_y1' && a.value === 0.25));
  await page.getByLabel('Revenue Growth (%)').fill('25');
  const body = (await changed).postDataJSON();
  record('home growth edit reaches all forecast years', body.forecast_years === 5 && [1,2,3,4,5].every((n) => body.assumptions.some((a) => a.key === `revenue_growth_y${n}` && a.value === 0.25)));
  for (const route of ['/watchlist', '/markets', '/screener', '/forecast?ticker=NVDA', '/company/NVDA', '/company/NVDA/financials', '/company/NVDA/dcf', '/company/NVDA/sensitivity', '/company/NVDA/scenario-matrix', '/company/NVDA/cross-check', '/company/NVDA/management-discussion', '/company/NVDA/guidance', '/company/NVDA/ai', '/company/NVDA/export', '/alerts', '/news', '/settings', '/settings/preferences']) {
    const before = errors.length;
    const start = performance.now();
    const response = await page.goto(base + route, { waitUntil: 'domcontentloaded', timeout: 120000 });
    await page.locator('main').waitFor();
    await page.waitForTimeout(1200);
    report.pages.push({ route, status: response.status(), milliseconds: Math.round(performance.now() - start), text: (await page.locator('main').innerText()).slice(0, 1800), errors: errors.slice(before) });
  }
  record('routes load without runtime exceptions', report.pages.every((p) => p.status === 200 && !p.errors.length), report.pages.map(({ route, status, errors }) => ({ route, status, errors })));
  record('browser runtime errors', errors.length === 0, errors);
} catch (error) {
  record('browser verification completed', false, error.stack);
  await page.screenshot({ path: path.join(output, 'failure.png'), fullPage: false }).catch(() => {});
} finally {
  await browser.close();
  report.finished_at = new Date().toISOString();
  await writeFile(path.join(output, 'results.json'), JSON.stringify(report, null, 2));
}
if (report.checks.some((check) => !check.passed)) process.exitCode = 1;
