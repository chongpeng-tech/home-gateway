"use strict";

const $ = (id) => document.getElementById(id);
const PAGE_META = {
  dashboard: ["网络总览", "先确认可用性，再查看每一条流量路径。", "overview"],
  network: ["家庭网络", "管理专属 Wi-Fi、设备、DNS 防护与远程访问。", "network"],
  nodes: ["机场节点", "测试线路延迟，并切换当前节点。", "nodes"],
  node: ["代理设置", "管理线路凭据与传输安全。", "proxy"],
  rules: ["分流策略", "管理国内直连与国际代理规则。", "routing"],
  system: ["系统与安全", "管理网关设置、日志与控制台凭据。", "settings"],
};
const PROTOCOL_LABELS = {
  socks: "SOCKS5", http: "HTTP", shadowsocks: "Shadowsocks", vless: "VLESS",
  vmess: "VMess", trojan: "Trojan", hysteria2: "Hysteria 2", anytls: "AnyTLS",
};
const REDACTED_SECRET = "__REDACTED__";
const PROXY_SECRET_FIELDS = {
  uuid: { id: "proxyUuid", label: "UUID", placeholder: "xxxxxxxx-xxxx-xxxx-xxxx-xxxxxxxxxxxx" },
  username: { id: "proxyUsername", label: "节点用户名", placeholder: "" },
  password: { id: "proxyPassword", label: "节点密码", placeholder: "" },
  server_name: { id: "proxySni", label: "服务器名称（SNI）", placeholder: "通常与服务器域名相同" },
};

let csrf = "";
let config = null;
let catalog = { direct_domains: [], proxy_domains: [], direct_groups: [], proxy_groups: [] };
let nodeData = null;
let networkData = null;
let networkLoading = false;
let toastTimer;
let dirty = false;
let activeRequest = 0;
let loadSequence = 0;
let sessionGeneration = 0;
let nodeRequestSequence = 0;
let networkRequestSequence = 0;
let originalProxyIdentity = null;
let redactedProxySecrets = new Set();

function toast(message, error = false) {
  $("toastMessage").textContent = message;
  $("toast").classList.add("show");
  $("toast").classList.toggle("error", error);
  clearTimeout(toastTimer);
  toastTimer = setTimeout(hideToast, error ? 6000 : 3800);
}

function hideToast() {
  $("toast").classList.remove("show", "error");
}

function setBusy(visible, message = "正在处理…") {
  activeRequest += visible ? 1 : -1;
  activeRequest = Math.max(0, activeRequest);
  $("busyMessage").textContent = message;
  $("busy").classList.toggle("hidden", activeRequest === 0);
  document.querySelectorAll("[data-apply], #saveNode, #saveRules, #saveSystem, #refreshNodes, #testNodes, #importSubscription, .node-card").forEach((button) => {
    button.disabled = activeRequest > 0;
  });
}

async function api(path, options = {}, timeout = 20000) {
  const requestGeneration = sessionGeneration;
  const controller = new AbortController();
  const timer = setTimeout(() => controller.abort(), timeout);
  const headers = { ...(options.headers || {}) };
  if (options.body !== undefined) headers["Content-Type"] = "application/json";
  if (options.method && options.method !== "GET") headers["X-CSRF-Token"] = csrf;
  try {
    const response = await fetch(path, {
      credentials: "same-origin", cache: "no-store", ...options, headers, signal: controller.signal,
    });
    let data;
    try {
      data = await response.json();
    } catch {
      data = { ok: false, message: `服务器返回无法解析的响应（${response.status}）` };
    }
    if (response.status === 401 && path !== "/api/login" && requestGeneration === sessionGeneration) showLogin();
    if (!response.ok) throw new Error(data.message || `操作失败（${response.status}）`);
    return data;
  } catch (error) {
    if (error.name === "AbortError") throw new Error("请求超时，请检查服务器连接");
    throw error;
  } finally {
    clearTimeout(timer);
  }
}

function resetRevealControls() {
  document.querySelectorAll("[data-reveal], #loginPasswordToggle").forEach((button) => {
    const target = button.dataset.reveal ? $(button.dataset.reveal) : $("loginPassword");
    if (target) target.type = "password";
    button.textContent = "显示";
    button.setAttribute("aria-pressed", "false");
    button.setAttribute("aria-label", button.dataset.showLabel || "显示密码");
  });
}

function resetProxySecretState() {
  originalProxyIdentity = null;
  redactedProxySecrets = new Set();
  for (const field of Object.values(PROXY_SECRET_FIELDS)) {
    const input = $(field.id);
    input.value = "";
    input.placeholder = field.placeholder;
    input.removeAttribute("data-secret-redacted");
    input.removeAttribute("aria-invalid");
  }
}

function clearSensitiveState() {
  sessionGeneration += 1;
  loadSequence += 1;
  nodeRequestSequence += 1;
  networkRequestSequence += 1;
  csrf = "";
  config = null;
  catalog = { direct_domains: [], proxy_domains: [], direct_groups: [], proxy_groups: [] };
  nodeData = null;
  networkData = null;
  networkLoading = false;
  dirty = false;
  activeRequest = 0;

  document.querySelectorAll("#node input, #node textarea, #rules input, #rules textarea, #system input").forEach((input) => {
    if (["checkbox", "radio"].includes(input.type)) input.checked = false;
    else input.value = "";
    input.removeAttribute("aria-invalid");
  });
  document.querySelectorAll("#node select, #system select").forEach((select) => { select.selectedIndex = 0; });
  for (const id of ["loginPassword", "subscriptionUrl", "currentPassword", "newPassword", "nodeSearch"]) $(id).value = "";
  resetProxySecretState();
  resetRevealControls();

  $("nodeGrid").replaceChildren();
  $("nodeGrid").setAttribute("aria-busy", "false");
  $("nodeGroupSelect").replaceChildren();
  $("deviceTableBody").replaceChildren();
  $("topBlockedList").replaceChildren();
  $("directGroups").replaceChildren();
  $("proxyGroups").replaceChildren();
  $("nodeEmpty").classList.add("hidden");
  $("activeNodeName").textContent = "登录后读取节点";
  $("activeNodeHint").textContent = "节点信息已从此页面清除";
  $("nodeTotal").textContent = "—";
  $("nodeTestSummary").textContent = "尚未测速";
  $("nodeState").textContent = "未读取";
  $("nodeHint").textContent = "登录后显示";
  $("globalHealth").textContent = "登录后读取";
  $("globalHealthDot").className = "control-indicator";
  $("globalMode").textContent = "登录后读取";
  $("globalNode").textContent = "登录后读取";
  $("routeSourceState").textContent = "家庭设备";
  $("routeProxyName").textContent = "等待节点";
  $("routeSpine").className = "route-spine is-loading";
  $("remoteAddress").textContent = "登录后读取远程地址";
  $("copyRemoteAddress").disabled = true;
  $("tailscaleName").textContent = "—";
  $("tailscaleRoute").textContent = "—";
  $("tailscaleExpiry").textContent = "—";
  $("tailscaleNotice").textContent = "";
  $("tailscaleNotice").classList.add("hidden");
  $("adguardPercent").textContent = "—";
  $("dnsQueries").textContent = "—";
  $("dnsBlocked").textContent = "—";
  $("dnsLatency").textContent = "—";
  $("blockedCount").textContent = "—";
  $("blockedRatio").textContent = "登录后读取";
  $("wifiSsid").textContent = "—";
  $("wifiBand").textContent = "—";
  $("wifiClients").textContent = "—";
  $("wifiSubnet").textContent = "—";
  $("wifiMessage").textContent = "连接这个 Wi-Fi 的设备会自动使用国内直连、国际智能分流，无需单独设置代理。";
  $("wifiModeLabel").textContent = "读取中";
  $("wifiModeHint").textContent = "正在确认当前流量路径";
  $("toggleWifiMode").textContent = "切换模式";
  $("toggleWifiMode").disabled = true;
  $("restartWifi").disabled = true;
  $("downloadRate").textContent = "—";
  $("uploadRate").textContent = "—";
  $("onlineDeviceCount").textContent = "0";
  $("directCount").textContent = "0 条";
  $("proxyCount").textContent = "0 条";
  $("logs").textContent = "点击“刷新日志”读取最近 120 行";
  $("subscriptionStatus").textContent = "";
  $("subscriptionStatus").className = "";
  $("loginError").textContent = "";
  $("passwordStrength").textContent = "至少 12 位；推荐使用密码管理器生成唯一密码";
  $("networkFreshness").className = "freshness";
  $("networkFreshness").textContent = "登录后读取实时数据";
  $("busy").classList.add("hidden");
  hideToast();
}

function showLogin() {
  if ($("mobileNavDialog").open) $("mobileNavDialog").close();
  $("app").classList.add("hidden");
  $("login").classList.remove("hidden");
  clearSensitiveState();
  setTimeout(() => $("loginPassword").focus(), 50);
}

function showApp() {
  $("login").classList.add("hidden");
  $("app").classList.remove("hidden");
}

function startAuthenticatedSession(token) {
  sessionGeneration += 1;
  csrf = token;
  showApp();
  return sessionGeneration;
}

function isCurrentSession(generation) {
  return generation === sessionGeneration && Boolean(csrf) && !$("app").classList.contains("hidden");
}

async function bootstrap() {
  applySavedTheme();
  updateClock();
  try {
    const session = await api("/api/session");
    const generation = startAuthenticatedSession(session.csrf);
    await loadAll(generation);
    if (!isCurrentSession(generation)) return;
    const requested = location.hash.replace("#", "");
    navigate(PAGE_META[requested] ? requested : "dashboard", false);
  } catch {
    showLogin();
  }
}

async function loadAll(generation = sessionGeneration) {
  if (!isCurrentSession(generation)) return;
  const sequence = ++loadSequence;
  const [cfg, status, catalogResponse] = await Promise.all([
    api("/api/config"), api("/api/status"), api("/api/catalog"),
  ]);
  if (sequence !== loadSequence || !isCurrentSession(generation)) return;
  config = cfg.config;
  catalog = catalogResponse.catalog;
  fillForm();
  renderStatus(status.status);
  renderCatalog();
  dirty = false;
  loadNodes(nodeData?.selected_group?.name || null, false, generation).catch(() => {});
  loadNetwork(false, generation).catch(() => {});
}

function compactNumber(value) {
  return new Intl.NumberFormat("zh-CN", { notation: "compact", maximumFractionDigits: 1 }).format(Number(value) || 0);
}

function formatBytes(value, rate = false) {
  let size = Math.max(0, Number(value) || 0);
  const units = ["B", "KB", "MB", "GB", "TB"];
  let index = 0;
  while (size >= 1024 && index < units.length - 1) { size /= 1024; index += 1; }
  const digits = size >= 100 || index === 0 ? 0 : size >= 10 ? 1 : 2;
  return `${size.toFixed(digits)} ${units[index]}${rate ? "/s" : ""}`;
}

function formatTime(epoch) {
  if (!epoch) return "尚无记录";
  const date = new Date(epoch * 1000);
  const seconds = Math.max(0, Math.round(Date.now() / 1000 - epoch));
  if (seconds < 60) return "刚刚";
  if (seconds < 3600) return `${Math.floor(seconds / 60)} 分钟前`;
  if (seconds < 86400) return `${Math.floor(seconds / 3600)} 小时前`;
  return new Intl.DateTimeFormat("zh-CN", { month: "numeric", day: "numeric", hour: "2-digit", minute: "2-digit" }).format(date);
}

function setIntegrationState(id, ready, readyText, failedText) {
  const element = $(id);
  element.className = `state-dot ${ready ? "ready" : "failed"}`;
  element.replaceChildren(document.createElement("i"), document.createTextNode(ready ? readyText : failedText));
}

function renderTailscale(data) {
  const ready = Boolean(data?.online && data?.ip);
  setIntegrationState("tailscaleState", ready, "已连接", "未连接");
  $("remoteAddress").textContent = data?.remote_url || "Tailscale 暂无可用地址";
  $("copyRemoteAddress").disabled = !data?.remote_url;
  $("tailscaleName").textContent = data?.dns_name || "—";
  $("tailscaleRoute").textContent = data?.lan_route || "—";
  const expiry = data?.key_expiry ? new Date(data.key_expiry * 1000) : null;
  $("tailscaleExpiry").textContent = expiry
    ? new Intl.DateTimeFormat("zh-CN", { year: "numeric", month: "short", day: "numeric" }).format(expiry)
    : ready && !data?.key_expired ? "长期有效" : "—";
  const notice = $("tailscaleNotice");
  const notices = [];
  if (data?.key_expired) {
    notices.push("Tailscale 密钥已经过期：远程连接会停止，请立即在控制台重新认证并关闭这台服务器的密钥过期。");
  } else if (data?.key_expires_soon) {
    notices.push("Tailscale 密钥将在 7 天内过期，请尽快在控制台关闭这台服务器的密钥过期，避免外出时突然失联。");
  }
  if (!data?.route_approved) {
    notices.push("远程打开 8088 不受影响；若还要访问 NAS 等局域网设备，请在 Tailscale 控制台批准家庭子网。");
  }
  if (notices.length) {
    notice.classList.remove("hidden");
    notice.textContent = notices.join(" ");
  } else {
    notice.classList.add("hidden");
  }
}

function renderAdguard(data) {
  const ready = Boolean(data?.installed && data?.running);
  setIntegrationState("adguardState", ready, "防护中", "未运行");
  const percent = Math.max(0, Math.min(100, Number(data?.blocked_percent) || 0));
  $("adguardPercent").textContent = ready ? `${percent.toFixed(1)}%` : "—";
  $("adguardMeter").style.width = `${percent}%`;
  $("dnsQueries").textContent = compactNumber(data?.queries);
  $("dnsBlocked").textContent = compactNumber(data?.blocked);
  $("dnsLatency").textContent = ready ? `${Number(data?.avg_processing_ms || 0).toFixed(1)} ms` : "—";
  $("blockedCount").textContent = ready ? compactNumber(data?.blocked) : "—";
  $("blockedRatio").textContent = ready ? `${percent.toFixed(1)}% 的 DNS 请求` : "等待 AdGuard";
  const list = $("topBlockedList");
  list.replaceChildren();
  const entries = data?.top_blocked || [];
  if (!entries.length) {
    const item = document.createElement("li");
    item.className = "muted-row";
    item.textContent = ready ? "暂时没有拦截记录" : "AdGuard Home 尚未就绪";
    list.appendChild(item);
    return;
  }
  entries.slice(0, 4).forEach((entry) => {
    const item = document.createElement("li");
    const name = document.createElement("span");
    const count = document.createElement("b");
    name.textContent = entry.name;
    count.textContent = compactNumber(entry.count);
    item.append(name, count);
    list.appendChild(item);
  });
}

function renderDevices(traffic) {
  $("downloadRate").textContent = formatBytes(traffic?.rx_rate, true);
  $("uploadRate").textContent = formatBytes(traffic?.tx_rate, true);
  $("onlineDeviceCount").textContent = String(traffic?.online_count || 0);
  const body = $("deviceTableBody");
  body.replaceChildren();
  const devices = traffic?.devices || [];
  if (!traffic?.available || !devices.length) {
    const row = document.createElement("tr");
    const cell = document.createElement("td");
    cell.colSpan = 4;
    cell.className = "table-empty";
    cell.textContent = traffic?.available ? "尚未发现经过软路由的家庭设备" : (traffic?.message || "流量采集服务尚未就绪");
    row.appendChild(cell); body.appendChild(row);
    return;
  }
  devices.forEach((device) => {
    const row = document.createElement("tr");
    const identity = document.createElement("td");
    const ip = document.createElement("b");
    const mac = document.createElement("small");
    ip.textContent = device.ip;
    mac.textContent = device.mac || "MAC 地址尚未解析";
    identity.append(ip, mac);
    const state = document.createElement("td");
    const badge = document.createElement("span");
    badge.className = `device-state ${device.online ? "online" : "away"}`;
    badge.textContent = device.online ? "在线" : formatTime(device.last_seen);
    state.appendChild(badge);
    const speed = document.createElement("td");
    speed.className = "traffic-pair";
    speed.textContent = `↓ ${formatBytes(device.rx_rate, true)}  ↑ ${formatBytes(device.tx_rate, true)}`;
    const total = document.createElement("td");
    total.className = "traffic-pair";
    total.textContent = `↓ ${formatBytes(device.rx_bytes)}  ↑ ${formatBytes(device.tx_bytes)}`;
    row.append(identity, state, speed, total);
    body.appendChild(row);
  });
}

function renderWifi(data) {
  const ready = Boolean(data?.available && data?.active);
  setIntegrationState("wifiState", ready, "运行中", data?.available ? "未运行" : "未就绪");
  $("wifiSsid").textContent = data?.ssid || "—";
  $("wifiBand").textContent = data?.band
    ? `${data.band}${data.channel ? ` · CH ${data.channel}` : ""}`
    : "—";
  $("wifiClients").textContent = data?.available ? `${Number(data.clients) || 0} 台` : "—";
  $("wifiSubnet").textContent = data?.subnet || "—";
  $("wifiMessage").textContent = data?.message || "热点状态暂时不可用";
  const mode = data?.mode;
  const direct = mode === "direct";
  $("wifiModeLabel").textContent = direct ? "手动代理" : mode === "smart" ? "智能分流" : "状态未知";
  $("wifiModeHint").textContent = direct
    ? "热点直连上网；可以在 iPad 开启小火箭"
    : "国内直连、国际自动代理；设备无需额外设置";
  $("toggleWifiMode").textContent = direct ? "开启智能分流" : "切换到手动代理";
  $("toggleWifiMode").disabled = !ready || !["smart", "direct"].includes(mode);
  $("restartWifi").disabled = !data?.available;
  $("globalMode").textContent = direct ? "手动代理" : mode === "smart" ? "智能分流" : "状态未知";
  $("routeSourceState").textContent = data?.ssid || "家庭设备";
  $("routeSpine").classList.toggle("is-direct-mode", direct);
}

function renderNetwork(data) {
  networkData = data;
  renderTailscale(data.tailscale);
  renderAdguard(data.adguard);
  renderWifi(data.wifi);
  renderDevices(data.traffic);
  const fresh = $("networkFreshness");
  fresh.className = "freshness ready";
  fresh.replaceChildren(document.createElement("i"), document.createTextNode(`刚刚更新 · ${data.traffic?.interface || "家庭网络"}`));
}

async function loadNetwork(showError = true, generation = sessionGeneration) {
  if (!isCurrentSession(generation)) return;
  if (networkLoading) return;
  const request = ++networkRequestSequence;
  networkLoading = true;
  try {
    const data = await api("/api/network", {}, 15000);
    if (request !== networkRequestSequence || !isCurrentSession(generation)) return;
    renderNetwork(data);
  } catch (error) {
    if (request !== networkRequestSequence || !isCurrentSession(generation)) return;
    $("networkFreshness").className = "freshness failed";
    $("networkFreshness").textContent = "实时数据暂时不可用";
    if (showError) toast(error.message, true);
  } finally {
    if (request === networkRequestSequence) networkLoading = false;
  }
}

function renderStatus(status) {
  const active = Boolean(status.active);
  $("serviceState").textContent = active ? "运行中" : "未运行";
  $("serviceHint").textContent = status.installed ? status.version : "尚未安装 sing-box";
  $("forwardState").textContent = status.ip_forward ? "已开启" : "未开启";
  $("nodeState").textContent = config?.proxy?.name || config?.proxy?.server || "未配置";
  $("nodeHint").textContent = PROTOCOL_LABELS[config?.proxy?.type] || "尚未选择协议";
  const total = (config?.routing?.direct_domains?.length || 0) + (config?.routing?.proxy_domains?.length || 0);
  $("ruleCoverage").textContent = `${total} 条`;
  $("heroStatus").className = `status-pill ${active && status.ip_forward ? "online" : "offline"}`;
  const dot = document.createElement("i");
  dot.setAttribute("aria-hidden", "true");
  const healthy = active && status.ip_forward;
  $("heroStatus").replaceChildren(dot, document.createTextNode(healthy ? "网关运行正常" : "有服务需要处理"));
  $("heroHeadline").textContent = healthy ? "网络可用，流量路径清晰。" : "有服务需要处理。";
  $("globalHealth").textContent = healthy ? "网络可用" : "需要处理";
  $("globalHealthDot").className = `control-indicator ${healthy ? "is-online" : "is-offline"}`;
  $("routeSpine").classList.toggle("is-healthy", healthy);
  $("routeSpine").classList.toggle("is-unhealthy", !healthy);
  $("routeSpine").classList.remove("is-loading");
  const period = $("heroGreeting").textContent.replace(/[。！]$/, "");
  $("pageGreeting").textContent = `${period}，${healthy ? "网关状态正常。" : "有服务需要处理。"}`;
}

function renderCatalog() {
  const directCount = catalog.direct_domains.length;
  const proxyCount = catalog.proxy_domains.length;
  $("directCatalogCount").textContent = `${directCount} 条`;
  $("proxyCatalogCount").textContent = `${proxyCount} 条`;
  $("catalogTotal").textContent = `${directCount + proxyCount}`;
  renderGroups("directGroups", catalog.direct_groups);
  renderGroups("proxyGroups", catalog.proxy_groups);
}

function renderGroups(targetId, groups) {
  const target = $(targetId);
  target.replaceChildren();
  for (const group of groups) {
    const chip = document.createElement("span");
    chip.title = group[1];
    chip.textContent = group[0];
    target.appendChild(chip);
  }
}

function delayClass(delay) {
  if (!Number.isInteger(delay)) return "timeout";
  if (delay <= 250) return "good";
  if (delay <= 650) return "fair";
  return "slow";
}

function effectiveNodeName(data) {
  if (!data) return "ShellCrash 本机上游";
  return data.selected_group.active ? data.selected_group.now : data.primary.now;
}

function renderNodeUnavailable(message) {
  nodeData = null;
  $("nodeApiState").className = "status-pill offline";
  $("nodeApiState").replaceChildren(document.createElement("i"), document.createTextNode("不可用"));
  $("activeNodeName").textContent = "无法读取机场节点";
  $("activeNodeHint").textContent = message || "请确认 ShellCrash 正在运行";
  $("nodeGrid").replaceChildren();
  $("nodeEmpty").classList.remove("hidden");
  $("nodeEmpty").querySelector("h3").textContent = "ShellCrash 暂不可用";
  $("nodeEmpty").querySelector("p").textContent = message || "请稍后刷新节点列表。";
  $("nodeTotal").textContent = "—";
  $("globalNode").textContent = "线路不可用";
  $("routeProxyName").textContent = "线路不可用";
  $("routeSpine").classList.add("has-route-warning");
}

function renderNodeCards() {
  const grid = $("nodeGrid");
  grid.replaceChildren();
  if (!nodeData) return;
  const query = $("nodeSearch").value.trim().toLocaleLowerCase();
  const nodes = nodeData.nodes
    .filter((node) => !query || node.name.toLocaleLowerCase().includes(query) || node.type.toLocaleLowerCase().includes(query))
    .sort((left, right) => Number(right.selected) - Number(left.selected) || (left.delay ?? 99_999) - (right.delay ?? 99_999));
  for (const node of nodes) {
    const card = document.createElement("button");
    card.type = "button";
    card.className = `node-card${node.selected ? " selected" : ""}${node.alive ? " alive" : ""}`;
    card.setAttribute("aria-label", `${node.name}，${node.delay ? `${node.delay} 毫秒` : "尚未测速"}${node.selected ? "，当前选择" : "，点击切换"}`);
    card.addEventListener("click", () => switchNode(node.name));
    const main = document.createElement("span");
    main.className = "node-card-main";
    const title = document.createElement("span");
    title.className = "node-card-title";
    title.textContent = node.name;
    title.title = node.name;
    const meta = document.createElement("span");
    meta.className = "node-card-meta";
    const live = document.createElement("i");
    live.setAttribute("aria-hidden", "true");
    meta.append(live, document.createTextNode(node.selected ? "当前选择" : node.type));
    main.append(title, meta);
    const delay = document.createElement("span");
    delay.className = `node-delay ${delayClass(node.delay)}`;
    delay.textContent = Number.isInteger(node.delay) ? `${node.delay} ms` : "待测速";
    const mark = document.createElement("span");
    mark.className = "node-selected-mark";
    mark.setAttribute("aria-hidden", "true");
    card.append(main, delay, mark);
    grid.appendChild(card);
  }
  $("nodeEmpty").classList.toggle("hidden", nodes.length > 0);
  if (!nodes.length) {
    $("nodeEmpty").querySelector("h3").textContent = "没有找到节点";
    $("nodeEmpty").querySelector("p").textContent = "请更换策略组或清除搜索条件。";
  }
}

function renderNodes(data) {
  nodeData = data;
  const selectedGroup = data.selected_group;
  $("nodeApiState").className = "status-pill online";
  $("nodeApiState").replaceChildren(document.createElement("i"), document.createTextNode("已连接"));
  $("activeNodeName").textContent = effectiveNodeName(data) || "尚未选择";
  $("activeNodeHint").textContent = selectedGroup.active
    ? `${selectedGroup.name} 已接管主策略组 · 切换立即生效`
    : `主策略组当前使用 ${data.primary.now} · 点击节点后自动切换`;
  $("nodeTotal").textContent = `${selectedGroup.count}`;
  const measured = data.nodes.filter((node) => Number.isInteger(node.delay)).length;
  $("nodeTestSummary").textContent = measured ? `${measured} 个历史延迟` : "尚未测速";
  const select = $("nodeGroupSelect");
  const options = data.groups.map((group) => {
    const option = document.createElement("option");
    option.value = group.name;
    option.textContent = `${group.name} · ${group.count}`;
    option.selected = group.name === selectedGroup.name;
    return option;
  });
  select.replaceChildren(...options);
  $("nodeState").textContent = effectiveNodeName(data) || "未选择";
  $("nodeHint").textContent = selectedGroup.active ? selectedGroup.name : `策略：${data.primary.now}`;
  $("globalNode").textContent = effectiveNodeName(data) || "未选择";
  $("routeProxyName").textContent = effectiveNodeName(data) || "等待选择";
  $("routeSpine").classList.remove("has-route-warning");
  renderNodeCards();
}

async function loadNodes(group = null, notify = true, generation = sessionGeneration) {
  if (!isCurrentSession(generation)) return;
  const request = ++nodeRequestSequence;
  $("nodeGrid").setAttribute("aria-busy", "true");
  try {
    const suffix = group ? `?group=${encodeURIComponent(group)}` : "";
    const data = await api(`/api/nodes${suffix}`, {}, 12000);
    if (request !== nodeRequestSequence || !isCurrentSession(generation)) return;
    renderNodes(data);
    if (notify) toast(`已读取 ${data.selected_group.count} 个节点`);
  } catch (error) {
    if (request !== nodeRequestSequence || !isCurrentSession(generation)) return;
    renderNodeUnavailable(error.message);
    if (notify) toast(error.message, true);
    throw error;
  } finally {
    if (request === nodeRequestSequence && isCurrentSession(generation)) $("nodeGrid").setAttribute("aria-busy", "false");
  }
}

async function testAllNodes() {
  if (!nodeData) return loadNodes();
  const generation = sessionGeneration;
  const group = nodeData.selected_group.name;
  setBusy(true, `正在测试 ${nodeData.selected_group.count} 个节点，约需 5 秒…`);
  try {
    const result = await api("/api/nodes/test", { method: "POST", body: JSON.stringify({ group }) }, 20000);
    if (!isCurrentSession(generation)) return;
    nodeRequestSequence += 1;
    $("nodeGrid").setAttribute("aria-busy", "false");
    nodeData.nodes = nodeData.nodes.map((node) => ({ ...node, delay: result.delays[node.name] ?? null, alive: Object.hasOwn(result.delays, node.name) }));
    $("nodeTestSummary").textContent = `${result.tested}/${result.total} 个节点响应`;
    renderNodeCards();
    toast(`测速完成：${result.tested} 个节点可用`);
  } catch (error) { toast(error.message, true); }
  finally { setBusy(false); }
}

async function switchNode(name) {
  if (!nodeData) return;
  const generation = sessionGeneration;
  const group = nodeData.selected_group.name;
  if (nodeData.selected_group.active && nodeData.selected_group.now === name) {
    toast(`${name} 已经是当前线路`);
    return;
  }
  setBusy(true, `正在切换到 ${name}…`);
  try {
    const data = await api("/api/nodes/select", {
      method: "POST", body: JSON.stringify({ group, node: name, activate: true }),
    }, 15000);
    if (!isCurrentSession(generation)) return;
    nodeRequestSequence += 1;
    $("nodeGrid").setAttribute("aria-busy", "false");
    renderNodes(data);
    toast(data.message || `已切换到 ${name}`);
  } catch (error) { toast(error.message, true); }
  finally { setBusy(false); }
}

async function importSubscription(event) {
  event.preventDefault();
  const generation = sessionGeneration;
  const input = $("subscriptionUrl");
  const value = input.value.trim();
  let parsed;
  try {
    parsed = new URL(value);
    if (parsed.protocol !== "https:") throw new Error();
  } catch {
    $("subscriptionStatus").textContent = "请输入完整的 HTTPS 订阅链接";
    $("subscriptionStatus").className = "error";
    input.focus();
    return;
  }
  input.value = "";
  $("subscriptionStatus").textContent = `正在从 ${parsed.hostname} 安全导入…`;
  $("subscriptionStatus").className = "";
  setBusy(true, "正在更新机场订阅并重新加载 ShellCrash…");
  try {
    const data = await api("/api/nodes/subscription", {
      method: "POST", body: JSON.stringify({ url: value }),
    }, 190000);
    if (!isCurrentSession(generation)) return;
    $("subscriptionStatus").textContent = `${data.message} · ${data.group} 共 ${data.node_count} 个节点`;
    $("subscriptionStatus").className = "";
    await loadNodes(null, false, generation);
    if (!isCurrentSession(generation)) return;
    toast(`订阅更新完成，已载入 ${data.node_count} 个节点`);
  } catch (error) {
    if (!isCurrentSession(generation)) return;
    $("subscriptionStatus").textContent = error.message;
    $("subscriptionStatus").className = "error";
    toast(error.message, true);
  } finally {
    input.value = "";
    setBusy(false);
  }
}

const PROXY_BINDING_SECRET_KEYS = new Set([
  "access_token", "api_key", "api_secret", "auth_token", "authorization", "bearer_token",
  "client_secret", "credential", "credentials", "password", "passphrase", "passwd",
  "pre_shared_key", "private_key", "psk", "refresh_token", "secret", "secret_key",
  "shared_secret", "token", "uuid",
]);

function normalizedSecretKey(key) {
  return String(key).trim().toLowerCase().replace(/[^a-z0-9]+/g, "_").replace(/^_+|_+$/g, "");
}

function redactProxyBinding(value, key = "") {
  if (PROXY_BINDING_SECRET_KEYS.has(normalizedSecretKey(key)) && value !== "" && value != null) return REDACTED_SECRET;
  if (Array.isArray(value)) return value.map((item) => redactProxyBinding(item));
  if (value && typeof value === "object") {
    return Object.fromEntries(Object.keys(value).sort().map((itemKey) => [itemKey, redactProxyBinding(value[itemKey], itemKey)]));
  }
  return value;
}

function proxyIdentity(proxy) {
  const value = { ...(proxy || {}) };
  delete value.name;
  delete value.tag;
  const advanced = value.advanced;
  delete value.advanced;
  const rawTls = value.tls;
  delete value.tls;
  let serverName = value.server_name || "";
  let insecure = Boolean(value.insecure);
  delete value.server_name;
  delete value.insecure;
  const tlsEnabled = rawTls && typeof rawTls === "object" ? rawTls.enabled !== false : Boolean(rawTls);
  if (rawTls && typeof rawTls === "object") {
    serverName ||= rawTls.server_name || "";
    insecure ||= Boolean(rawTls.insecure);
  }
  for (const key of Object.keys(value)) {
    const item = value[key];
    if (item == null || item === "" || item === false || (Array.isArray(item) && item.length === 0)) delete value[key];
  }
  if (value.type === "socks" && !value.version) value.version = "5";
  if (advanced && typeof advanced === "object" && Object.keys(advanced).length) value.advanced = advanced;
  if (tlsEnabled) value.tls = {
    enabled: true,
    ...(serverName ? { server_name: serverName } : {}),
    ...(insecure ? { insecure: true } : {}),
  };
  return redactProxyBinding(value);
}

function currentProxyIdentity() {
  const type = $("proxyType").value;
  let advanced;
  try {
    advanced = $("proxyAdvanced").value.trim() ? JSON.parse($("proxyAdvanced").value) : {};
  } catch {
    return null;
  }
  const value = {
    type,
    server: $("proxyServer").value.trim(),
    server_port: Number($("proxyPort").value || 0),
    tls: $("proxyTls").checked,
    server_name: $("proxyTls").checked ? $("proxySni").value.trim() : "",
    insecure: $("proxyInsecure").checked,
    advanced,
  };
  if (["vmess", "vless"].includes(type)) value.uuid = $("proxyUuid").value.trim() || (redactedProxySecrets.has("uuid") ? REDACTED_SECRET : "");
  if (["socks", "http"].includes(type)) {
    value.username = $("proxyUsername").value.trim();
    value.password = $("proxyPassword").value || (redactedProxySecrets.has("password") ? REDACTED_SECRET : "");
  }
  if (["shadowsocks", "trojan", "hysteria2", "anytls"].includes(type)) {
    value.password = $("proxyPassword").value || (redactedProxySecrets.has("password") ? REDACTED_SECRET : "");
  }
  if (type === "shadowsocks") value.method = $("proxyMethod").value;
  if (type === "socks") value.version = "5";
  return proxyIdentity(value);
}

function sameProxyIdentity() {
  if (!originalProxyIdentity) return false;
  const current = currentProxyIdentity();
  return current !== null && JSON.stringify(current) === JSON.stringify(originalProxyIdentity);
}

function setProxySecretField(key, value) {
  const definition = PROXY_SECRET_FIELDS[key];
  const input = $(definition.id);
  const redacted = value === REDACTED_SECRET;
  if (redacted) redactedProxySecrets.add(key);
  else redactedProxySecrets.delete(key);
  input.value = redacted ? "" : String(value || "");
  input.placeholder = redacted ? `${definition.label} 已安全保存；留空保持不变` : definition.placeholder;
  input.toggleAttribute("data-secret-redacted", redacted);
  input.removeAttribute("aria-invalid");
}

function secretKeysForType(type) {
  const keys = [];
  if (["vmess", "vless"].includes(type)) keys.push("uuid");
  if (["socks", "http"].includes(type)) keys.push("username", "password");
  if (["shadowsocks", "trojan", "hysteria2", "anytls"].includes(type)) keys.push("password");
  if ($("proxyTls").checked) keys.push("server_name");
  return keys;
}

function requiredSecretKeysForType(type) {
  if (["vmess", "vless"].includes(type)) return new Set(["uuid"]);
  if (["shadowsocks", "trojan", "hysteria2", "anytls"].includes(type)) return new Set(["password"]);
  return new Set();
}

function typedProxySecret(key) {
  const value = $(PROXY_SECRET_FIELDS[key].id).value;
  return key === "password" ? value : value.trim();
}

function proxySecretValue(key) {
  const value = typedProxySecret(key);
  if (value && value !== REDACTED_SECRET) return value;
  if (!value && redactedProxySecrets.has(key) && sameProxyIdentity()) return REDACTED_SECRET;
  return "";
}

function validateRedactedSecrets(type) {
  const required = requiredSecretKeysForType(type);
  for (const key of secretKeysForType(type)) {
    const definition = PROXY_SECRET_FIELDS[key];
    const input = $(definition.id);
    const typed = typedProxySecret(key);
    if (typed === REDACTED_SECRET) {
      input.setAttribute("aria-invalid", "true");
      input.focus();
      throw new Error(`${definition.label}不能使用系统保留占位符`);
    }
    if (!sameProxyIdentity() && required.has(key) && redactedProxySecrets.has(key) && !typed) {
      input.setAttribute("aria-invalid", "true");
      input.focus();
      throw new Error(`节点连接参数已变化，请重新填写${definition.label}`);
    }
    input.removeAttribute("aria-invalid");
  }
}

function fillForm() {
  const p = config.proxy;
  originalProxyIdentity = proxyIdentity(p);
  redactedProxySecrets = new Set();
  $("proxyType").value = p.type || "socks";
  $("proxyName").value = p.name || "";
  $("proxyServer").value = p.server || "";
  $("proxyPort").value = p.server_port || "";
  setProxySecretField("uuid", p.uuid);
  setProxySecretField("username", p.username);
  setProxySecretField("password", p.password);
  $("proxyMethod").value = p.method || "2022-blake3-aes-128-gcm";
  $("proxyTls").checked = Boolean(p.tls);
  setProxySecretField("server_name", p.server_name || (typeof p.tls === "object" ? p.tls.server_name || "" : ""));
  $("proxyInsecure").checked = Boolean(p.insecure || (typeof p.tls === "object" && p.tls.insecure));
  $("proxyAdvanced").value = Object.keys(p.advanced || {}).length ? JSON.stringify(p.advanced, null, 2) : "";
  $("directDomains").value = config.routing.direct_domains.join("\n");
  $("proxyDomains").value = config.routing.proxy_domains.join("\n");
  $("directCidrs").value = config.routing.direct_cidrs.join("\n");
  $("blockQuic").checked = config.routing.block_quic;
  $("lanInterface").value = config.gateway.lan_interface || "";
  $("mixedPort").value = config.gateway.mixed_port;
  $("logLevel").value = config.gateway.log_level;
  $("enableIpv6").checked = config.gateway.enable_ipv6;
  updateProtocolFields(false);
  updateCounts();
  validateAdvancedJson();
}

function lines(id) {
  return $(id).value.split(/\r?\n|,/).map((value) => value.trim().toLowerCase()).filter(Boolean);
}

function unique(values) {
  return [...new Set(values)];
}

function validateDomainList(values, label) {
  const pattern = /^(?:[a-z0-9](?:[a-z0-9-]{0,61}[a-z0-9])?\.)+[a-z]{2,63}$/i;
  const invalid = values.find((value) => !pattern.test(value));
  if (invalid) throw new Error(`${label}包含无效域名：${invalid}`);
}

function validateNode() {
  const server = $("proxyServer").value.trim();
  const port = Number($("proxyPort").value);
  const domainPattern = /^(?:[a-z0-9](?:[a-z0-9-]{0,61}[a-z0-9])?\.)+[a-z]{2,63}$/i;
  const ipv4Pattern = /^(?:\d{1,3}\.){3}\d{1,3}$/;
  const ipv6Pattern = /^\[?[0-9a-f:]+\]?$/i;
  if (!server || server.includes("://") || server.includes("/") || /\s/.test(server) || ![domainPattern, ipv4Pattern, ipv6Pattern].some((pattern) => pattern.test(server))) {
    $("proxyServer").setAttribute("aria-invalid", "true");
    $("proxyServer").focus();
    throw new Error("请输入不含协议和路径的服务器域名或 IP");
  }
  $("proxyServer").removeAttribute("aria-invalid");
  if (!Number.isInteger(port) || port < 1 || port > 65535) {
    $("proxyPort").setAttribute("aria-invalid", "true");
    $("proxyPort").focus();
    throw new Error("服务器端口需要在 1–65535 之间");
  }
  $("proxyPort").removeAttribute("aria-invalid");
  const type = $("proxyType").value;
  validateRedactedSecrets(type);
  if (["vmess", "vless"].includes(type) && !proxySecretValue("uuid")) throw new Error(`${PROTOCOL_LABELS[type]} 需要填写 UUID`);
  if (["shadowsocks", "trojan", "hysteria2", "anytls"].includes(type) && !proxySecretValue("password")) throw new Error(`${PROTOCOL_LABELS[type]} 需要填写节点密码`);
  validateAdvancedJson(true);
}

function collectForm() {
  validateNode();
  const directDomains = unique(lines("directDomains"));
  const proxyDomains = unique(lines("proxyDomains"));
  validateDomainList(directDomains, "直连规则");
  validateDomainList(proxyDomains, "代理规则");
  const conflicts = [];
  for (const direct of directDomains) {
    for (const proxied of proxyDomains) {
      if (direct === proxied || direct.endsWith(`.${proxied}`) || proxied.endsWith(`.${direct}`)) conflicts.push(`${direct} / ${proxied}`);
      if (conflicts.length === 3) break;
    }
    if (conflicts.length === 3) break;
  }
  if (conflicts.length) throw new Error(`直连和代理规则存在层级冲突：${conflicts.join("、")}`);
  const type = $("proxyType").value;
  const proxy = {
    type, tag: "proxy", name: $("proxyName").value.trim(), server: $("proxyServer").value.trim(),
    server_port: Number($("proxyPort").value), tls: $("proxyTls").checked,
    server_name: $("proxyTls").checked ? proxySecretValue("server_name") : "", insecure: $("proxyInsecure").checked,
    advanced: $("proxyAdvanced").value.trim() ? JSON.parse($("proxyAdvanced").value) : {},
  };
  if (["vmess", "vless"].includes(type)) proxy.uuid = proxySecretValue("uuid");
  if (["socks", "http"].includes(type)) {
    proxy.username = proxySecretValue("username");
    proxy.password = proxySecretValue("password");
  }
  if (["shadowsocks", "trojan", "hysteria2", "anytls"].includes(type)) proxy.password = proxySecretValue("password");
  if (type === "shadowsocks") proxy.method = $("proxyMethod").value;
  if (type === "socks") proxy.version = "5";
  return {
    version: 1,
    gateway: {
      lan_interface: $("lanInterface").value.trim(), enable_ipv6: $("enableIpv6").checked,
      mixed_port: Number($("mixedPort").value), log_level: $("logLevel").value,
      exclude_uid: Array.isArray(config?.gateway?.exclude_uid) ? config.gateway.exclude_uid : [],
      wifi_interface: config?.gateway?.wifi_interface || "",
      wifi_mode: config?.gateway?.wifi_mode || "smart",
    },
    proxy,
    routing: {
      direct_domains: directDomains, proxy_domains: proxyDomains,
      direct_cidrs: unique(lines("directCidrs")), block_quic: $("blockQuic").checked,
    },
  };
}

async function applyConfig(message = "正在检查并应用配置…") {
  const generation = sessionGeneration;
  setBusy(true, message);
  try {
    const candidate = collectForm();
    const data = await api("/api/apply", { method: "POST", body: JSON.stringify({ config: candidate }) }, 60000);
    if (!isCurrentSession(generation)) return;
    toast(data.message);
    await loadAll(generation);
  } catch (error) {
    if (!isCurrentSession(generation)) return;
    toast(error.message, true);
  } finally {
    setBusy(false);
  }
}

function updateProtocolFields(setDefaults = true) {
  const type = $("proxyType").value;
  document.querySelectorAll(".protocol").forEach((element) => element.classList.add("hidden"));
  if (["vmess", "vless"].includes(type)) document.querySelector(".uuid-field").classList.remove("hidden");
  if (["socks", "http"].includes(type)) document.querySelector(".user-field").classList.remove("hidden");
  if (["socks", "http", "shadowsocks", "trojan", "hysteria2", "anytls"].includes(type)) document.querySelector(".password-field").classList.remove("hidden");
  if (type === "shadowsocks") document.querySelector(".method-field").classList.remove("hidden");
  if (setDefaults && ["trojan", "hysteria2", "anytls"].includes(type)) $("proxyTls").checked = true;
  $("protocolHint").textContent = PROTOCOL_LABELS[type] || type.toUpperCase();
}

function containsRedactedSecret(value) {
  if (value === REDACTED_SECRET) return true;
  if (Array.isArray(value)) return value.some(containsRedactedSecret);
  if (value && typeof value === "object") return Object.values(value).some(containsRedactedSecret);
  return false;
}

function validateAdvancedJson(throwOnError = false) {
  const field = $("proxyAdvanced");
  const status = $("jsonStatus");
  const fail = (statusMessage, errorMessage) => {
    field.setAttribute("aria-invalid", "true");
    status.textContent = statusMessage;
    if (throwOnError) {
      field.focus();
      throw new Error(errorMessage);
    }
    return false;
  };
  if (!field.value.trim()) {
    field.removeAttribute("aria-invalid");
    status.textContent = "留空即可使用协议默认设置";
    return true;
  }
  let value;
  try {
    value = JSON.parse(field.value);
  } catch {
    return fail("JSON 格式有误", "高级参数必须是有效的 JSON 对象");
  }
  if (!value || Array.isArray(value) || typeof value !== "object") return fail("JSON 必须是对象", "高级参数必须是有效的 JSON 对象");
  if (["type", "tag", "server", "server_port"].some((key) => Object.hasOwn(value, key))) {
    return fail("不能覆盖 type、tag、server 或 server_port", "高级参数包含受保护字段");
  }
  if (containsRedactedSecret(value) && !sameProxyIdentity()) {
    return fail("节点连接信息已变化，请重新填写高级参数中的敏感值", "更换节点后不能复用高级参数中的脱敏占位符");
  }
  field.removeAttribute("aria-invalid");
  status.textContent = containsRedactedSecret(value) ? "JSON 格式正确 · 已保存的敏感值保持不变" : "JSON 格式正确";
  return true;
}

function updateCounts() {
  $("directCount").textContent = `${unique(lines("directDomains")).length} 条`;
  $("proxyCount").textContent = `${unique(lines("proxyDomains")).length} 条`;
}

function navigate(page, updateHash = true) {
  if (!PAGE_META[page]) return;
  const advancedMobilePage = window.matchMedia("(max-width: 620px)").matches && ["node", "rules", "system"].includes(page);
  document.querySelectorAll(".page").forEach((element) => {
    const active = element.id === page;
    element.classList.toggle("active", active);
    element.hidden = !active;
  });
  document.querySelectorAll(".nav-item").forEach((element) => {
    const active = !advancedMobilePage && element.dataset.page === page;
    element.classList.toggle("active", active);
    if (active) element.setAttribute("aria-current", "page");
    else element.removeAttribute("aria-current");
  });
  $("mobileMore").classList.toggle("active", advancedMobilePage);
  $("mobileMore").setAttribute("aria-current", advancedMobilePage ? "page" : "false");
  document.querySelectorAll("[data-mobile-page]").forEach((element) => {
    const active = element.dataset.mobilePage === page;
    element.classList.toggle("active", active);
    if (active) element.setAttribute("aria-current", "page");
    else element.removeAttribute("aria-current");
  });
  if ($("mobileNavDialog").open) $("mobileNavDialog").close();
  $("mobileMore").setAttribute("aria-expanded", "false");
  $("pageTitle").textContent = PAGE_META[page][0];
  $("pageSubtitle").textContent = PAGE_META[page][1];
  $("contextSection").textContent = PAGE_META[page][2];
  if (updateHash) history.replaceState(null, "", `#${page}`);
  if (page === "nodes" && !nodeData) loadNodes(null, false).catch(() => {});
  if (page === "network") loadNetwork(false).catch(() => {});
  // Page changes are context switches, so reset synchronously even when the
  // browser or user stylesheet enables smooth scrolling.
  document.documentElement.scrollTop = 0;
  document.body.scrollTop = 0;
  document.dispatchEvent(new CustomEvent("hg:page-activated", { detail: { page } }));
}

function confirmAction(title, message, acceptLabel = "继续") {
  const dialog = $("confirmDialog");
  $("confirmTitle").textContent = title;
  $("confirmMessage").textContent = message;
  $("confirmAccept").textContent = acceptLabel;
  if (typeof dialog.showModal !== "function") return Promise.resolve(window.confirm(message));
  dialog.showModal();
  return new Promise((resolve) => {
    dialog.addEventListener("close", () => resolve(dialog.returnValue === "confirm"), { once: true });
  });
}

function setDirty() {
  dirty = true;
}

function setupRevealButtons() {
  document.querySelectorAll("[data-reveal], #loginPasswordToggle").forEach((button) => {
    button.dataset.showLabel = button.getAttribute("aria-label") || "显示密码";
    button.dataset.hideLabel = button.dataset.showLabel.replace(/^显示/, "隐藏");
    button.addEventListener("click", () => {
      const target = button.dataset.reveal ? $(button.dataset.reveal) : $("loginPassword");
      const reveal = target.type === "password";
      target.type = reveal ? "text" : "password";
      button.textContent = reveal ? "隐藏" : "显示";
      button.setAttribute("aria-pressed", String(reveal));
      button.setAttribute("aria-label", reveal ? button.dataset.hideLabel : button.dataset.showLabel);
    });
  });
}

function updatePasswordStrength() {
  const value = $("newPassword").value;
  if (!value) {
    $("passwordStrength").textContent = "至少 12 位；推荐使用密码管理器生成唯一密码";
    return;
  }
  let score = Number(value.length >= 12) + Number(/[a-z]/i.test(value)) + Number(/\d/.test(value)) + Number(/[^\w]/.test(value));
  $("passwordStrength").textContent = score >= 4 ? "强度：很好" : score >= 3 ? "强度：中等，可再增加长度" : "强度：较弱";
}

function applySavedTheme() {
  let saved = null;
  try { saved = localStorage.getItem("hg-theme"); } catch { /* private mode */ }
  const dark = saved ? saved === "dark" : window.matchMedia("(prefers-color-scheme: dark)").matches;
  setTheme(dark, false);
}

function setTheme(dark, animate = true) {
  if (animate && !window.matchMedia("(prefers-reduced-motion: reduce)").matches) {
    document.documentElement.classList.add("theme-changing");
    setTimeout(() => document.documentElement.classList.remove("theme-changing"), 260);
  }
  document.documentElement.dataset.theme = dark ? "dark" : "light";
  $("themeToggle").setAttribute("aria-pressed", String(dark));
  $("themeToggle").setAttribute("aria-label", dark ? "切换浅色外观" : "切换深色外观");
  $("themeIconUse").setAttribute("href", dark ? "/icons.svg#icon-sun" : "/icons.svg#icon-moon-star");
  document.querySelector('meta[name="theme-color"]').setAttribute("content", dark ? "#111310" : "#f3f4f1");
}

function toggleTheme() {
  const dark = document.documentElement.dataset.theme !== "dark";
  setTheme(dark);
  try { localStorage.setItem("hg-theme", dark ? "dark" : "light"); } catch { /* private mode */ }
}

function updateClock() {
  const now = new Date();
  $("clock").textContent = new Intl.DateTimeFormat("zh-CN", {
    month: "long", day: "numeric", weekday: "short", hour: "2-digit", minute: "2-digit",
  }).format(now);
  const hour = now.getHours();
  const greeting = hour < 6 ? "凌晨好，正在读取家庭网络状态。" : hour < 11 ? "早上好，正在读取家庭网络状态。" : hour < 14 ? "中午好，正在读取家庭网络状态。" : hour < 18 ? "下午好，正在读取家庭网络状态。" : "晚上好，正在读取家庭网络状态。";
  const heroGreeting = hour < 6 ? "凌晨好。" : hour < 11 ? "早上好。" : hour < 14 ? "中午好。" : hour < 18 ? "下午好。" : "晚上好。";
  $("pageGreeting").textContent = greeting;
  $("heroGreeting").textContent = heroGreeting;
}

document.querySelectorAll(".nav-item[data-page]").forEach((element) => element.addEventListener("click", () => navigate(element.dataset.page)));
document.querySelectorAll("[data-goto]").forEach((element) => element.addEventListener("click", () => navigate(element.dataset.goto)));
$("mobileMore").addEventListener("click", () => {
  const dialog = $("mobileNavDialog");
  $("mobileMore").setAttribute("aria-expanded", "true");
  if (typeof dialog.showModal === "function") dialog.showModal();
});
$("mobileNavClose").addEventListener("click", () => $("mobileNavDialog").close());
$("mobileNavDialog").addEventListener("close", () => $("mobileMore").setAttribute("aria-expanded", "false"));
document.querySelectorAll("[data-mobile-page]").forEach((element) => element.addEventListener("click", () => navigate(element.dataset.mobilePage)));
const mobileNavQuery = window.matchMedia("(max-width: 620px)");
const syncAdaptiveNavigation = () => {
  const page = location.hash.replace("#", "");
  if (PAGE_META[page] && !$("app").classList.contains("hidden")) navigate(page, false);
};
if (typeof mobileNavQuery.addEventListener === "function") mobileNavQuery.addEventListener("change", syncAdaptiveNavigation);
else mobileNavQuery.addListener(syncAdaptiveNavigation);
document.querySelectorAll("#node input, #node select, #node textarea, #rules input, #rules textarea, #system input, #system select").forEach((element) => element.addEventListener("input", setDirty));
$("proxyType").addEventListener("change", () => updateProtocolFields(true));
$("proxyAdvanced").addEventListener("input", () => validateAdvancedJson(false));
$("directDomains").addEventListener("input", updateCounts);
$("proxyDomains").addEventListener("input", updateCounts);
$("newPassword").addEventListener("input", updatePasswordStrength);
[$("saveNode"), $("saveRules"), $("saveSystem")].forEach((element) => element.addEventListener("click", () => applyConfig()));
$("toastClose").addEventListener("click", hideToast);
$("themeToggle").addEventListener("click", toggleTheme);
$("refreshNodes").addEventListener("click", () => loadNodes(nodeData?.selected_group?.name || null, true).catch(() => {}));
$("testNodes").addEventListener("click", testAllNodes);
$("subscriptionForm").addEventListener("submit", importSubscription);
$("nodeGroupSelect").addEventListener("change", (event) => loadNodes(event.target.value, true).catch(() => {}));
$("nodeSearch").addEventListener("input", renderNodeCards);
$("copyRemoteAddress").addEventListener("click", async () => {
  const value = networkData?.tailscale?.remote_url;
  if (!value) return;
  try {
    await navigator.clipboard.writeText(value);
    toast("远程管理地址已复制");
  } catch {
    window.prompt("请复制远程管理地址", value);
  }
});
setupRevealButtons();

$("restoreDirectPreset").addEventListener("click", async () => {
  if (!await confirmAction("恢复国内推荐目录？", "当前直连域名将替换为维护过的完整推荐目录。", "恢复目录")) return;
  $("directDomains").value = catalog.direct_domains.join("\n");
  updateCounts(); setDirty(); toast("已恢复国内直连推荐目录，保存后生效");
});

$("restoreProxyPreset").addEventListener("click", async () => {
  if (!await confirmAction("恢复国际推荐目录？", "当前代理域名将替换为维护过的完整推荐目录。", "恢复目录")) return;
  $("proxyDomains").value = catalog.proxy_domains.join("\n");
  updateCounts(); setDirty(); toast("已恢复国际代理推荐目录，保存后生效");
});

$("loginForm").addEventListener("submit", async (event) => {
  event.preventDefault();
  $("loginError").textContent = "";
  const password = $("loginPassword").value;
  if (password.length < 8) {
    $("loginError").textContent = "请输入至少 8 个字符的管理密码";
    $("loginPassword").focus();
    return;
  }
  $("loginSubmit").disabled = true;
  try {
    const data = await api("/api/login", { method: "POST", body: JSON.stringify({ password }) });
    $("loginPassword").value = "";
    resetRevealControls();
    const generation = startAuthenticatedSession(data.csrf);
    await loadAll(generation);
    if (!isCurrentSession(generation)) return;
    navigate("dashboard");
  } catch (error) {
    $("loginError").textContent = error.message;
    $("loginPassword").select();
  } finally {
    $("loginSubmit").disabled = false;
  }
});

$("logout").addEventListener("click", async () => {
  if (dirty && !await confirmAction("退出并放弃修改？", "尚未保存的表单内容会丢失。", "退出")) return;
  try { await api("/api/logout", { method: "POST", body: "{}" }); } finally { showLogin(); }
});

$("refresh").addEventListener("click", async () => {
  const generation = sessionGeneration;
  setBusy(true, "正在刷新网关状态…");
  try {
    await loadAll(generation);
    if (isCurrentSession(generation)) toast("状态已刷新");
  } catch (error) {
    if (isCurrentSession(generation)) toast(error.message, true);
  }
  finally { setBusy(false); }
});

$("testNetwork").addEventListener("click", async () => {
  setBusy(true, "正在通过当前节点测试国际网络…");
  try { const data = await api("/api/test", { method: "POST", body: "{}" }, 30000); toast(data.message); }
  catch (error) { toast(error.message, true); }
  finally { setBusy(false); }
});

$("restartService").addEventListener("click", async () => {
  if (!await confirmAction("重启分流服务？", "家庭设备的连接可能中断几秒钟。", "立即重启")) return;
  const generation = sessionGeneration;
  setBusy(true, "正在重启分流服务…");
  try {
    const data = await api("/api/service", { method: "POST", body: JSON.stringify({ action: "restart" }) }, 30000);
    if (!isCurrentSession(generation)) return;
    toast(data.message || "服务已重启");
    await new Promise((resolve) => setTimeout(resolve, 900));
    await loadAll(generation);
  } catch (error) { if (isCurrentSession(generation)) toast(error.message, true); }
  finally { setBusy(false); }
});

$("restartWifi").addEventListener("click", async () => {
  if (!await confirmAction("重启 Wi-Fi 热点？", "已连接设备会断开几秒后自动重连。", "立即重启")) return;
  const generation = sessionGeneration;
  setBusy(true, "正在重启 Wi-Fi 热点…");
  try {
    const data = await api("/api/service", {
      method: "POST", body: JSON.stringify({ action: "wifi-restart" }),
    }, 30000);
    if (!isCurrentSession(generation)) return;
    toast(data.message || "Wi-Fi 热点已重启");
    await new Promise((resolve) => setTimeout(resolve, 1200));
    await loadNetwork(false, generation);
  } catch (error) { if (isCurrentSession(generation)) toast(error.message, true); }
  finally { setBusy(false); }
});

$("toggleWifiMode").addEventListener("click", async () => {
  const current = networkData?.wifi?.mode;
  if (!["smart", "direct"].includes(current)) return;
  const next = current === "smart" ? "direct" : "smart";
  const direct = next === "direct";
  const confirmed = await confirmAction(
    direct ? "切换到手动代理模式？" : "开启智能分流？",
    direct
      ? "热点将绕过透明代理。请在切换完成后再开启小火箭，避免连接中断。"
      : "热点将恢复国内直连、国际自动代理；请先关闭小火箭，避免重复代理。",
    direct ? "切换到手动代理" : "开启智能分流",
  );
  if (!confirmed) return;
  const generation = sessionGeneration;
  setBusy(true, direct ? "正在关闭热点智能分流…" : "正在开启热点智能分流…");
  try {
    const data = await api("/api/service", {
      method: "POST", body: JSON.stringify({ action: `wifi-${next}` }),
    }, 30000);
    if (!isCurrentSession(generation)) return;
    if (config?.gateway) config.gateway.wifi_mode = data.mode;
    if (networkData?.wifi) {
      networkData.wifi.mode = data.mode;
      networkData.wifi.message = direct
        ? "手动代理模式：热点直连，可在设备上开启小火箭"
        : "智能分流模式：国内直连，国际流量自动代理";
      renderWifi(networkData.wifi);
    }
    toast(data.message);
    await new Promise((resolve) => setTimeout(resolve, 5500));
    await loadNetwork(false, generation);
  } catch (error) { if (isCurrentSession(generation)) toast(error.message, true); }
  finally { setBusy(false); }
});

$("changePassword").addEventListener("click", async () => {
  const current = $("currentPassword").value;
  const password = $("newPassword").value;
  if (!current || password.length < 12) {
    toast("请填写当前密码，并使用至少 12 个字符的新密码", true);
    return;
  }
  if (!await confirmAction("更新管理密码？", "更新后所有设备都需要重新登录。", "更新密码")) return;
  setBusy(true, "正在更新管理密码…");
  try {
    const data = await api("/api/password", { method: "POST", body: JSON.stringify({ current, password }) });
    $("currentPassword").value = ""; $("newPassword").value = "";
    toast(data.message);
    showLogin();
  } catch (error) { toast(error.message, true); }
  finally { setBusy(false); }
});

$("loadLogs").addEventListener("click", async () => {
  const generation = sessionGeneration;
  $("logs").textContent = "正在读取最近日志…";
  try {
    const data = await api("/api/logs");
    if (isCurrentSession(generation)) $("logs").textContent = data.logs;
  } catch (error) {
    if (!isCurrentSession(generation)) return;
    $("logs").textContent = error.message;
    toast(error.message, true);
  }
});

window.addEventListener("beforeunload", (event) => {
  if (!dirty) return;
  event.preventDefault();
  event.returnValue = "";
});
window.addEventListener("hashchange", () => {
  const page = location.hash.replace("#", "");
  if (PAGE_META[page]) navigate(page, false);
});
window.addEventListener("online", () => toast("网络连接已恢复"));
window.addEventListener("offline", () => toast("设备当前离线，请检查 Wi‑Fi", true));
document.addEventListener("keydown", (event) => {
  if ((event.metaKey || event.ctrlKey) && event.key.toLowerCase() === "s" && !$("app").classList.contains("hidden")) {
    event.preventDefault();
    applyConfig();
  }
  if (event.key === "Escape") hideToast();
});

updateClock();
if (navigator.connection?.saveData || (navigator.hardwareConcurrency && navigator.hardwareConcurrency <= 4)) {
  document.documentElement.classList.add("efficiency-mode");
}
setInterval(updateClock, 30000);
setInterval(() => {
  if (!$('app').classList.contains('hidden') && !$('network').hidden) loadNetwork(false).catch(() => {});
}, 5000);
bootstrap();
