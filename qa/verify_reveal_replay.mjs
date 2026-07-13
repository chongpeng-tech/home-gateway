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
await page.waitForFunction(() => document.querySelector("#rules")?.dataset.motionState !== "entering");
await page.mouse.wheel(0, 1400);
await lowerCard.waitFor({ state: "visible" });
const stableState = async () => lowerCard.evaluate((element) => {
  const style = getComputedStyle(element);
  return style.opacity === "1"
    && style.transform === "none"
    && !element.classList.contains("is-revealed")
    && !element.classList.contains("reveal-item");
});
const firstCycleStable = await stableState();

await dashboardButton.click();
await page.waitForFunction(() => document.querySelector("#dashboard")?.dataset.motionState !== "entering");
await rulesButton.click();
await page.waitForFunction(() => document.querySelector("#rules")?.dataset.motionState !== "entering");
const resetScrollY = await page.evaluate(() => scrollY);
const resetAtTop = resetScrollY <= 1;
await page.mouse.wheel(0, 1400);
const secondCycleStable = await stableState();
const noLegacyRevealHooks = await page.evaluate(() => (
  !document.querySelector(".reveal-item,.is-revealed")
  && ![...document.styleSheets].some((sheet) => [...sheet.cssRules].some((rule) => rule.selectorText?.includes(".reveal-item")))
));

const report = { firstCycleStable, resetAtTop, resetScrollY, secondCycleStable, noLegacyRevealHooks };
await writeFile("qa/reveal-replay-report.json", JSON.stringify(report, null, 2));
await browser.close();
if (!firstCycleStable || !resetAtTop || !secondCycleStable || !noLegacyRevealHooks) process.exitCode = 1;
