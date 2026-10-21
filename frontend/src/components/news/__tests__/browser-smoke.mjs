// Run against a local dev server; PLAYWRIGHT_MODULE may point to a shared runtime.
import assert from "node:assert/strict";
import { createRequire } from "node:module";
import { mkdir } from "node:fs/promises";
import { tmpdir } from "node:os";
import path from "node:path";

const require = createRequire(import.meta.url);
const { chromium } = require(process.env.PLAYWRIGHT_MODULE || "playwright");
const base = process.argv[2] || "http://127.0.0.1:3017";
const output = path.join(tmpdir(), "stock-news-browser-qa");
await mkdir(output, { recursive: true });
const browser = await chromium.launch({ channel: process.env.PLAYWRIGHT_CHANNEL || "msedge", headless: true });
const page = await browser.newPage({ viewport: { width: 1440, height: 1000 } });
const errors = [];
const requests = [];
let failRefresh = false;
page.on("pageerror", (error) => errors.push(error.message));

function fixture(ticker) {
  const articles = Array.from({ length: 6 }, (_, i) => ({
    id: `qa-${i}`, title: i === 0 ? "测试新闻：公司公布季度业绩与业务展望" : `测试新闻 ${i}：产品与市场动态`,
    url: `https://example.com/news/${i}`, source: i % 2 === 0 ? "Yahoo Finance" : "Google News RSS",
    published_at: `2026-09-0${9 - i}T08:00:00Z`,
    summary: i % 2 === 0 ? "测试来源摘要：季度收入增长，业务展望仍需结合正式披露核对。" : "",
    summary_basis: i % 2 === 0 ? "feed_excerpt" : "headline",
    key_points: i % 2 === 0 ? ["测试要点：季度收入保持增长，需核对增长基数。", "测试要点：业务展望尚需正式披露验证。"] : [],
    category: i % 2 === 0 ? "earnings" : "product", importance: i % 3 === 0 ? "high" : i % 3 === 1 ? "medium" : "low",
    valuation_topics: ["收入增长", "利润率"], review_note: "仅为测试核对线索，不修改估值假设。",
  }));
  return {
    ticker, company_name: "新闻界面测试公司", data_available: true, articles,
    highlights: [], retrieved_at: "2026-09-09T10:00:00Z", latest_published_at: articles[0].published_at,
    message: null, stale: false,
    sources: [{ name: "Yahoo Finance", status: "ok", count: 3 }, { name: "Google News RSS", status: "ok", count: 3 }],
    summary_method: "extractive",
  };
}

await page.route("**/api/**", async (route) => {
  const url = new URL(route.request().url());
  const match = url.pathname.match(/^\/api\/company\/([^/]+)\/news$/);
  if (!match) {
    await route.fulfill({ json: { indices: [] } });
    return;
  }
  requests.push(url.pathname + url.search);
  if (url.searchParams.get("refresh") === "true") {
    await new Promise((resolve) => setTimeout(resolve, 300));
    if (failRefresh) {
      await route.fulfill({ status: 503, json: { detail: "测试：来源暂时不可用" } });
      return;
    }
  }
  await route.fulfill({ json: fixture(decodeURIComponent(match[1])) });
});

try {
  await page.goto(`${base}/company/NVDA/news`, { waitUntil: "networkidle", timeout: 120000 });
  await page.getByRole("article").first().waitFor();
  assert.equal(await page.getByRole("article").count(), 6);
  assert.equal(requests.length, 1, "StrictMode must not duplicate the request");
  assert.match(await page.locator("main").innerText(), /未读取新闻全文/);
  assert.equal(await page.getByRole("link", { name: "股票新闻", exact: true }).getAttribute("href"), "/company/NVDA/news");

  for (const [width, height] of [[1440, 1000], [390, 844], [320, 740]]) {
    await page.setViewportSize({ width, height });
    if (width < 900) {
      await page.waitForFunction(() => document.querySelector(".terminal-sidebar").getBoundingClientRect().right <= 0);
    }
    const layout = await page.evaluate(() => ({
      width: innerWidth,
      scrollWidth: document.documentElement.scrollWidth,
      clipped: [...document.querySelectorAll("main h1, main h2, main h3, main button")]
        .filter((element) => element.scrollWidth > element.clientWidth + 2).map((element) => element.textContent),
    }));
    assert.ok(layout.scrollWidth <= width, `Horizontal overflow at ${width}: ${JSON.stringify(layout)}`);
    assert.deepEqual(layout.clipped, [], `Clipped news text at ${width}`);
    await page.screenshot({ path: path.join(output, `news-${width}.png`), fullPage: width === 1440, animations: "disabled" });
  }
  console.log("Desktop and mobile layout checks passed.");

  await page.setViewportSize({ width: 1440, height: 1000 });
  await page.getByRole("radio", { name: "近 7 天", exact: true }).focus();
  const rangeResponse = page.waitForResponse((response) => response.url().includes("days=30"));
  await page.keyboard.press("ArrowRight");
  await rangeResponse;
  await page.waitForFunction(() => document.querySelector('input[type="radio"][value="30"]')?.checked);
  await page.getByRole("region", { name: "新闻列表" }).locator("article").first().waitFor();
  assert.ok(requests.some((url) => url.includes("days=30")), "Keyboard range selection should fetch 30 days");
  await page.getByLabel("分类", { exact: true }).selectOption("product");
  assert.equal(await page.getByRole("article").count(), 3);
  await page.getByLabel("搜索新闻", { exact: true }).fill("无匹配搜索");
  await page.getByText("没有符合当前分类或搜索条件的新闻").waitFor();
  await page.getByRole("button", { name: "清除筛选" }).click();
  assert.equal(await page.getByRole("article").count(), 6);

  failRefresh = true;
  await page.getByRole("button", { name: "刷新新闻", exact: true }).focus();
  await page.keyboard.press("Enter");
  assert.equal(await page.getByRole("button", { name: "正在刷新新闻" }).isDisabled(), true);
  const alert = page.locator("main").getByRole("alert");
  await alert.waitFor();
  assert.match(await alert.innerText(), /更新失败，保留上次结果/);
  assert.equal(await page.getByRole("article").count(), 6);
  failRefresh = false;
  await page.getByRole("button", { name: "刷新新闻", exact: true }).click();
  await alert.waitFor({ state: "detached" });

  await page.goto(`${base}/company/AMD/x`, { waitUntil: "networkidle" });
  assert.equal(new URL(page.url()).pathname, "/company/AMD/news");
  await page.getByRole("article").first().waitFor();
  assert.ok(requests.some((url) => url.includes("/AMD/news")));
  assert.ok(requests.every((url) => !url.includes("/x/")));
  assert.deepEqual(errors, [], "Browser must not report runtime errors");
  console.log(JSON.stringify({ status: "passed", viewports: [1440, 390, 320], requests, screenshots: output }, null, 2));
} finally {
  await browser.close();
}
