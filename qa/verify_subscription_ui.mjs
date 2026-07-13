#!/usr/bin/env node
import { chromium } from "playwright";
import { writeFile } from "node:fs/promises";

const baseUrl = process.env.HG_UI_URL || "http://127.0.0.1:18088";
const password = process.env.HG_UI_PASSWORD || "design-preview-password";
const executablePath = process.env.HG_BROWSER || "C:\\Program Files (x86)\\Microsoft\\Edge\\Application\\msedge.exe";
const browser = await chromium.launch({ headless: true, executablePath });
const context = await browser.newContext({ viewport: { width: 820, height: 1180 }, deviceScaleFactor: 1 });
const page = await context.newPage();
await page.goto(baseUrl, { waitUntil: "networkidle" });
await page.locator("#loginPassword").fill(password);
await page.locator("#loginForm").evaluate((form) => form.requestSubmit());
await page.locator("#app:not(.hidden)").waitFor({ timeout: 10_000 });
await page.locator('[data-page="nodes"]').click();
const disclosure = page.locator(".subscription-disclosure");
const collapsedByDefault = !(await disclosure.getAttribute("open"));
await disclosure.locator("summary").click();
await page.locator("#subscriptionForm").waitFor();

const layout = await page.evaluate(() => {
  const form = document.querySelector("#subscriptionForm").getBoundingClientRect();
  const input = document.querySelector("#subscriptionUrl");
  const button = document.querySelector("#importSubscription").getBoundingClientRect();
  const summary = document.querySelector(".subscription-disclosure > summary").getBoundingClientRect();
  return {
    noHorizontalOverflow: document.documentElement.scrollWidth <= document.documentElement.clientWidth,
    formContained: form.left >= 0 && form.right <= document.documentElement.clientWidth,
    touchTargets: button.height >= 44 && summary.height >= 44,
    secretInput: input.type === "password" && input.autocomplete === "off",
  };
});

await page.locator("#subscriptionUrl").fill("http://unsafe.example/sub");
await page.locator("#subscriptionForm").evaluate((form) => form.requestSubmit());
const validation = await page.locator("#subscriptionStatus").innerText();
const noBrowserPersistence = await page.evaluate(() => (
  Object.entries(localStorage).every(([key, value]) => !`${key}:${value}`.includes("unsafe.example"))
));
const report = {
  collapsedByDefault,
  expandsOnDemand: await disclosure.getAttribute("open") !== null,
  layout,
  clientRejectsPlainHttp: validation.includes("HTTPS"),
  noBrowserPersistence,
  validation,
};
await page.waitForTimeout(900);
await page.screenshot({ path: "qa/browser/subscription-ipad.png", fullPage: true });
await writeFile("qa/subscription-ui-report.json", JSON.stringify(report, null, 2));
await browser.close();

if (!Object.values(layout).every(Boolean)
  || !report.collapsedByDefault
  || !report.expandsOnDemand
  || !report.clientRejectsPlainHttp
  || !report.noBrowserPersistence) process.exitCode = 1;
