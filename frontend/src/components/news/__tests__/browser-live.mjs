// Read-only acceptance check against the real local backend; no fixture routes.
import assert from "node:assert/strict";
import { createRequire } from "node:module";
import { mkdir } from "node:fs/promises";
import { tmpdir } from "node:os";
import path from "node:path";

const require = createRequire(import.meta.url);
const { chromium } = require(process.env.PLAYWRIGHT_MODULE || "playwright");
const base = process.argv[2] || "http://127.0.0.1:3017";
const ticker = process.argv[3] || "NVDA";
const output = path.join(tmpdir(), "stock-news-browser-qa");
await mkdir(output, { recursive: true });
const browser = await chromium.launch({ channel: process.env.PLAYWRIGHT_CHANNEL || "msedge", headless: true });
try {
  const page = await browser.newPage({ viewport: { width: 1440, height: 1000 } });
  const errors = [];
  page.on("pageerror", (error) => errors.push(error.message));
  const newsResponse = page.waitForResponse((response) => response.url().includes(`/company/${ticker}/news?`), { timeout: 60000 });
  await page.goto(`${base}/company/${encodeURIComponent(ticker)}/news`, { waitUntil: "domcontentloaded", timeout: 120000 });
  const response = await newsResponse;
  assert.equal(response.status(), 200);
  const data = await response.json();
  assert.equal(data.ticker, ticker);
  assert.ok(data.data_available && data.articles.length > 0, "Live news must be available");
  await page.getByRole("article").first().waitFor();
  assert.equal(await page.getByRole("article").count(), data.articles.length);
  for (const width of [1440, 390, 320]) {
    await page.setViewportSize({ width, height: width === 1440 ? 1000 : 844 });
    if (width < 900) await page.waitForFunction(() => document.querySelector(".terminal-sidebar").getBoundingClientRect().right <= 0);
    assert.ok(await page.evaluate(() => document.documentElement.scrollWidth <= innerWidth));
    await page.screenshot({ path: path.join(output, `live-${ticker}-${width}.png`), animations: "disabled" });
  }
  assert.deepEqual(errors, []);
  console.log(JSON.stringify({ status: "passed", ticker, count: data.articles.length,
    bases: [...new Set(data.articles.map((article) => article.summary_basis))], screenshots: output }, null, 2));
} finally {
  await browser.close();
}
