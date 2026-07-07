#!/usr/bin/env bash
set -euo pipefail

if [[ ${EUID} -ne 0 ]]; then
  echo "请使用 sudo 运行：sudo bash scripts/install.sh" >&2
  exit 1
fi

if ! command -v apt-get >/dev/null 2>&1; then
  echo "当前安装脚本仅支持 Ubuntu / Debian。" >&2
  exit 1
fi

SOURCE_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")/.." && pwd)"
ENV_PATH=/etc/home-gateway.env

REQUESTED_LISTEN_HOST="${HG_LISTEN_HOST:-}"
REQUESTED_LISTEN_PORT="${HG_LISTEN_PORT:-}"
REQUESTED_MAX_WORKERS="${HG_MAX_WORKERS:-}"
REQUESTED_ADMIN_PASSWORD="${HG_ADMIN_PASSWORD:-}"
REQUESTED_STATUS_CACHE_TTL="${HG_STATUS_CACHE_TTL:-}"
REQUESTED_SECURE_COOKIE="${HG_SECURE_COOKIE:-}"

if [[ -r "${ENV_PATH}" ]]; then
  echo "检测到已有 ${ENV_PATH}，本次安装会保留可复用配置并创建备份。"
  # shellcheck disable=SC1090
  . "${ENV_PATH}"
fi

[[ -n "${REQUESTED_LISTEN_HOST}" ]] && HG_LISTEN_HOST="${REQUESTED_LISTEN_HOST}"
[[ -n "${REQUESTED_LISTEN_PORT}" ]] && HG_LISTEN_PORT="${REQUESTED_LISTEN_PORT}"
[[ -n "${REQUESTED_MAX_WORKERS}" ]] && HG_MAX_WORKERS="${REQUESTED_MAX_WORKERS}"
[[ -n "${REQUESTED_STATUS_CACHE_TTL}" ]] && HG_STATUS_CACHE_TTL="${REQUESTED_STATUS_CACHE_TTL}"
[[ -n "${REQUESTED_SECURE_COOKIE}" ]] && HG_SECURE_COOKIE="${REQUESTED_SECURE_COOKIE}"

LISTEN_HOST="${HG_LISTEN_HOST:-0.0.0.0}"
LISTEN_PORT="${HG_LISTEN_PORT:-8088}"
MAX_WORKERS="${HG_MAX_WORKERS:-12}"
STATUS_CACHE_TTL="${HG_STATUS_CACHE_TTL:-3}"
SECURE_COOKIE="${HG_SECURE_COOKIE:-0}"
STATE_PATH="${HG_STATE_PATH:-/var/lib/home-gateway/config.json}"
SINGBOX_CONFIG="${HG_SINGBOX_CONFIG:-/etc/sing-box/config.json}"
CLASH_API_URL="${HG_CLASH_API_URL:-http://127.0.0.1:9999}"
CLASH_API_SECRET="${HG_CLASH_API_SECRET:-}"
if [[ -n "${REQUESTED_ADMIN_PASSWORD}" ]]; then
  ADMIN_PASSWORD="${REQUESTED_ADMIN_PASSWORD}"
else
  ADMIN_PASSWORD="${HG_INITIAL_PASSWORD:-$(tr -dc 'A-Za-z0-9' </dev/urandom | head -c 20 || true)}"
fi
if [[ ! "${LISTEN_PORT}" =~ ^[0-9]+$ ]] || ((LISTEN_PORT < 1024 || LISTEN_PORT > 65535)); then
  echo "HG_LISTEN_PORT 必须在 1024–65535 之间。" >&2
  exit 1
fi
if [[ ! "${MAX_WORKERS}" =~ ^[0-9]+$ ]] || ((MAX_WORKERS < 4 || MAX_WORKERS > 64)); then
  echo "HG_MAX_WORKERS 必须在 4–64 之间；J4125 推荐 12。" >&2
  exit 1
fi
if [[ ${#ADMIN_PASSWORD} -lt 8 || ${#ADMIN_PASSWORD} -gt 256 ]]; then
  echo "HG_ADMIN_PASSWORD 需要 8–256 个字符。" >&2
  exit 1
fi
if [[ ! "${STATUS_CACHE_TTL}" =~ ^[0-9]+$ ]] || ((STATUS_CACHE_TTL < 1 || STATUS_CACHE_TTL > 60)); then
  echo "HG_STATUS_CACHE_TTL 必须在 1–60 秒之间。" >&2
  exit 1
fi
if [[ "${SECURE_COOKIE}" != "0" && "${SECURE_COOKIE}" != "1" ]]; then
  echo "HG_SECURE_COOKIE 必须是 0 或 1。" >&2
  exit 1
fi
for value in "${ADMIN_PASSWORD}" "${LISTEN_HOST}" "${STATE_PATH}" "${SINGBOX_CONFIG}" "${CLASH_API_URL}" "${CLASH_API_SECRET}"; do
  if [[ "${value}" == *$'\n'* || "${value}" == *$'\r'* ]]; then
    echo "环境变量不能包含换行符。" >&2
    exit 1
  fi
done

quote_env() {
  local value="$1"
  value="${value//\\/\\\\}"
  value="${value//\"/\\\"}"
  printf '"%s"' "${value}"
}

write_env_line() {
  local key="$1" value="$2"
  printf '%s=' "${key}"
  quote_env "${value}"
  printf '\n'
}

echo "[1/6] 安装系统依赖"
apt-get update
DEBIAN_FRONTEND=noninteractive apt-get install -y ca-certificates curl nftables polkitd python3

echo "[2/6] 安装 sing-box 官方软件源"
install -d -m 0755 /etc/apt/keyrings
if [[ ! -s /etc/apt/keyrings/sagernet.asc ]]; then
  curl -fsSL https://sing-box.app/gpg.key -o /etc/apt/keyrings/sagernet.asc
fi
chmod a+r /etc/apt/keyrings/sagernet.asc
cat >/etc/apt/sources.list.d/sagernet.sources <<'EOF'
Types: deb
URIs: https://deb.sagernet.org/
Suites: *
Components: *
Enabled: yes
Signed-By: /etc/apt/keyrings/sagernet.asc
EOF
apt-get update
DEBIAN_FRONTEND=noninteractive apt-get install -y sing-box

echo "[3/6] 安装栖流管理服务"
if ! getent group home-gateway >/dev/null; then
  groupadd --system home-gateway
fi
if ! id -u home-gateway >/dev/null 2>&1; then
  useradd --system --gid home-gateway --home-dir /var/lib/home-gateway --shell /usr/sbin/nologin home-gateway
fi
usermod -a -G systemd-journal home-gateway
if id -u sing-box >/dev/null 2>&1; then
  usermod -a -G home-gateway sing-box
fi
install -d -m 0755 /opt/home-gateway /opt/home-gateway/gateway /opt/home-gateway/static /opt/home-gateway/static/fonts
install -m 0755 "${SOURCE_DIR}/app.py" /opt/home-gateway/app.py
install -m 0644 "${SOURCE_DIR}/gateway/"*.py /opt/home-gateway/gateway/
find "${SOURCE_DIR}/static" -maxdepth 1 -type f -exec install -m 0644 {} /opt/home-gateway/static/ \;
install -m 0644 "${SOURCE_DIR}/static/fonts/"* /opt/home-gateway/static/fonts/
install -d -o home-gateway -g home-gateway -m 0700 /var/lib/home-gateway
install -d -m 0750 /var/lib/sing-box
install -d -o root -g home-gateway -m 2770 /etc/sing-box

if [[ -f "${ENV_PATH}" ]]; then
  backup_path="/var/backups/home-gateway.env.$(date +%Y%m%d%H%M%S)"
  install -m 0600 "${ENV_PATH}" "${backup_path}"
  echo "已备份旧环境配置：${backup_path}"
fi
{
  write_env_line HG_LISTEN_HOST "${LISTEN_HOST}"
  printf 'HG_LISTEN_PORT=%s\n' "${LISTEN_PORT}"
  write_env_line HG_STATE_PATH "${STATE_PATH}"
  write_env_line HG_SINGBOX_CONFIG "${SINGBOX_CONFIG}"
  write_env_line HG_INITIAL_PASSWORD "${ADMIN_PASSWORD}"
  printf 'HG_MAX_WORKERS=%s\n' "${MAX_WORKERS}"
  printf 'HG_STATUS_CACHE_TTL=%s\n' "${STATUS_CACHE_TTL}"
  printf 'HG_SECURE_COOKIE=%s\n' "${SECURE_COOKIE}"
  write_env_line HG_CLASH_API_URL "${CLASH_API_URL}"
  write_env_line HG_CLASH_API_SECRET "${CLASH_API_SECRET}"
  for optional_key in \
    HG_ADGUARD_DNS \
    HG_ADGUARD_API_URL \
    HG_ADGUARD_API_USER \
    HG_ADGUARD_API_PASSWORD \
    HG_TELEMETRY_PATH \
    HG_TAILSCALE_LAN_ROUTE; do
    if [[ -n "${!optional_key:-}" ]]; then
      write_env_line "${optional_key}" "${!optional_key}"
    fi
  done
} >"${ENV_PATH}"
chown root:home-gateway "${ENV_PATH}"
chmod 0640 "${ENV_PATH}"
install -m 0644 "${SOURCE_DIR}/systemd/home-gateway.service" /etc/systemd/system/home-gateway.service
install -m 0644 "${SOURCE_DIR}/systemd/49-home-gateway.rules" /etc/polkit-1/rules.d/49-home-gateway.rules
install -d -m 0755 /usr/local/libexec /etc/systemd/system/sing-box.service.d
install -m 0755 "${SOURCE_DIR}/scripts/home-gateway-routing.sh" /usr/local/libexec/home-gateway-routing
install -m 0755 "${SOURCE_DIR}/scripts/home-gateway-subscription-import.py" /usr/local/libexec/home-gateway-subscription-import
install -m 0644 "${SOURCE_DIR}/systemd/sing-box-home-gateway.conf" /etc/systemd/system/sing-box.service.d/home-gateway.conf
install -m 0644 "${SOURCE_DIR}/systemd/home-gateway-routing.service" /etc/systemd/system/home-gateway-routing.service
install -m 0644 "${SOURCE_DIR}/systemd/home-gateway-subscription.service" /etc/systemd/system/home-gateway-subscription.service
install -m 0644 "${SOURCE_DIR}/systemd/home-gateway-subscription.path" /etc/systemd/system/home-gateway-subscription.path

echo "[4/6] 开启 Linux 转发能力"
cat >/etc/sysctl.d/90-home-gateway.conf <<'EOF'
net.ipv4.ip_forward=1
net.ipv4.conf.all.src_valid_mark=1
net.ipv6.conf.all.forwarding=1
EOF
sysctl --system >/dev/null

echo "[5/6] 启动管理台"
systemctl daemon-reload
systemctl enable --now home-gateway.service
systemctl enable --now home-gateway-subscription.path

if command -v ufw >/dev/null 2>&1 && ufw status | grep -q '^Status: active'; then
  echo "[6/6] 放行管理端口（仅局域网）"
  ufw allow from 10.0.0.0/8 to any port "${LISTEN_PORT}" proto tcp comment 'Home Gateway admin'
  ufw allow from 172.16.0.0/12 to any port "${LISTEN_PORT}" proto tcp comment 'Home Gateway admin'
  ufw allow from 192.168.0.0/16 to any port "${LISTEN_PORT}" proto tcp comment 'Home Gateway admin'
else
  echo "[6/6] 未启用 UFW，无需添加规则"
fi

LAN_IP="$(hostname -I 2>/dev/null | awk '{print $1}')"
echo
echo "安装完成。"
echo "管理地址：http://${LAN_IP:-服务器IP}:${LISTEN_PORT}"
echo "初始密码：${ADMIN_PASSWORD}"
echo "请立即登录并在“系统设置”中修改密码。"
echo
echo "注意：不要把 ${LISTEN_PORT} 端口映射到公网。"
