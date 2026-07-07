import { createRequire } from "node:module";
import { mkdir } from "node:fs/promises";
import path from "node:path";

const require = createRequire(import.meta.url);
const { chromium } = require("playwright");
const baseUrl = process.env.HG_UI_URL || "http://127.0.0.1:18088";
const password = process.env.HG_UI_PASSWORD || "design-preview-password";
const executablePath = process.env.HG_BROWSER || "C:\\Program Files (x86)\\Microsoft\\Edge\\Application\\msedge.exe";
const outputDir = path.resolve("qa", "browser");
await mkdir(outputDir, { recursive: true });

const browser = await chromium.launch({ headless: true, executablePath });
const cases = [
  ["desktop", 1280, 800],
  ["ipad", 820, 1180],
  ["phone", 390, 844],
];
const results = [];

for (const [name, width, height] of cases) {
  const context = await browser.newContext({ viewport: { width, height }, deviceScaleFactor: 1 });
  const page = await context.newPage();
  const errors = [];
  let captureErrors = false;
  page.on("console", (message) => { if (captureErrors && message.type() === "error") errors.push(message.text()); });
  page.on("pageerror", (error) => { if (captureErrors) errors.push(error.message); });
  await page.goto(baseUrl, { waitUntil: "networkidle" });
  await page.locator("#loginPassword").fill(password);
  await page.locator("#loginSubmit").click();
  await page.locator("#app:not(.hidden)").waitFor();
  captureErrors = true;
  await page.locator('[data-page="network"]').click();
  await page.locator("#network:not([hidden])").waitFor();
  const layout = await page.evaluate(() => ({
    viewport: document.documentElement.clientWidth,
    pageWidth: document.documentElement.scrollWidth,
    networkTitle: document.querySelector("#networkTitle")?.textContent,
    navItems: document.querySelectorAll(".nav-item").length,
    visibleTables: [...document.querySelectorAll(".device-table")].filter((table) => table.getBoundingClientRect().width > 0).length,
  }));
  await page.screenshot({ path: path.join(outputDir, `${name}-network.png`), fullPage: true });
  results.push({ name, width, height, errors, ...layout, overflow: layout.pageWidth > layout.viewport });
  await context.close();
}

await browser.close();
console.log(JSON.stringify(results, null, 2));
if (results.some((result) => result.errors.length || result.overflow || result.navItems !== 6 || result.visibleTables !== 1)) {
  process.exitCode = 1;
}
