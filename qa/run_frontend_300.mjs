#!/usr/bin/env node
import { createRequire } from "node:module";
import { mkdir, writeFile } from "node:fs/promises";
import path from "node:path";

const require = createRequire(import.meta.url);
const { chromium } = require("playwright");
const root = path.resolve(path.dirname(new URL(import.meta.url).pathname.replace(/^\/(.:)/, "$1")), "..");
const outputDir = path.join(root, "qa", "browser");
const baseUrl = process.env.HG_UI_URL || "http://127.0.0.1:18088";
const password = process.env.HG_UI_PASSWORD || "design-preview-password";
const executablePath = process.env.HG_BROWSER || "C:\\Program Files (x86)\\Microsoft\\Edge\\Application\\msedge.exe";
await mkdir(outputDir, { recursive: true });

const browser = await chromium.launch({ headless: true, executablePath, args: ["--disable-extensions"] });
const context = await browser.newContext({ viewport: { width: 1280, height: 800 }, deviceScaleFactor: 1 });
const page = await context.newPage();
const browserErrors = [];
const blockedEnvironmentInjections = [];
const responseFailures = [];
let captureErrors = false;
page.on("console", (message) => {
  if (!captureErrors || message.type() !== "error" || message.text().startsWith("Failed to load resource")) return;
  if (message.text().includes("kaspersky-labs.com") && message.text().includes("Content Security Policy")) {
    blockedEnvironmentInjections.push(message.text());
    return;
  }
  browserErrors.push(message.text());
});
page.on("pageerror", (error) => { if (captureErrors) browserErrors.push(error.message); });
page.on("response", (response) => {
  if (captureErrors && response.status() >= 400) responseFailures.push({ status: response.status(), url: response.url() });
});
await page.goto(baseUrl, { waitUntil: "networkidle" });
await page.screenshot({ path: path.join(outputDir, "frontend-300-login.png"), fullPage: true });
const matrixBefore = await page.evaluate(() => {
  const canvas = document.querySelector("#matrixCanvas");
  return { frame: canvas.dataset.matrixFrame };
});
await page.waitForTimeout(520);
const matrixAfter = await page.evaluate(() => {
  const canvas = document.querySelector("#matrixCanvas");
  return {
    frame: canvas.dataset.matrixFrame,
    state: canvas.dataset.matrixState,
    columns: Number(canvas.dataset.matrixColumns),
    fps: Number(canvas.dataset.matrixFps),
    pixelRatioBounded: canvas.width <= innerWidth * 1.26,
    assetsLoaded: [...document.styleSheets].some((sheet) => sheet.href?.includes("login-effects.css"))
      && Boolean(document.querySelector('script[src*="login-effects.js"]')),
  };
});
const matrixLoginMoving = matrixAfter.state === "running"
  && matrixAfter.columns <= 56
  && matrixAfter.fps <= 18
  && matrixAfter.pixelRatioBounded
  && matrixAfter.assetsLoaded
  && matrixBefore.frame !== matrixAfter.frame;
const loginLayouts = [];
for (const viewport of [{ width: 820, height: 1180, story: true, name: "ipad" }, { width: 390, height: 844, story: false, name: "phone" }]) {
  await page.setViewportSize({ width: viewport.width, height: viewport.height });
  await page.waitForTimeout(120);
  await page.screenshot({ path: path.join(outputDir, `frontend-matrix-login-${viewport.name}.png`), fullPage: true });
  loginLayouts.push(await page.evaluate((expectedStory) => {
    const form = document.querySelector(".login-form-wrap").getBoundingClientRect();
    const submit = document.querySelector("#loginSubmit").getBoundingClientRect();
    const storyVisible = getComputedStyle(document.querySelector(".login-story")).display !== "none";
    return {
      noHorizontalOverflow: document.documentElement.scrollWidth <= document.documentElement.clientWidth,
      formContained: form.left >= 0 && form.right <= document.documentElement.clientWidth,
      submitUsable: submit.width >= 250 && submit.height >= 44,
      storyCorrect: storyVisible === expectedStory,
    };
  }, viewport.story));
}
const matrixLoginResponsive = loginLayouts.every((layout) => Object.values(layout).every(Boolean));
await page.setViewportSize({ width: 1280, height: 800 });
await page.locator("#loginPassword").fill(password);
await page.locator("#loginSubmit").click();
await page.locator("#app:not(.hidden)").waitFor();
const matrixHiddenAfterLogin = await page.evaluate(() => document.querySelector("#matrixCanvas").dataset.matrixState === "hidden");
captureErrors = true;
await page.waitForTimeout(900);
const brandSettled = await page.evaluate(() => {
  const shapes = [...document.querySelectorAll("[data-geometry-shape]")];
  return shapes.length >= 4 && shapes.every((path) => (path.getAttribute("d") || "").length > 400 && path.dataset.geometry === "hexagon");
});
const signatureEffectReady = await page.evaluate(() => {
  const spine = document.querySelector("#routeSpine");
  const trunk = document.querySelector(".spine-trunk i");
  const wasHealthy = spine.classList.contains("is-healthy");
  spine.classList.add("is-healthy");
  const healthyAnimation = getComputedStyle(trunk).animationName;
  spine.classList.toggle("is-healthy", wasHealthy);
  const currentAnimation = getComputedStyle(trunk).animationName;
  const healthSemanticsReady = wasHealthy ? currentAnimation === "spine-travel" : currentAnimation === "none";
  return [...document.styleSheets].some((sheet) => sheet.href?.includes("effects.css"))
    && getComputedStyle(spine).display !== "none"
    && healthyAnimation === "spine-travel"
    && healthSemanticsReady
    && document.querySelectorAll(".spine-route").length === 3
    && !document.querySelector(".hero-border-beam,.hero-mesh,.interaction-ripple");
});
const touchFeedback = await page.evaluate(() => {
  const target = document.querySelector("#themeToggle");
  target.dispatchEvent(new PointerEvent("pointerdown", { bubbles: true }));
  const ready = target.classList.contains("tap-active");
  target.dispatchEvent(new PointerEvent("pointerup", { bubbles: true }));
  return { ready, cleaned: !target.classList.contains("tap-active") };
});
await page.waitForTimeout(30);
touchFeedback.settle = await page.evaluate(() => document.querySelector("#themeToggle").classList.contains("tap-release"));
await page.waitForTimeout(390);
touchFeedback.settleCleaned = await page.evaluate(() => !document.querySelector("#themeToggle").classList.contains("tap-release"));

await page.locator('[data-page="network"]').click();
const iosInteractionLayer = await page.evaluate(() => {
  const activePage = document.querySelector("#network");
  const controlStrip = document.querySelector(".control-strip");
  const controlStyle = getComputedStyle(controlStrip);
  const controlHighlight = getComputedStyle(controlStrip, "::before");
  const controlRim = getComputedStyle(controlStrip, "::after");
  const bodyFont = getComputedStyle(document.body).fontFamily;
  const fontToken = getComputedStyle(document.documentElement).getPropertyValue("--font-ui");
  const glassControl = document.querySelector("#themeToggle");
  const glassBounds = glassControl.getBoundingClientRect();
  glassControl.dispatchEvent(new PointerEvent("pointerdown", {
    bubbles: true,
    pointerType: "touch",
    clientX: glassBounds.right - 2,
    clientY: glassBounds.bottom - 2,
  }));
  const glassX = Number.parseFloat(glassControl.style.getPropertyValue("--glass-x"));
  const glassTouchReady = glassControl.classList.contains("glass-contact") && glassX > 70;
  glassControl.dispatchEvent(new PointerEvent("pointerup", { bubbles: true, pointerType: "touch" }));
  return {
    pageTransitionStarted: activePage.dataset.motionState === "entering"
      && activePage.getAnimations().some((animation) => animation.playState === "running"),
    controlLayerSticky: controlStyle.position === "sticky",
    controlLayerMaterial: controlStyle.backdropFilter !== "none" || controlStyle.webkitBackdropFilter !== "none",
    pressTargetsComfortable: document.querySelector("#themeToggle").getBoundingClientRect().height >= 40,
    nativeSystemTypography: fontToken.includes("-apple-system") && fontToken.includes("PingFang SC") && !bodyFont.includes("Mona"),
    noLegacyFontDownload: !performance.getEntriesByType("resource").some((entry) => entry.name.includes("MonaSans")),
    glassSurfacesPresent: document.querySelectorAll(".liquid-glass").length >= 8,
    glassSpecularEdge: controlHighlight.backgroundImage !== "none" && controlRim.boxShadow !== "none",
    glassTouchReady,
  };
});
await page.waitForTimeout(430);
iosInteractionLayer.pageTransitionSettled = await page.evaluate(() => (
  document.querySelector("#network").dataset.motionState === "idle"
  && document.querySelector("#network").getAnimations().length === 0
));
await page.evaluate(() => window.scrollTo(0, 80));
await page.waitForTimeout(50);
iosInteractionLayer.scrollDepthFeedback = await page.evaluate(() => document.documentElement.classList.contains("shell-scrolled"));
await page.evaluate(() => window.scrollTo(0, 0));

const results = [];
async function check(track, label, assertion, evidence = "") {
  const round = results.length + 1;
  try {
    const value = await assertion();
    if (!value) throw new Error("assertion returned false");
    results.push({ round, track, check: label, status: "passed", evidence });
  } catch (error) {
    results.push({ round, track, check: label, status: "failed", evidence: `${error.name}: ${error.message}` });
  }
}

// 100 real responsive layouts across phone bottom navigation, iPad rail, and desktop sidebar.
for (let index = 0; index < 100; index += 1) {
  const width = index < 30 ? 320 + index * 8 : index < 60 ? 700 + (index - 30) * 7 : 900 + (index - 60) * 14;
  const height = 700 + (index % 9) * 61;
  await page.setViewportSize({ width, height });
  await page.locator('[data-page="network"]').click();
  const layout = await page.evaluate(() => {
    const viewport = document.documentElement.clientWidth;
    const phone = viewport <= 620;
    const tablet = viewport > 620 && viewport <= 920;
    const nav = document.querySelector(".sidebar nav");
    const sidebar = document.querySelector(".sidebar");
    const buttons = [...document.querySelectorAll(".nav-item")].map((item) => item.getBoundingClientRect()).filter((box) => box.height > 0);
    const content = document.querySelector(".content").getBoundingClientRect();
    const network = document.querySelector("#network").getBoundingClientRect();
    const tableWrap = document.querySelector(".device-table-wrap");
    const featureCopy = document.querySelector(".feature-copy");
    const deviceTable = document.querySelector(".device-table");
    const flow = document.querySelector("#flowCanvas");
    const flowBox = flow.getBoundingClientRect();
    const brandShapes = [...document.querySelectorAll("[data-geometry-shape]")];
    const brandNodes = [...document.querySelectorAll("[data-geometry-node]")];
    return {
      viewport,
      pageWidth: document.documentElement.scrollWidth,
      contentLeft: content.left,
      contentRight: content.right,
      networkLeft: network.left,
      networkRight: network.right,
      phone,
      tablet,
      sidebarBottom: getComputedStyle(sidebar).bottom,
      navColumns: getComputedStyle(nav).gridTemplateColumns.split(" ").length,
      minNavHeight: Math.min(...buttons.map((box) => box.height)),
      tableContained: tableWrap.scrollWidth >= tableWrap.clientWidth && tableWrap.getBoundingClientRect().right <= viewport + 0.5,
      featureCopyFont: Number.parseFloat(getComputedStyle(featureCopy).fontSize),
      deviceTableFont: Number.parseFloat(getComputedStyle(deviceTable).fontSize),
      motionLayerLoaded: Boolean(document.querySelector('script[src*="effects.js"]')),
      effectsStylesLoaded: [...document.styleSheets].some((sheet) => sheet.href?.includes("effects.css")),
      routeSpineVisible: getComputedStyle(document.querySelector("#routeSpine")).display !== "none"
        && document.querySelectorAll(".spine-route").length === 3,
      flowState: flow.dataset.flowState,
      flowCoversViewport: flowBox.width >= viewport && flowBox.height >= document.documentElement.clientHeight,
      flowPixelRatioBounded: flow.width <= viewport * 1.51,
      flowBudgeted: Number(flow.dataset.flowParticles) <= 16 && Number(flow.dataset.flowFps) <= 12,
      geometricBrandReady: !document.querySelector(".brand-glyph")
        && brandShapes.length >= 4
        && brandNodes.length === brandShapes.length * 3
        && brandShapes.every((path) => (path.getAttribute("d") || "").length > 400 && path.dataset.geometry)
        && [...document.querySelectorAll(".wordmark b")].every((item) => item.textContent === "QILIO"),
    };
  });
  await check("responsive", `viewport ${width}x${height}`, () => (
    layout.pageWidth <= layout.viewport
    && layout.contentLeft >= -0.5
    && layout.contentRight <= layout.viewport + 0.5
    && layout.networkLeft >= -0.5
    && layout.networkRight <= layout.viewport + 0.5
      && layout.tableContained
      && layout.featureCopyFont >= 12
      && layout.deviceTableFont >= 12
      && layout.motionLayerLoaded
      && layout.effectsStylesLoaded
      && layout.routeSpineVisible
      && ["running", "paused", "reduced"].includes(layout.flowState)
      && layout.flowCoversViewport
      && layout.flowPixelRatioBounded
      && layout.flowBudgeted
      && layout.geometricBrandReady
      && brandSettled
      && (!layout.phone || (layout.sidebarBottom !== "auto" && layout.navColumns === 4 && layout.minNavHeight >= 44))
      && (!layout.tablet || (layout.contentLeft >= 87 && layout.navColumns === 1 && layout.minNavHeight >= 44))
  ), JSON.stringify(layout));
}

// 100 navigation, theme, history, and touch-state transitions.
const pages = ["dashboard", "network", "nodes", "node", "rules", "system"];
for (let index = 0; index < 100; index += 1) {
  const width = [390, 820, 1280][index % 3];
  await page.setViewportSize({ width, height: index % 3 ? 900 : 1180 });
  const target = pages[index % pages.length];
  const phoneAdvanced = width <= 620 && ["node", "rules", "system"].includes(target);
  if (phoneAdvanced) {
    await page.locator("#mobileMore").click();
    await page.locator(`[data-mobile-page="${target}"]`).click();
  } else {
    await page.locator(`[data-page="${target}"]`).click();
  }
  if (index % 5 === 0) await page.locator("#themeToggle").click();
  if (index % 10 === 0) await page.locator("#motionToggle").click();
  const state = await page.evaluate((pageId) => {
    const visible = [...document.querySelectorAll(".page")].filter((item) => !item.hidden && item.classList.contains("active"));
    const current = [...document.querySelectorAll(".nav-item")].filter((item) => item.getAttribute("aria-current") === "page");
    const advancedPhone = document.documentElement.clientWidth <= 620 && ["node", "rules", "system"].includes(pageId);
    const active = advancedPhone ? document.querySelector("#mobileMore") : document.querySelector(`.nav-item[data-page="${pageId}"]`);
    const theme = document.documentElement.dataset.theme;
    const title = document.querySelector("#pageTitle")?.textContent || "";
    const headline = document.querySelector("#heroHeadline")?.textContent || "";
    const service = document.querySelector("#serviceState")?.textContent || "";
    const activeBox = active.getBoundingClientRect();
    return {
      visible: visible.map((item) => item.id),
      current: current.map((item) => item.dataset.page || "more"),
      activeClass: active.classList.contains("active"),
      hash: location.hash,
      theme,
      title,
      activeHeight: activeBox.height,
      viewport: document.documentElement.clientWidth,
      dialogOpen: document.querySelector("#mobileNavDialog").open,
      statusCoherent: service === "运行中" ? headline.includes("网络可用") : headline.includes("需要处理"),
      motionPressed: document.querySelector("#motionToggle").getAttribute("aria-pressed") === "true",
      motionPaused: document.documentElement.classList.contains("motion-paused"),
      flowState: document.querySelector("#flowCanvas").dataset.flowState,
    };
  }, target);
  await check("interaction", `navigate, theme, and state ${index + 1}`, () => (
    state.visible.length === 1
    && state.visible[0] === target
    && state.current.length === 1
    && state.current[0] === (phoneAdvanced ? "more" : target)
    && state.activeClass
    && state.hash === `#${target}`
    && ["light", "dark"].includes(state.theme)
    && state.title.length > 0
    && !state.dialogOpen
    && state.statusCoherent
    && state.motionPressed === state.motionPaused
    && state.flowState === (state.motionPaused ? "paused" : "running")
    && (state.viewport > 900 || state.activeHeight >= 44)
  ), JSON.stringify(state));
}

// Keep network hidden so the 3-second live poll cannot overwrite deterministic render cases.
await page.locator('[data-page="dashboard"]').click();
for (let index = 0; index < 100; index += 1) {
  const expired = index % 10 === 0;
  const expiring = index % 10 === 1;
  const noExpiry = index % 10 === 2;
  const approved = index % 3 === 0;
  const running = index % 7 !== 0;
  const deviceCount = index % 21;
  const hostileText = index % 9 === 0 ? `<img src=x onerror="window.__unsafe=1">` : "";
  const model = {
    generated_at: 1_800_000_000 + index,
    tailscale: {
      installed: true,
      online: !expired,
      ip: "100.64.0.1",
      dns_name: `server-${index}.example.ts.net`,
      lan_route: "192.0.2.0/24",
      route_approved: approved,
      key_expired: expired,
      key_expires_soon: expiring,
      key_expiry: noExpiry ? null : 1_800_000_000,
      remote_url: "http://100.64.0.1:8088",
    },
    adguard: {
      installed: true,
      running,
      queries: index * 100,
      blocked: index * 7,
      blocked_percent: index % 101,
      avg_processing_ms: index / 10,
      top_blocked: [{ name: `${hostileText}ads-${index}.example`, count: index }],
    },
    traffic: {
      available: true,
      interface: "eno1",
      rx_rate: index * 1024 * 1024,
      tx_rate: index * 1024,
      online_count: Math.ceil(deviceCount / 2),
      devices: Array.from({ length: deviceCount }, (_, item) => ({
        ip: `192.168.1.${item + 2}`,
        mac: `AA:BB:CC:DD:EE:${String(item).padStart(2, "0")}`,
        online: item % 2 === 0,
        last_seen: 1_800_000_000 - item * 60,
        rx_rate: item * 2048,
        tx_rate: item * 512,
        rx_bytes: item * 1024 * 1024,
        tx_bytes: item * 1024,
      })),
    },
  };
  const rendered = await page.evaluate((data) => {
    window.__unsafe = 0;
    renderNetwork(data);
    const rows = document.querySelectorAll("#deviceTableBody tr");
    const notice = document.querySelector("#tailscaleNotice");
    const meter = document.querySelector("#adguardMeter");
    const blocked = document.querySelector("#topBlockedList").textContent;
    return {
      rows: rows.length,
      notice: notice.textContent,
      noticeHidden: notice.classList.contains("hidden"),
      meter: Number.parseFloat(meter.style.width),
      blocked,
      unsafe: window.__unsafe,
      remoteEnabled: !document.querySelector("#copyRemoteAddress").disabled,
      stateText: document.querySelector("#adguardState").textContent,
      expiryText: document.querySelector("#tailscaleExpiry").textContent,
    };
  }, model);
  const expectedRows = deviceCount || 1;
  await check("rendering", `render live network model ${index + 1}`, () => (
    rendered.rows === expectedRows
    && rendered.meter >= 0
    && rendered.meter <= 100
    && rendered.unsafe === 0
    && rendered.remoteEnabled
    && rendered.stateText.includes(running ? "防护中" : "未运行")
    && (!expired || rendered.notice.includes("已经过期"))
    && (!expiring || rendered.notice.includes("7 天内过期"))
    && (!noExpiry || rendered.expiryText.includes("长期有效"))
    && (approved || rendered.notice.includes("批准家庭子网"))
  ), JSON.stringify(rendered));
}

await page.setViewportSize({ width: 820, height: 1180 });
await page.locator('[data-page="network"]').click();
await page.waitForTimeout(430);
await page.waitForTimeout(700);
await page.screenshot({ path: path.join(outputDir, "frontend-300-ipad.png"), fullPage: false });
await page.locator('[data-page="dashboard"]').click();
await page.waitForTimeout(430);
await page.waitForTimeout(700);
await page.screenshot({ path: path.join(outputDir, "frontend-300-ipad-dashboard.png"), fullPage: false });
await page.locator('[data-page="network"]').click();
await page.setViewportSize({ width: 390, height: 844 });
await page.waitForTimeout(430);
await page.screenshot({ path: path.join(outputDir, "frontend-300-phone.png"), fullPage: false });
await page.locator("#mobileMore").click();
const mobileSheetMotion = await page.evaluate(() => (
  document.querySelector("#mobileNavDialog").open
  && getComputedStyle(document.querySelector(".mobile-nav-sheet")).animationName === "sheet-enter"
));
await page.waitForTimeout(460);
await page.screenshot({ path: path.join(outputDir, "frontend-300-phone-more.png"), fullPage: false });
await page.locator("#mobileNavClose").click();
await page.setViewportSize({ width: 1280, height: 800 });
await page.locator('[data-page="dashboard"]').click();
await page.waitForTimeout(430);
await page.waitForTimeout(700);
await page.screenshot({ path: path.join(outputDir, "frontend-300-dashboard.png"), fullPage: false });
await page.locator("#motionToggle").click();
const persistedPage = await context.newPage();
await persistedPage.goto(`${baseUrl}/?qa=motion-${Date.now()}#dashboard`, { waitUntil: "domcontentloaded" });
await persistedPage.locator("#app:not(.hidden)").waitFor();
const motionPersistence = await persistedPage.evaluate(() => (
  document.documentElement.classList.contains("motion-paused")
  && document.querySelector("#motionToggle").getAttribute("aria-pressed") === "true"
  && document.querySelector("#flowCanvas").dataset.flowState === "paused"
));
await persistedPage.locator("#motionToggle").click();
await persistedPage.close();

const reducedContext = await browser.newContext({ viewport: { width: 820, height: 1180 }, reducedMotion: "reduce" });
const reducedPage = await reducedContext.newPage();
await reducedPage.goto(baseUrl, { waitUntil: "domcontentloaded" });
const reducedMotionFallback = await reducedPage.evaluate(() => (
  document.querySelector("#flowCanvas").dataset.flowState === "reduced"
  && document.querySelector("#matrixCanvas").dataset.matrixState === "reduced"
  && document.querySelector("#motionToggle").disabled
  && document.documentElement.classList.contains("motion-paused")
));
await reducedPage.locator("#loginPassword").fill(password);
await reducedPage.locator("#loginSubmit").click();
await reducedPage.locator("#app:not(.hidden)").waitFor();
await reducedPage.locator('[data-page="network"]').click();
const reducedNavigationFallback = await reducedPage.evaluate(() => (
  document.querySelector("#network").dataset.motionState !== "entering"
  && document.querySelector("#network").getAnimations().length === 0
));
await reducedContext.close();

const failures = results.filter((item) => item.status !== "passed");
const unexpectedResponses = responseFailures.filter((item) => !(item.status === 502 && item.url.includes("/api/nodes")));
const summary = {
  generated_at: new Date().toISOString(),
  browser: "Microsoft Edge / Playwright",
  total: results.length,
  passed: results.length - failures.length,
  failed: failures.length,
  browser_errors: browserErrors,
  blocked_environment_injections: blockedEnvironmentInjections.length,
  expected_node_unavailable_responses: responseFailures.length - unexpectedResponses.length,
  unexpected_responses: unexpectedResponses,
  brand_settled: brandSettled,
  route_spine_ready: signatureEffectReady,
  touch_feedback_ready: touchFeedback.ready,
  touch_feedback_cleanup: touchFeedback.cleaned,
  touch_settle_ready: touchFeedback.settle,
  touch_settle_cleanup: touchFeedback.settleCleaned,
  ios_interaction_layer: iosInteractionLayer,
  mobile_sheet_motion: mobileSheetMotion,
  matrix_login_moving: matrixLoginMoving,
  matrix_login_responsive: matrixLoginResponsive,
  matrix_hidden_after_login: matrixHiddenAfterLogin,
  motion_persistence: motionPersistence,
  reduced_motion_fallback: reducedMotionFallback,
  reduced_navigation_fallback: reducedNavigationFallback,
  tracks: Object.fromEntries(["responsive", "interaction", "rendering"].map((track) => [track, {
    passed: results.filter((item) => item.track === track && item.status === "passed").length,
    total: results.filter((item) => item.track === track).length,
  }])),
  failures,
  results,
};
await writeFile(path.join(root, "qa", "frontend-300-live.json"), JSON.stringify(summary, null, 2), "utf8");
const report = [
  "# 前端真实浏览器 300 轮门禁",
  "",
  `生成时间：${summary.generated_at}`,
  `浏览器：${summary.browser}`,
  "",
  "| 轨道 | 通过 |",
  "|---|---:|",
  ...Object.entries(summary.tracks).map(([name, value]) => `| ${name} | ${value.passed}/${value.total} |`),
  "",
  `浏览器控制台错误：${browserErrors.length}`,
  `被 CSP 阻止的本机安全软件注入：${blockedEnvironmentInjections.length}`,
  `非预期 HTTP 错误：${unexpectedResponses.length}`,
  `参数化几何 Logo 完成一次有意义的形变：${brandSettled ? "通过" : "失败"}`,
  `流路脊线动效与健康状态语义：${signatureEffectReady ? "通过" : "失败"}`,
  `按钮触摸反馈：${touchFeedback.ready ? "通过" : "失败"}`,
  `触摸反馈自动清理：${touchFeedback.cleaned ? "通过" : "失败"}`,
  `iOS 式释放回弹与清理：${touchFeedback.settle && touchFeedback.settleCleaned ? "通过" : "失败"}`,
  `页面方向转场与材质控制层：${Object.values(iosInteractionLayer).every(Boolean) ? "通过" : "失败"}`,
  `手机底部 Sheet 转场：${mobileSheetMotion ? "通过" : "失败"}`,
  `登录页 Matrix 数据流持续运动：${matrixLoginMoving ? "通过" : "失败"}`,
  `登录页 iPad / 手机响应式：${matrixLoginResponsive ? "通过" : "失败"}`,
  `登录后数据流自动停止：${matrixHiddenAfterLogin ? "通过" : "失败"}`,
  `动效暂停状态持久化：${motionPersistence ? "通过" : "失败"}`,
  `系统减少动态效果降级：${reducedMotionFallback ? "通过" : "失败"}`,
  `减少动态效果下页面转场降级：${reducedNavigationFallback ? "通过" : "失败"}`,
  `演示环境节点服务不可用（已验证降级界面）：${summary.expected_node_unavailable_responses}`,
  "",
  "## 失败项",
  "",
  ...(failures.length ? failures.map((item) => `- #${item.round} ${item.check}: ${item.evidence}`) : ["无。"]),
  "",
].join("\n");
await writeFile(path.join(root, "qa", "frontend-300-live.md"), report, "utf8");
await browser.close();
console.log(JSON.stringify({ passed: summary.passed, total: summary.total, tracks: summary.tracks, browser_errors: browserErrors.length, unexpected_responses: unexpectedResponses.length }));
if (results.length !== 300 || failures.length || browserErrors.length || unexpectedResponses.length || !brandSettled || !signatureEffectReady || !touchFeedback.ready || !touchFeedback.cleaned || !touchFeedback.settle || !touchFeedback.settleCleaned || !Object.values(iosInteractionLayer).every(Boolean) || !mobileSheetMotion || !matrixLoginMoving || !matrixLoginResponsive || !matrixHiddenAfterLogin || !motionPersistence || !reducedMotionFallback || !reducedNavigationFallback) process.exitCode = 1;
