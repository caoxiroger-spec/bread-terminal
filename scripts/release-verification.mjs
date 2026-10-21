import assert from 'node:assert/strict';
import { createRequire } from 'node:module';
import { mkdir, writeFile } from 'node:fs/promises';
import path from 'node:path';

const require = createRequire(import.meta.url);
const { chromium } = require(process.env.PLAYWRIGHT_MODULE || 'playwright');
const base = process.argv[2] || 'http://127.0.0.1:3001';
const isolated = process.argv[3] || 'http://127.0.0.1:8027';
const output = path.resolve('artifacts/functional-audit');
await mkdir(output, { recursive: true });
const report = { started_at: new Date().toISOString(), base, isolated, checks: [], financials: [], errors: [] };
const check = (name, detail) => { report.checks.push({ name, detail }); console.log(name, JSON.stringify(detail)); };
const json = async (root, route, body) => {
  const response = await fetch(root + '/api' + route, { method: body ? 'POST' : 'GET', headers: { 'Content-Type': 'application/json' }, body: body ? JSON.stringify(body) : undefined, signal: AbortSignal.timeout(45000) });
  assert.equal(response.status, 200, route);
  return response.json();
};
const browser = await chromium.launch({ channel: 'msedge', headless: true });
const page = await browser.newPage({ viewport: { width: 1440, height: 1000 } });
const requests = [];
page.on('pageerror', (error) => report.errors.push(error.message));
page.on('request', (request) => requests.push(request.url()));
page.on('response', (response) => {
  if (response.url().includes('/_next/') && response.status() >= 400) report.errors.push(`${response.status()} ${response.url()}`);
});
try {
  // Production navigation is read-only; the export job uses an isolated backend.
  for (const ticker of ['NVDA', 'PDD', 'BRK.B']) {
    const rows = await json(base, `/company/${ticker}/financials`);
    assert.equal(rows.length, 15, ticker);
    assert.ok(rows.every((row) => row.source.source_type === 'user_workbook'));
    report.financials.push({ ticker, count: rows.length, statements: [...new Set(rows.map((row) => row.statement_type))], currency: rows[0].currency, unit: rows[0].unit, workbook: rows[0].source.workbook_name });
    await page.goto(`${base}/company/${ticker}/financials`, { waitUntil: 'domcontentloaded' });
    await page.getByRole('table', { name: 'Income Statement', exact: true }).waitFor();
    assert.equal(await page.getByRole('table').count(), 3);
  }
  check('Production workbook financials render', report.financials);
  await page.screenshot({ path: path.join(output, 'production-financials.png') });

  const news = await json(base, '/company/NVDA/news');
  assert.ok(news.data_available && news.articles.length > 0);
  assert.ok(news.articles.every((article) => /^https?:\/\//.test(article.url) && article.summary && article.source));
  assert.ok(news.articles.every((article, index) => !index || Date.parse(news.articles[index - 1].published_at) >= Date.parse(article.published_at)));
  check('News has chronological sourced summaries', { count: news.articles.length, stale: news.stale, retrieved_at: news.retrieved_at, sources: news.sources, first: news.articles[0] });
  await page.goto(base + '/company/NVDA/x', { waitUntil: 'domcontentloaded' });
  await page.waitForURL('**/company/NVDA/news');
  await page.getByRole('article').first().waitFor({ timeout: 60000 });
  await page.getByLabel('搜索新闻', { exact: true }).fill('zzzz-no-news-match');
  await page.getByText('没有符合当前分类或搜索条件的新闻').waitFor();
  await page.getByRole('button', { name: '清除筛选' }).click();
  assert.ok(await page.getByRole('article').count());
  for (const [width, height] of [[1440, 1000], [390, 844]]) {
    await page.setViewportSize({ width, height });
    if (width <= 900) {
      await page.waitForFunction(() => document.querySelector('.terminal-sidebar').getBoundingClientRect().right <= 1);
      await page.getByTitle('Open navigation', { exact: true }).click();
      await page.waitForFunction(() => document.querySelector('.terminal-sidebar').getBoundingClientRect().left >= -1);
      await page.getByTitle('Close navigation', { exact: true }).click();
      await page.waitForFunction(() => document.querySelector('.terminal-sidebar').getBoundingClientRect().right <= 1);
    }
    const overflow = await page.evaluate(() => document.documentElement.scrollWidth - innerWidth);
    assert.ok(overflow <= 1, `News overflow at ${width}: ${overflow}`);
    await page.screenshot({ path: path.join(output, `production-news-${width}.png`) });
  }
  check('Legacy redirect, search/reset and responsive news', true);
  const history = await json(base, '/company/NVDA/price-history?range=1Y');
  assert.ok(history.points.length > 20, 'One-year history must contain a usable daily series');
  const cutoff = Date.now() - 367 * 86400000;
  assert.ok(history.points.every((point) => Date.parse(point.date) >= cutoff));
  check('One-year price history excludes invalid legacy cache', { count: history.points.length, first: history.points[0], last: history.points.at(-1), source: history.source });
  await page.setViewportSize({ width: 1440, height: 1000 });
  const calculated = page.waitForResponse((response) => response.url().endsWith('/dcf/calculate') && response.status() === 200);
  await page.goto(base, { waitUntil: 'domcontentloaded' });
  const dcf = await (await calculated).json();
  assert.ok(Number.isFinite(dcf.base.intrinsic_per_share));
  await page.getByText('DCF Valuation (FCFF)', { exact: true }).waitFor();
  await page.waitForTimeout(1500);
  await page.screenshot({ path: path.join(output, 'production-home.png') });
  assert.ok(!requests.some((url) => /\/api\/x\//.test(url)));
  check('Production home calculates without X requests', { intrinsic: dcf.base.intrinsic_per_share, years: dcf.forecast_years });

  const defaults = await json(isolated, '/dcf/default-assumptions?ticker=NVDA');
  let exportNews = await json(isolated, '/company/NVDA/news');
  if (!exportNews.data_available) exportNews = await json(isolated, '/company/NVDA/news?refresh=true');
  assert.ok(exportNews.data_available && exportNews.articles.length, 'External news unavailable for export verification');
  const body = structuredClone(defaults.dcf_request);
  const wacc = body.assumptions.find((item) => item.key === 'wacc');
  assert.ok(wacc);
  wacc.value = 0.12;
  const expected = await json(isolated, '/dcf/calculate', body);
  const assumptions = Object.fromEntries(body.assumptions.map((item) => [item.key, item.value]));
  for (const [key, value] of Object.entries(body)) if (key.startsWith('base_') || key === 'forecast_years') assumptions[key] = value;
  const job = await json(isolated, '/export/excel', { ticker: 'NVDA', unit: 'millions', assumptions });
  let status;
  const deadline = Date.now() + 120000;
  do {
    status = await json(isolated, `/export/${job.file_id}`);
    assert.ok(!['failed', 'not_found'].includes(status.status), JSON.stringify(status));
    if (status.status !== 'completed') await new Promise((resolve) => setTimeout(resolve, 500));
  } while (status.status !== 'completed' && Date.now() < deadline);
  assert.equal(status.status, 'completed');
  assert.ok(status.sheets.includes('Stock News') && !status.sheets.some((name) => name.startsWith('X ')));
  const download = await fetch(`${isolated}/api/export/${job.file_id}/download`);
  assert.equal(download.status, 200);
  const bytes = Buffer.from(await download.arrayBuffer());
  assert.equal(bytes.subarray(0, 2).toString(), 'PK');
  const file = path.join(output, 'production-export-NVDA.xlsx');
  await writeFile(file, bytes);
  report.export = { ...status, downloaded_file: file, expected_intrinsic: expected.base.intrinsic_per_share, expected_wacc: 0.12 };
  check('Snapshot export completes and downloads', { sheets: status.sheets, file, expected_intrinsic: expected.base.intrinsic_per_share });
  assert.deepEqual(report.errors, []);
  report.passed = true;
} catch (error) {
  report.passed = false;
  report.failure = error.stack;
  console.error(error);
  await page.screenshot({ path: path.join(output, 'production-failure.png') }).catch(() => {});
  process.exitCode = 1;
} finally {
  await browser.close();
  report.finished_at = new Date().toISOString();
  await writeFile(path.join(output, 'production-results.json'), JSON.stringify(report, null, 2));
}
