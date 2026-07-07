"use strict";

// Framework-free, low-cost adaptations of flow-field and animated-grid ideas.
// See third_party/magicui for the preserved MIT-licensed upstream references.
(() => {
  const root = document.documentElement;
  const canvas = document.getElementById("flowCanvas");
  const toggle = document.getElementById("motionToggle");
  if (!canvas || !toggle) return;
  const context = canvas.getContext("2d", { alpha: true });
  if (!context) return;

  const reducedQuery = window.matchMedia("(prefers-reduced-motion: reduce)");
  const lowPower = Boolean(navigator.connection?.saveData) || (navigator.hardwareConcurrency && navigator.hardwareConcurrency <= 4);
  const targetFps = lowPower ? 14 : 24;
  const frameInterval = 1000 / targetFps;
  const pointer = { x: -1000, y: -1000 };
  let width = 1;
  let height = 1;
  let scale = 1;
  let particles = [];
  let frameRequest = 0;
  let lastFrame = 0;
  let lastLogoFrame = 0;
  let visible = document.visibilityState === "visible";
  let seed = 0x51f15e;
  let paused = false;
  try { paused = localStorage.getItem("hg-motion") === "paused"; } catch { /* private mode */ }

  const coarsePointer = window.matchMedia("(pointer: coarse)").matches;
  const revealSelector = ".hero-card,.metric-card,.surface,.section-toolbar,.node-card,.topbar";
  root.classList.add("motion-ready");
  if (lowPower) root.classList.add("motion-lite");

  function revealAll() {
    document.querySelectorAll("[data-reveal-bound]").forEach((element) => element.classList.add("is-revealed"));
  }

  const revealObserver = new IntersectionObserver((entries) => {
    for (const entry of entries) {
      if (!entry.isIntersecting) continue;
      entry.target.classList.add("is-revealed");
      revealObserver.unobserve(entry.target);
    }
  }, { rootMargin: "0px 0px -5%", threshold: 0.06 });

  function revealCandidates(scope = document) {
    const candidates = [];
    if (scope.matches?.(revealSelector)) candidates.push(scope);
    scope.querySelectorAll?.(revealSelector).forEach((element) => candidates.push(element));
    return candidates;
  }

  function observeReveals(scope = document) {
    const candidates = revealCandidates(scope);
    candidates.forEach((element, index) => {
      if (element.dataset.revealBound) return;
      element.dataset.revealBound = "true";
      element.style.setProperty("--reveal-delay", `${Math.min(index % 6, 5) * 48}ms`);
      if (paused || reducedQuery.matches) element.classList.add("is-revealed");
      else revealObserver.observe(element);
    });
  }

  function replayReveals(scope) {
    const candidates = revealCandidates(scope);
    candidates.forEach((element, index) => {
      revealObserver.unobserve(element);
      element.dataset.revealBound = "true";
      element.style.setProperty("--reveal-delay", `${Math.min(index % 6, 5) * 48}ms`);
      if (paused || reducedQuery.matches) {
        element.classList.add("is-revealed");
        return;
      }
      element.classList.remove("is-revealed");
      revealObserver.observe(element);
    });
  }

  observeReveals();
  new MutationObserver((records) => {
    for (const record of records) {
      for (const node of record.addedNodes) if (node.nodeType === 1) observeReveals(node);
    }
  }).observe(document.body, { childList: true, subtree: true });

  document.addEventListener("hg:page-activated", (event) => {
    const page = document.getElementById(event.detail?.page || "");
    if (page?.classList.contains("page") && !page.hidden) replayReveals(page);
  });

  const liveValues = ["serviceState", "forwardState", "nodeState", "ruleCoverage", "nodeTotal"];
  liveValues.forEach((id) => {
    const element = document.getElementById(id);
    if (!element) return;
    new MutationObserver(() => {
      if (paused || reducedQuery.matches) return;
      element.animate([
        { opacity: 0.38, transform: "translateY(4px)" },
        { opacity: 1, transform: "translateY(0)" },
      ], { duration: 340, easing: "cubic-bezier(.2,.8,.2,1)" });
    }).observe(element, { childList: true, characterData: true, subtree: true });
  });

  let activeCard = null;
  let pointerFrame = 0;
  let pendingPointer = null;
  function paintPointerEffects(event) {
    root.style.setProperty("--ambient-x", `${event.clientX}px`);
    root.style.setProperty("--ambient-y", `${event.clientY}px`);
    if (coarsePointer || paused || reducedQuery.matches) return;
    const card = event.target.closest?.(".surface,.metric-card,.node-card,.hero-card");
    if (activeCard && activeCard !== card) activeCard.classList.remove("has-pointer");
    activeCard = card || null;
    if (card) {
      const rect = card.getBoundingClientRect();
      card.style.setProperty("--pointer-x", `${event.clientX - rect.left}px`);
      card.style.setProperty("--pointer-y", `${event.clientY - rect.top}px`);
      card.classList.add("has-pointer");
    }
    const consoleCard = event.target.closest?.(".route-console");
    if (consoleCard) {
      const rect = consoleCard.getBoundingClientRect();
      const rotateY = ((event.clientX - rect.left) / rect.width - 0.5) * 6;
      const rotateX = -((event.clientY - rect.top) / rect.height - 0.5) * 5;
      consoleCard.style.setProperty("--tilt-x", `${rotateX.toFixed(2)}deg`);
      consoleCard.style.setProperty("--tilt-y", `${rotateY.toFixed(2)}deg`);
    }
  }

  window.addEventListener("pointermove", (event) => {
    pointer.x = event.clientX;
    pointer.y = event.clientY;
    pendingPointer = event;
    if (pointerFrame) return;
    pointerFrame = requestAnimationFrame(() => {
      pointerFrame = 0;
      if (pendingPointer) paintPointerEffects(pendingPointer);
    });
  }, { passive: true });

  document.addEventListener("pointerout", (event) => {
    const card = event.target.closest?.(".surface,.metric-card,.node-card,.hero-card");
    if (card && !card.contains(event.relatedTarget)) {
      card.classList.remove("has-pointer");
      if (activeCard === card) activeCard = null;
    }
  }, { passive: true });

  document.addEventListener("pointerdown", (event) => {
    const target = event.target.closest?.(".button,.nav-item,.icon-button,.node-card,.action-row");
    if (!target || target.disabled || reducedQuery.matches) return;
    target.classList.add("tap-active");
    const clear = () => target.classList.remove("tap-active");
    target.addEventListener("pointerup", clear, { once: true });
    target.addEventListener("pointercancel", clear, { once: true });
  }, { passive: true });

  document.addEventListener("click", (event) => {
    const target = event.target.closest?.(".button,.nav-item,.icon-button,.node-card,.action-row");
    if (!target || target.disabled || paused || reducedQuery.matches) return;
    const rect = target.getBoundingClientRect();
    const wave = document.createElement("span");
    wave.className = "interaction-ripple";
    wave.style.left = `${event.detail ? event.clientX - rect.left : rect.width / 2}px`;
    wave.style.top = `${event.detail ? event.clientY - rect.top : rect.height / 2}px`;
    target.appendChild(wave);
    wave.addEventListener("animationend", () => wave.remove(), { once: true });
    window.setTimeout(() => wave.remove(), 700);
  });

  function random() {
    seed = (seed * 1664525 + 1013904223) >>> 0;
    return seed / 4294967296;
  }

  function makeParticle() {
    return {
      x: random() * width,
      y: random() * height,
      age: random() * 420,
      life: 280 + random() * 320,
      speed: 0.42 + random() * 0.46,
      tone: random() > 0.72 ? 1 : 0,
    };
  }

  function resetParticle(particle) {
    const edge = Math.floor(random() * 4);
    particle.x = edge < 2 ? random() * width : edge === 2 ? 0 : width;
    particle.y = edge > 1 ? random() * height : edge === 0 ? 0 : height;
    particle.age = 0;
    particle.life = 280 + random() * 320;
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
    const divisor = lowPower ? 30000 : 19000;
    const count = Math.max(24, Math.min(lowPower ? 42 : 78, Math.round(width * height / divisor)));
    particles = Array.from({ length: count }, makeParticle);
    canvas.dataset.flowParticles = String(count);
    canvas.dataset.flowFps = String(targetFps);
    renderScene(performance.now(), false);
  }

  function fieldAngle(x, y, time) {
    const nx = x / Math.max(width, 1);
    const ny = y / Math.max(height, 1);
    let angle = Math.sin(ny * 8.4 + time * 0.00019) * 1.08;
    angle += Math.cos(nx * 7.1 - time * 0.00014) * 0.92;
    angle += Math.sin((nx + ny) * 5.2 + time * 0.00009) * 0.38;
    const dx = pointer.x - x;
    const dy = pointer.y - y;
    const distance = Math.hypot(dx, dy);
    if (distance < 180 && distance > 1) angle += Math.atan2(dy, dx) * (1 - distance / 180) * 0.55;
    return angle;
  }

  function drawGrid(dark) {
    context.beginPath();
    const step = width < 620 ? 44 : 56;
    for (let x = step / 2; x < width; x += step) { context.moveTo(x, 0); context.lineTo(x, height); }
    for (let y = step / 2; y < height; y += step) { context.moveTo(0, y); context.lineTo(width, y); }
    context.strokeStyle = dark ? "rgba(121,192,255,.035)" : "rgba(23,92,211,.035)";
    context.lineWidth = 0.7;
    context.stroke();
  }

  function renderScene(time, advance) {
    const dark = root.dataset.theme === "dark";
    context.clearRect(0, 0, width, height);
    drawGrid(dark);
    context.lineWidth = 0.8;
    context.lineCap = "round";
    for (const particle of particles) {
      const previousX = particle.x;
      const previousY = particle.y;
      if (advance) {
        const angle = fieldAngle(particle.x, particle.y, time);
        particle.x += Math.cos(angle) * particle.speed;
        particle.y += Math.sin(angle) * particle.speed;
        particle.age += 1;
        if (particle.age > particle.life || particle.x < -8 || particle.x > width + 8 || particle.y < -8 || particle.y > height + 8) resetParticle(particle);
      }
      context.beginPath();
      context.moveTo(previousX, previousY);
      context.lineTo(particle.x, particle.y);
      context.strokeStyle = particle.tone
        ? (dark ? "rgba(86,211,100,.32)" : "rgba(22,121,75,.22)")
        : (dark ? "rgba(121,192,255,.26)" : "rgba(23,92,211,.18)");
      context.stroke();
    }
  }

  function updateMarks(time) {
    const shapes = [
      { sides: 3, name: "triangle" },
      { sides: 4, name: "square" },
      { sides: 6, name: "hexagon" },
      { sides: 24, name: "circle" },
    ];
    const segment = 2400;
    const phase = (time / segment) % shapes.length;
    const shapeIndex = Math.floor(phase);
    const local = phase - shapeIndex;
    const hold = 0.34;
    const rawMix = Math.max(0, Math.min(1, (local - hold) / (1 - hold)));
    const mix = rawMix * rawMix * (3 - 2 * rawMix);
    const from = shapes[shapeIndex];
    const to = shapes[(shapeIndex + 1) % shapes.length];
    const radiusFor = (angle, sides) => {
      const sector = Math.PI * 2 / sides;
      const sideNormal = -Math.PI / 2 + Math.PI / sides;
      const offset = ((angle - sideNormal + Math.PI / sides) % sector + sector) % sector - Math.PI / sides;
      return 16.4 * Math.cos(Math.PI / sides) / Math.cos(offset);
    };
    const blendedRadius = (angle) => radiusFor(angle, from.sides) * (1 - mix) + radiusFor(angle, to.sides) * mix;
    for (const path of document.querySelectorAll("[data-geometry-shape]")) {
      const points = [];
      for (let index = 0; index <= 64; index += 1) {
        const angle = -Math.PI / 2 + index / 64 * Math.PI * 2;
        const radius = blendedRadius(angle);
        const x = 24 + Math.cos(angle) * radius;
        const y = 24 + Math.sin(angle) * radius;
        points.push(`${index ? "L" : "M"}${x.toFixed(2)} ${y.toFixed(2)}`);
      }
      path.setAttribute("d", `${points.join("")}Z`);
      path.dataset.geometry = rawMix === 0 ? from.name : `${from.name}-to-${to.name}`;
      path.ownerSVGElement.querySelectorAll("[data-geometry-node]").forEach((node, index) => {
        const angle = -Math.PI / 2 + index * Math.PI * 2 / 3;
        const radius = blendedRadius(angle);
        node.setAttribute("cx", (24 + Math.cos(angle) * radius).toFixed(2));
        node.setAttribute("cy", (24 + Math.sin(angle) * radius).toFixed(2));
      });
    }
  }

  function schedule() {
    if (!frameRequest && visible && !paused && !reducedQuery.matches) frameRequest = requestAnimationFrame(draw);
  }

  function draw(time) {
    frameRequest = 0;
    if (!visible || paused || reducedQuery.matches) return;
    if (time - lastFrame >= frameInterval) {
      renderScene(time, true);
      lastFrame = time;
    }
    if (time - lastLogoFrame >= 80) {
      updateMarks(time);
      lastLogoFrame = time;
    }
    schedule();
  }

  function syncControl(persist = false) {
    const reduced = reducedQuery.matches;
    root.classList.toggle("motion-paused", paused || reduced);
    canvas.dataset.flowState = reduced ? "reduced" : paused ? "paused" : "running";
    toggle.disabled = reduced;
    toggle.setAttribute("aria-pressed", String(paused));
    toggle.setAttribute("aria-label", reduced ? "系统已开启减少动态效果" : paused ? "恢复背景动效" : "暂停背景动效");
    toggle.title = toggle.getAttribute("aria-label");
    if (paused || reduced) {
      revealAll();
      document.querySelectorAll(".interaction-ripple").forEach((element) => element.remove());
      document.querySelectorAll(".tap-active").forEach((element) => element.classList.remove("tap-active"));
    }
    if (persist) try { localStorage.setItem("hg-motion", paused ? "paused" : "running"); } catch { /* private mode */ }
    if (paused || reduced) {
      if (frameRequest) cancelAnimationFrame(frameRequest);
      frameRequest = 0;
      updateMarks(0);
      renderScene(0, false);
    } else schedule();
  }

  toggle.addEventListener("click", () => { paused = !paused; syncControl(true); });
  window.addEventListener("resize", resize, { passive: true });
  document.addEventListener("visibilitychange", () => { visible = document.visibilityState === "visible"; if (visible) schedule(); });
  reducedQuery.addEventListener?.("change", () => syncControl(false));
  new MutationObserver(() => { if (paused || reducedQuery.matches) renderScene(0, false); }).observe(root, { attributes: true, attributeFilter: ["data-theme"] });
  resize();
  updateMarks(0);
  syncControl(false);
})();
