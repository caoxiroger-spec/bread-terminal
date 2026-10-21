import assert from 'node:assert/strict';
import { createRequire } from 'node:module';
import { mkdir, writeFile } from 'node:fs/promises';
const require = createRequire(import.meta.url);
const { chromium } = require(process.env.PLAYWRIGHT_MODULE || 'playwright');
const base = process.argv[2] || 'http://127.0.0.1:3037';
const out = 'artifacts/model-workspace';
await mkdir(out, { recursive: true });
const browser = await chromium.launch({ channel: 'msedge', headless: true });
const page = await browser.newPage({ viewport: { width: 1600, height: 1000 }, acceptDownloads: true });
const errors = [], report = { checks: [] };
page.on('pageerror', (error) => errors.push(error.message));
page.on('dialog', (dialog) => dialog.accept());
const check = (name, detail) => { report.checks.push({ name, detail }); console.log(name, JSON.stringify(detail)); };
try {
  await page.goto(base + '/?ticker=NVDA&view=assumptions', { waitUntil: 'domcontentloaded', timeout: 180000 });
  await page.waitForFunction(() => { const value = document.querySelector('[data-testid=valuation-base]')?.textContent; return value && value !== '—'; }, undefined, { timeout: 180000 });
  const before = await page.getByTestId('valuation-base').innerText();
  const bear = await page.getByTestId('valuation-bear').innerText();
  const initial = await (await page.request.get(base + '/api/workbooks/NVDA')).json();
  const input = page.getByRole('textbox', { name: /^Base B5 FY/ });
  await input.fill('50');
  await page.getByRole('textbox', { name: 'Base B5 原因', exact: true }).fill('Browser validation: lower growth, original formulas preserved.');
  await page.waitForFunction((old) => { const text = document.querySelector('[data-testid=valuation-base]')?.textContent; return text && text !== '—' && text !== old; }, before, { timeout: 180000 });
  const changed = await page.getByTestId('valuation-base').innerText();
  assert.equal(await page.getByTestId('valuation-bear').innerText(), bear);
  check('Editing Base changes only Base using original formulas', { before, changed, bear });
  await page.getByRole('button', { name: '保存修订', exact: true }).click();
  await page.waitForFunction(() => [...document.querySelectorAll('button')].find((b) => b.textContent.includes('保存修订'))?.disabled);
  await page.reload({ waitUntil: 'domcontentloaded' });
  await page.getByRole('textbox', { name: 'Base B5 原因', exact: true }).waitFor({ timeout: 120000 });
  assert.equal(await page.getByRole('textbox', { name: /^Base B5 FY/ }).inputValue(), '50');
  assert.match(await page.getByRole('textbox', { name: 'Base B5 原因', exact: true }).inputValue(), /Browser validation/);
  check('Saved assumptions and reasons survive reload', true);
  await page.waitForFunction(() => ![...document.querySelectorAll('button')].find((b) => b.textContent.includes('导出原模型'))?.disabled, undefined, { timeout: 180000 });
  const downloadPromise = page.waitForEvent('download', { timeout: 180000 });
  await page.getByRole('button', { name: '导出原模型', exact: true }).click();
  await (await downloadPromise).saveAs(`${out}/browser-NVDA-original.xlsx`);
  await page.screenshot({ path: `${out}/assumptions-desktop.png` });
  check('Original-workbook download completed', true);
  for (const [view, text] of [['financials', '财务与预测'], ['scenarios', '情景模拟'], ['comparables', '可比公司'], ['pool', '股票池与预警']]) {
    await page.getByRole('navigation', { name: '模型视图' }).getByRole('button', { name: text, exact: true }).click();
    if (view === 'comparables') {
      await page.getByText(/正值 P\/E 中位数/).waitFor({timeout: 180000});
      assert.ok(await page.locator('main').getByRole('row').filter({hasText: 'AMD'}).count());
    } else if (view === 'pool') {
      await page.waitForFunction(() => {
        const rows = [...document.querySelectorAll('main tbody tr')].slice(0, 12);
        return rows.length === 12 && rows.every((row) => {const cells = row.querySelectorAll('td'); return cells.length >= 8 && cells[3].textContent !== '—';});
      }, undefined, {timeout: 180000});
    }
    await page.screenshot({ path: `${out}/${view}-desktop.png` });
    check(`View ${view}`, (await page.locator('main').innerText()).slice(-900));
  }
  const saved = await (await page.request.get(base + '/api/workbooks/NVDA')).json();
  const restored = await page.request.put(base + '/api/workbooks/NVDA', { data: { revision: saved.revision, cases: initial.cases, message: 'Restore isolated browser-test inputs' } });
  assert.equal(restored.status(), 200);
  await page.setViewportSize({ width: 390, height: 844 });
  await page.waitForFunction(() => document.querySelector('.terminal-sidebar').getBoundingClientRect().right <= 1);
  await page.screenshot({ path: `${out}/mobile.png` });
  assert.deepEqual(errors, []);
  report.passed = true;
} catch (error) {
  report.error = error.stack; report.passed = false; console.error(error);
  await page.screenshot({ path: `${out}/failure.png` }).catch(() => {});
  process.exitCode = 1;
} finally {
  report.runtime_errors = errors;
  await browser.close();
  await writeFile(`${out}/browser-results.json`, JSON.stringify(report, null, 2));
}
