#!/usr/bin/env node
import { chromium } from "playwright";
import { writeFile } from "node:fs/promises";

const baseUrl = process.env.HG_UI_URL || "http://127.0.0.1:18088";
const password = process.env.HG_UI_PASSWORD || "design-preview-password";
const executablePath = process.env.HG_BROWSER || "C:\\Program Files (x86)\\Microsoft\\Edge\\Application\\msedge.exe";
const browser = await chromium.launch({ headless: true, executablePath });
const context = await browser.newContext({ viewport: { width: 1280, height: 700 } });
const page = await context.newPage();
await page.goto(baseUrl, { waitUntil: "networkidle" });
await page.locator("#loginPassword").fill(password);
await page.locator("#loginForm").evaluate((form) => form.requestSubmit());
await page.locator("#app:not(.hidden)").waitFor({ timeout: 10_000 });

const rulesButton = page.locator('[data-page="rules"]');
const dashboardButton = page.locator('[data-page="dashboard"]');
const lowerCard = page.locator("#rules .advanced-surface");

await rulesButton.click();
await page.mouse.wheel(0, 1400);
await lowerCard.waitFor({ state: "visible" });
await page.waitForTimeout(800);
const firstCycleRevealed = await lowerCard.evaluate((element) => element.classList.contains("is-revealed"));

await dashboardButton.click();
await page.waitForTimeout(350);
await rulesButton.click();
const secondCycleReset = await lowerCard.evaluate((element) => !element.classList.contains("is-revealed"));
const resetAtTop = await page.evaluate(() => scrollY === 0);
await page.mouse.wheel(0, 1400);
await page.waitForTimeout(800);
const secondCycleRevealed = await lowerCard.evaluate((element) => element.classList.contains("is-revealed"));

const report = { firstCycleRevealed, secondCycleReset, resetAtTop, secondCycleRevealed };
await writeFile("qa/reveal-replay-report.json", JSON.stringify(report, null, 2));
await browser.close();
if (!Object.values(report).every(Boolean)) process.exitCode = 1;
