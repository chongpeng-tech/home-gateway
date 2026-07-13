"use strict";

// Framework-free progressive enhancement for the QILIO Route Spine.
// Every control remains functional when this file is blocked or disabled.
(() => {
  const root = document.documentElement;
  const canvas = document.getElementById("flowCanvas");
  const toggle = document.getElementById("motionToggle");
  const routeSpine = document.getElementById("routeSpine");
  if (!canvas || !toggle) return;
  const context = canvas.getContext("2d", { alpha: true });
  if (!context) return;

  const reducedQuery = window.matchMedia("(prefers-reduced-motion: reduce)");
  const lowPower = Boolean(navigator.connection?.saveData) || (navigator.hardwareConcurrency && navigator.hardwareConcurrency <= 4);
  const targetFps = lowPower ? 8 : 12;
  const frameInterval = 1000 / targetFps;
  let width = 1;
  let height = 1;
  let scale = 1;
  let frameRequest = 0;
  let lastFrame = 0;
  let visible = document.visibilityState === "visible";
  let paused = false;
  let seed = 0x51f15e;
  let traces = [];
  let markRequest = 0;
  let pressedTarget = null;
  let releaseTimer = 0;
  let scrollRequest = 0;
  let lastPage = null;
  const pageOrder = ["dashboard", "network", "nodes", "node", "rules", "system"];
  const pressableSelector = ".button,.nav-item,.icon-button,.quiet-icon,.node-card,.action-row,.control-jump,.copy-field button,.subscription-disclosure>summary,.mobile-nav-sheet nav button,.mobile-nav-sheet header button,.switch-row";
  try { paused = localStorage.getItem("hg-motion") === "paused"; } catch { /* private mode */ }

  function random() {
    seed = (seed * 1664525 + 1013904223) >>> 0;
    return seed / 4294967296;
  }

  function makeTrace() {
    return {
      y: random() * height,
      phase: random() * Math.PI * 2,
      speed: 0.00008 + random() * 0.00005,
      tone: random() > 0.7 ? "direct" : "channel",
    };
  }

  function resize() {
    width = Math.max(1, window.innerWidth);
    height = Math.max(1, window.innerHeight);
    scale = Math.min(window.devicePixelRatio || 1, 1.5);
    canvas.width = Math.round(width * scale);
    canvas.height = Math.round(height * scale);
    canvas.style.width = `${width}px`;
    canvas.style.height = `${height}px`;
    context.setTransform(scale, 0, 0, scale, 0, 0);
    const count = Math.max(6, Math.min(lowPower ? 10 : 16, Math.round(width / 110)));
    traces = Array.from({ length: count }, makeTrace);
    canvas.dataset.flowParticles = String(count);
    canvas.dataset.flowFps = String(targetFps);
    drawField(0);
  }

  function drawField(time) {
    context.clearRect(0, 0, width, height);
    const dark = root.dataset.theme === "dark";
    context.lineWidth = 0.65;
    for (const trace of traces) {
      const drift = Math.sin(time * trace.speed + trace.phase) * 18;
      context.beginPath();
      context.moveTo(-20, trace.y + drift);
      context.bezierCurveTo(width * 0.28, trace.y - 24 + drift, width * 0.68, trace.y + 22 - drift, width + 20, trace.y + drift * 0.45);
      context.strokeStyle = trace.tone === "direct"
        ? (dark ? "rgba(104,183,147,.13)" : "rgba(39,116,91,.08)")
        : (dark ? "rgba(121,167,242,.12)" : "rgba(45,100,200,.075)");
      context.stroke();
    }
  }

  function radiusAt(angle, sides) {
    const sector = Math.PI * 2 / sides;
    const sideNormal = -Math.PI / 2 + Math.PI / sides;
    const offset = ((angle - sideNormal + Math.PI / sides) % sector + sector) % sector - Math.PI / sides;
    return 16.4 * Math.cos(Math.PI / sides) / Math.cos(offset);
  }

  function paintMarks(mix, name) {
    const eased = mix * mix * (3 - 2 * mix);
    document.querySelectorAll("[data-geometry-shape]").forEach((path) => {
      const points = [];
      for (let index = 0; index <= 64; index += 1) {
        const angle = -Math.PI / 2 + index / 64 * Math.PI * 2;
        const radius = radiusAt(angle, 3) * (1 - eased) + radiusAt(angle, 6) * eased;
        points.push(`${index ? "L" : "M"}${(24 + Math.cos(angle) * radius).toFixed(2)} ${(24 + Math.sin(angle) * radius).toFixed(2)}`);
      }
      path.setAttribute("d", `${points.join("")}Z`);
      path.dataset.geometry = name;
      path.ownerSVGElement.querySelectorAll("[data-geometry-node]").forEach((node, index) => {
        const angle = -Math.PI / 2 + index * Math.PI * 2 / 3;
        const radius = radiusAt(angle, 3) * (1 - eased) + radiusAt(angle, 6) * eased;
        node.setAttribute("cx", (24 + Math.cos(angle) * radius).toFixed(2));
        node.setAttribute("cy", (24 + Math.sin(angle) * radius).toFixed(2));
      });
    });
  }

  function animateMarks() {
    if (markRequest) cancelAnimationFrame(markRequest);
    if (paused || reducedQuery.matches) {
      paintMarks(1, "hexagon");
      return;
    }
    const started = performance.now();
    const step = (time) => {
      const progress = Math.min(1, (time - started) / 720);
      paintMarks(progress, progress < 1 ? "triangle-to-hexagon" : "hexagon");
      if (progress < 1) markRequest = requestAnimationFrame(step);
      else markRequest = 0;
    };
    markRequest = requestAnimationFrame(step);
  }

  function replaySpine() {
    if (!routeSpine || paused || reducedQuery.matches) return;
    routeSpine.classList.remove("route-enter");
    requestAnimationFrame(() => routeSpine.classList.add("route-enter"));
    window.setTimeout(() => routeSpine.classList.remove("route-enter"), 520);
  }

  function animationAllowed() {
    return !paused && !reducedQuery.matches;
  }

  function clearPageMotion(page) {
    page.classList.remove("motion-enter-forward", "motion-enter-backward", "motion-enter-neutral");
    page.dataset.motionState = "idle";
  }

  function animatePage(pageName) {
    const page = document.getElementById(pageName);
    if (!page) return;
    const previousIndex = pageOrder.indexOf(lastPage);
    const nextIndex = pageOrder.indexOf(pageName);
    const direction = lastPage === null || previousIndex === nextIndex ? "neutral" : nextIndex > previousIndex ? "forward" : "backward";
    lastPage = pageName;
    clearPageMotion(page);
    if (!animationAllowed()) return;

    const offset = direction === "forward" ? 16 : direction === "backward" ? -16 : 0;
    page.dataset.motionState = "entering";
    if (typeof page.animate === "function") {
      const animation = page.animate([
        { opacity: .14, transform: `translate3d(${offset}px, 6px, 0) scale(.995)` },
        { opacity: 1, transform: "translate3d(0, 0, 0) scale(1)" },
      ], { duration: direction === "neutral" ? 300 : 360, easing: "cubic-bezier(.2,.86,.24,1)" });
      animation.finished.then(() => clearPageMotion(page), () => clearPageMotion(page));
    } else {
      page.classList.add(`motion-enter-${direction}`);
      window.setTimeout(() => clearPageMotion(page), 400);
    }

    const heading = document.querySelector(".page-heading");
    heading?.animate?.([
      { opacity: .36, transform: `translate3d(${offset * .35}px, 3px, 0)` },
      { opacity: 1, transform: "none" },
    ], { duration: 280, easing: "cubic-bezier(.2,.86,.24,1)" });

    const selectedNav = document.querySelector(".nav-item.active");
    if (selectedNav) {
      selectedNav.classList.remove("nav-settle");
      requestAnimationFrame(() => selectedNav.classList.add("nav-settle"));
      window.setTimeout(() => selectedNav.classList.remove("nav-settle"), 420);
    }
  }

  function releasePress(withSettle = true) {
    if (!pressedTarget) return;
    const target = pressedTarget;
    pressedTarget = null;
    target.classList.remove("tap-active");
    if (!withSettle || !animationAllowed()) return;
    target.classList.remove("tap-release");
    requestAnimationFrame(() => target.classList.add("tap-release"));
    window.clearTimeout(releaseTimer);
    releaseTimer = window.setTimeout(() => target.classList.remove("tap-release"), 380);
  }

  function syncScrollLayer() {
    scrollRequest = 0;
    root.classList.toggle("shell-scrolled", window.scrollY > 18);
  }

  function schedule() {
    if (!frameRequest && visible && !paused && !reducedQuery.matches) frameRequest = requestAnimationFrame(draw);
  }

  function draw(time) {
    frameRequest = 0;
    if (!visible || paused || reducedQuery.matches) return;
    if (time - lastFrame >= frameInterval) {
      drawField(time);
      lastFrame = time;
    }
    schedule();
  }

  function syncControl(persist = false) {
    const reduced = reducedQuery.matches;
    root.classList.toggle("motion-paused", paused || reduced);
    canvas.dataset.flowState = reduced ? "reduced" : paused ? "paused" : "running";
    toggle.disabled = reduced;
    toggle.setAttribute("aria-pressed", String(paused));
    toggle.setAttribute("aria-label", reduced ? "系统已开启减少动态效果" : paused ? "恢复路径动效" : "暂停路径动效");
    toggle.title = toggle.getAttribute("aria-label");
    if (persist) try { localStorage.setItem("hg-motion", paused ? "paused" : "running"); } catch { /* private mode */ }
    if (paused || reduced) {
      if (frameRequest) cancelAnimationFrame(frameRequest);
      frameRequest = 0;
      drawField(0);
      paintMarks(1, "hexagon");
    } else {
      animateMarks();
      schedule();
    }
  }

  document.addEventListener("hg:page-activated", (event) => {
    animatePage(event.detail?.page);
    if (event.detail?.page === "dashboard") {
      replaySpine();
      animateMarks();
    }
  });
  document.addEventListener("pointerdown", (event) => {
    if (event.button !== 0) return;
    const target = event.target.closest?.(pressableSelector);
    if (!target || target.disabled || target.matches?.(":disabled") || !animationAllowed()) return;
    releasePress(false);
    pressedTarget = target;
    target.classList.remove("tap-release");
    target.classList.add("tap-active");
  }, { passive: true });
  document.addEventListener("pointerup", () => releasePress(true), { passive: true });
  document.addEventListener("pointercancel", () => releasePress(false), { passive: true });

  ["serviceState", "forwardState", "nodeState", "ruleCoverage", "globalHealth", "globalMode", "globalNode"].forEach((id) => {
    const element = document.getElementById(id);
    if (!element) return;
    new MutationObserver(() => {
      if (!animationAllowed()) return;
      element.animate([
        { opacity: .42, transform: "translateY(3px)" },
        { opacity: 1, transform: "none" },
      ], { duration: 240, easing: "cubic-bezier(.2,.86,.24,1)" });
    }).observe(element, { childList: true, characterData: true, subtree: true });
  });

  toggle.addEventListener("click", () => { paused = !paused; syncControl(true); });
  window.addEventListener("resize", resize, { passive: true });
  window.addEventListener("scroll", () => {
    if (!scrollRequest) scrollRequest = requestAnimationFrame(syncScrollLayer);
  }, { passive: true });
  document.addEventListener("visibilitychange", () => { visible = document.visibilityState === "visible"; if (visible) schedule(); });
  reducedQuery.addEventListener?.("change", () => syncControl(false));
  new MutationObserver(() => drawField(0)).observe(root, { attributes: true, attributeFilter: ["data-theme"] });

  resize();
  paintMarks(0, "triangle");
  syncControl(false);
  syncScrollLayer();
  replaySpine();
})();

// Pointer-responsive specular light for Liquid Glass. The host never moves,
// so touch feedback, sticky positioning and dialog transitions stay independent.
(() => {
  const root = document.documentElement;
  const reducedMotion = window.matchMedia("(prefers-reduced-motion: reduce)");
  const reducedTransparency = window.matchMedia("(prefers-reduced-transparency: reduce)");
  const finePointer = window.matchMedia("(hover: hover) and (pointer: fine)");
  let frame = 0;
  let pendingElement = null;
  let pendingX = 0;
  let pendingY = 0;
  let touchedGlass = null;
  let releaseTimer = 0;

  function effectsAllowed() {
    return !reducedMotion.matches && !reducedTransparency.matches && !root.classList.contains("motion-paused");
  }

  function paintGlassPoint(element, clientX, clientY) {
    const bounds = element.getBoundingClientRect();
    if (!bounds.width || !bounds.height) return;
    const x = Math.max(0, Math.min(100, (clientX - bounds.left) / bounds.width * 100));
    const y = Math.max(0, Math.min(100, (clientY - bounds.top) / bounds.height * 100));
    element.style.setProperty("--glass-x", `${x.toFixed(1)}%`);
    element.style.setProperty("--glass-y", `${y.toFixed(1)}%`);
  }

  function queueGlassPoint(element, clientX, clientY) {
    pendingElement = element;
    pendingX = clientX;
    pendingY = clientY;
    if (frame) return;
    frame = requestAnimationFrame(() => {
      frame = 0;
      if (pendingElement) paintGlassPoint(pendingElement, pendingX, pendingY);
    });
  }

  function resetGlass(element) {
    if (!element) return;
    element.classList.remove("glass-tracking", "glass-contact");
    element.style.setProperty("--glass-x", "50%");
    element.style.setProperty("--glass-y", "16%");
  }

  document.addEventListener("pointermove", (event) => {
    if (!finePointer.matches || !effectsAllowed()) return;
    const glass = event.target.closest?.(".glass-clear");
    if (!glass) return;
    glass.classList.add("glass-tracking");
    queueGlassPoint(glass, event.clientX, event.clientY);
  }, { passive: true });

  document.addEventListener("pointerout", (event) => {
    const glass = event.target.closest?.(".glass-clear");
    if (!glass || (event.relatedTarget && glass.contains(event.relatedTarget))) return;
    resetGlass(glass);
  }, { passive: true });

  document.addEventListener("pointerdown", (event) => {
    if (event.pointerType === "mouse" || !effectsAllowed()) return;
    touchedGlass = event.target.closest?.(".glass-clear") || null;
    if (!touchedGlass) return;
    window.clearTimeout(releaseTimer);
    touchedGlass.classList.add("glass-contact");
    paintGlassPoint(touchedGlass, event.clientX, event.clientY);
  }, { passive: true });

  const releaseGlass = () => {
    if (!touchedGlass) return;
    const glass = touchedGlass;
    touchedGlass = null;
    releaseTimer = window.setTimeout(() => resetGlass(glass), reducedMotion.matches ? 0 : 150);
  };
  document.addEventListener("pointerup", releaseGlass, { passive: true });
  document.addEventListener("pointercancel", releaseGlass, { passive: true });

  const resetAllGlass = () => document.querySelectorAll(".liquid-glass").forEach(resetGlass);
  reducedMotion.addEventListener?.("change", resetAllGlass);
  reducedTransparency.addEventListener?.("change", resetAllGlass);
})();
