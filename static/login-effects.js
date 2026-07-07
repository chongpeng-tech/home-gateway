"use strict";

// Original QILIO Canvas scene informed by the lifecycle and visual principles
// documented in third_party/login-effects. No third-party runtime is shipped.
(() => {
  const login = document.getElementById("login");
  const canvas = document.getElementById("matrixCanvas");
  if (!login || !canvas) return;
  const context = canvas.getContext("2d", { alpha: true });
  if (!context) return;

  const reducedQuery = window.matchMedia("(prefers-reduced-motion: reduce)");
  const saveData = Boolean(navigator.connection?.saveData);
  const lowPower = saveData || (navigator.hardwareConcurrency && navigator.hardwareConcurrency <= 4);
  const targetFps = lowPower ? 15 : 24;
  const frameInterval = 1000 / targetFps;
  const glyphs = Array.from("01ABCDEF<>[]{}:/\\|+*#@$%アイウエオカキクケコサシスセソルート網路数据流");
  const routeLabels = ["CN → DIRECT", "GLOBAL → PROXY", "LAN → PRIVATE", "DNS → FILTERED"];
  const rateElement = document.getElementById("matrixRate");
  const packetElement = document.getElementById("matrixPackets");
  const routeElement = document.getElementById("matrixRoute");

  let width = 1;
  let height = 1;
  let scale = 1;
  let fontSize = 16;
  let columns = [];
  let routes = [];
  let frameRequest = 0;
  let lastFrame = 0;
  let lastStats = 0;
  let packetCount = 0x03a9;
  let visible = document.visibilityState === "visible";
  let seed = 0x51a7e11;
  const pointer = { x: -1000, y: -1000, active: false };

  function random() {
    seed = (seed * 1664525 + 1013904223) >>> 0;
    return seed / 4294967296;
  }

  function makeColumn(index) {
    return {
      x: index * fontSize + fontSize * 0.5,
      y: (random() * 1.8 - 0.8) * height,
      speed: 0.42 + random() * 1.02,
      alpha: 0.32 + random() * 0.58,
      tick: Math.floor(random() * glyphs.length),
      change: 2 + Math.floor(random() * 5),
    };
  }

  function makeRoute(index) {
    return {
      y: height * (0.17 + index * 0.155),
      bend: (random() - 0.5) * height * 0.16,
      phase: random(),
      speed: 0.000045 + random() * 0.000035,
      color: index % 3 === 1 ? "88,166,255" : index % 3 === 2 ? "163,113,247" : "86,211,100",
    };
  }

  function resize() {
    width = Math.max(1, window.innerWidth);
    height = Math.max(1, window.innerHeight);
    scale = Math.min(window.devicePixelRatio || 1, 1.25);
    fontSize = width < 621 ? 15 : width < 981 ? 17 : 16;
    canvas.width = Math.round(width * scale);
    canvas.height = Math.round(height * scale);
    canvas.style.width = `${width}px`;
    canvas.style.height = `${height}px`;
    context.setTransform(scale, 0, 0, scale, 0, 0);
    const count = Math.max(24, Math.min(lowPower ? 58 : 92, Math.ceil(width / fontSize)));
    columns = Array.from({ length: count }, (_, index) => makeColumn(index));
    routes = Array.from({ length: width < 621 ? 3 : 5 }, (_, index) => makeRoute(index));
    canvas.dataset.matrixColumns = String(count);
    canvas.dataset.matrixFps = String(targetFps);
    if (reducedQuery.matches) drawStatic();
  }

  function cubic(a, b, c, d, t) {
    const mt = 1 - t;
    return mt * mt * mt * a + 3 * mt * mt * t * b + 3 * mt * t * t * c + t * t * t * d;
  }

  function drawRoutes(time) {
    const endX = width * (width < 981 ? 0.9 : 0.72);
    for (let index = 0; index < routes.length; index += 1) {
      const route = routes[index];
      const startX = -24;
      const startY = route.y;
      const cp1x = width * 0.2;
      const cp1y = route.y + route.bend;
      const cp2x = width * 0.48;
      const cp2y = route.y - route.bend * 0.7;
      context.beginPath();
      context.moveTo(startX, startY);
      context.bezierCurveTo(cp1x, cp1y, cp2x, cp2y, endX, route.y + route.bend * 0.18);
      context.strokeStyle = `rgba(${route.color},.12)`;
      context.lineWidth = 0.7;
      context.stroke();

      const progress = (time * route.speed + route.phase) % 1;
      const x = cubic(startX, cp1x, cp2x, endX, progress);
      const y = cubic(startY, cp1y, cp2y, route.y + route.bend * 0.18, progress);
      context.beginPath();
      context.arc(x, y, index % 2 ? 1.5 : 2, 0, Math.PI * 2);
      context.fillStyle = `rgba(${route.color},.92)`;
      context.shadowColor = `rgba(${route.color},.9)`;
      context.shadowBlur = 10;
      context.fill();
      context.shadowBlur = 0;
    }
  }

  function drawPointerField() {
    if (!pointer.active) return;
    const glow = context.createRadialGradient(pointer.x, pointer.y, 0, pointer.x, pointer.y, 190);
    glow.addColorStop(0, "rgba(86,211,100,.075)");
    glow.addColorStop(1, "rgba(86,211,100,0)");
    context.fillStyle = glow;
    context.fillRect(pointer.x - 190, pointer.y - 190, 380, 380);
  }

  function drawColumns(delta) {
    context.font = `500 ${fontSize}px "Mona Sans Mono",ui-monospace,monospace`;
    context.textAlign = "center";
    context.textBaseline = "middle";
    for (const column of columns) {
      column.y += column.speed * Math.max(0.5, delta / 16) * 2.15;
      column.tick += 1;
      if (column.y > height + fontSize * 2) {
        column.y = -fontSize * (4 + random() * 18);
        column.speed = 0.42 + random() * 1.02;
        column.alpha = 0.32 + random() * 0.58;
      }
      const character = glyphs[(column.tick + Math.floor(random() * column.change)) % glyphs.length];
      context.fillStyle = `rgba(112,255,159,${column.alpha.toFixed(2)})`;
      context.shadowColor = "rgba(63,255,128,.72)";
      context.shadowBlur = column.tick % 5 === 0 ? 9 : 3;
      context.fillText(character, column.x, column.y);
      if (column.tick % column.change === 0) {
        context.fillStyle = "rgba(231,255,239,.92)";
        context.shadowBlur = 12;
        context.fillText(glyphs[Math.floor(random() * glyphs.length)], column.x, column.y - fontSize);
      }
    }
    context.shadowBlur = 0;
  }

  function updateStats(time) {
    if (time - lastStats < 420) return;
    lastStats = time;
    packetCount += Math.max(7, Math.floor(columns.length * (0.2 + random() * 0.17)));
    const rate = 22.4 + Math.sin(time * 0.0013) * 5.8 + random() * 1.8;
    if (rateElement) rateElement.textContent = `${Math.max(1, rate).toFixed(1)} MB/s`;
    if (packetElement) packetElement.textContent = `0x${packetCount.toString(16).toUpperCase().padStart(4, "0")} packets routed`;
    if (routeElement) routeElement.textContent = routeLabels[Math.floor(time / 2100) % routeLabels.length];
    canvas.dataset.matrixFrame = String(packetCount);
  }

  function drawStatic() {
    context.clearRect(0, 0, width, height);
    context.fillStyle = "rgba(3,7,5,.78)";
    context.fillRect(0, 0, width, height);
    context.font = `500 ${fontSize}px "Mona Sans Mono",ui-monospace,monospace`;
    context.textAlign = "center";
    for (const column of columns) {
      for (let trail = 0; trail < 7; trail += 1) {
        const y = column.y - trail * fontSize;
        context.fillStyle = `rgba(112,255,159,${Math.max(0.03, (0.28 - trail * 0.035)).toFixed(2)})`;
        context.fillText(glyphs[(column.tick + trail) % glyphs.length], column.x, y);
      }
    }
    drawRoutes(0);
    canvas.dataset.matrixState = "reduced";
  }

  function shouldRun() {
    return visible && !login.classList.contains("hidden") && !reducedQuery.matches;
  }

  function schedule() {
    if (!frameRequest && shouldRun()) frameRequest = requestAnimationFrame(draw);
  }

  function draw(time) {
    frameRequest = 0;
    if (!shouldRun()) return;
    const delta = Math.min(48, time - lastFrame || frameInterval);
    if (time - lastFrame >= frameInterval) {
      context.fillStyle = lowPower ? "rgba(3,7,5,.19)" : "rgba(3,7,5,.145)";
      context.fillRect(0, 0, width, height);
      drawRoutes(time);
      drawColumns(delta);
      drawPointerField();
      updateStats(time);
      lastFrame = time;
    }
    canvas.dataset.matrixState = "running";
    schedule();
  }

  function syncState() {
    if (reducedQuery.matches) {
      if (frameRequest) cancelAnimationFrame(frameRequest);
      frameRequest = 0;
      drawStatic();
      return;
    }
    canvas.dataset.matrixState = login.classList.contains("hidden") ? "hidden" : "running";
    schedule();
  }

  window.addEventListener("pointermove", (event) => {
    if (login.classList.contains("hidden")) return;
    pointer.x = event.clientX;
    pointer.y = event.clientY;
    pointer.active = true;
  }, { passive: true });
  window.addEventListener("pointerout", () => { pointer.active = false; }, { passive: true });
  window.addEventListener("resize", resize, { passive: true });
  document.addEventListener("visibilitychange", () => {
    visible = document.visibilityState === "visible";
    syncState();
  });
  new MutationObserver(syncState).observe(login, { attributes: true, attributeFilter: ["class"] });
  reducedQuery.addEventListener?.("change", syncState);

  resize();
  syncState();
})();
