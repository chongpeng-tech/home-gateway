#!/usr/bin/env bash
set -euo pipefail

if [[ ${EUID} -ne 0 ]]; then
  echo "请使用 sudo 运行：sudo bash scripts/install-integrations.sh" >&2
  exit 1
fi

SOURCE_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")/.." && pwd)"
LAN_INTERFACE="${HG_LAN_INTERFACE:-$(ip -4 route show default | awk 'NR==1 {print $5}')}"
LAN_ADDRESS="$(ip -4 -o address show dev "${LAN_INTERFACE}" scope global | awk 'NR==1 {print $4}')"
if [[ -z "${LAN_INTERFACE}" || -z "${LAN_ADDRESS}" ]]; then
  echo "无法识别家庭网卡或 IPv4 地址。" >&2
  exit 1
fi
LAN_IP="${LAN_ADDRESS%/*}"
LAN_CIDR="${HG_LAN_CIDR:-$(python3 -c 'import ipaddress,sys; print(ipaddress.ip_interface(sys.argv[1]).network)' "${LAN_ADDRESS}")}"
LISTEN_PORT="${HG_LISTEN_PORT:-8088}"
ADGUARD_WEB_PORT="${HG_ADGUARD_WEB_PORT:-3000}"
MIXED_PORT="${HG_MIXED_PORT:-$(python3 -c 'import json,sys; print(json.load(open(sys.argv[1], encoding="utf-8"))["gateway"]["mixed_port"])' /var/lib/home-gateway/config.json 2>/dev/null || printf '7891')}"

echo "[1/6] 安装家庭网络采集服务"
install -d -m 0755 /opt/home-gateway/tools /run/home-gateway
install -d -o root -g root -m 0700 /var/lib/home-gateway-telemetry
install -m 0755 "${SOURCE_DIR}/tools/telemetry_collector.py" /opt/home-gateway/tools/telemetry_collector.py
install -m 0755 "${SOURCE_DIR}/tools/apply_current_config.py" /opt/home-gateway/tools/apply_current_config.py
install -m 0644 "${SOURCE_DIR}/systemd/home-gateway-telemetry.service" /etc/systemd/system/home-gateway-telemetry.service
cat >/etc/home-gateway-telemetry.env <<EOF
HG_LAN_INTERFACE=${LAN_INTERFACE}
HG_LAN_CIDR=${LAN_CIDR}
HG_LAN_IP=${LAN_IP}
EOF
chmod 0644 /etc/home-gateway-telemetry.env

echo "[2/6] 配置 Tailscale 安全远程访问"
if command -v tailscale >/dev/null 2>&1; then
  if ! tailscale set --accept-dns=false --advertise-routes="${LAN_CIDR}"; then
    echo "Tailscale 尚未登录；AdGuard 与流量统计仍会继续安装，稍后登录后重跑本脚本即可。" >&2
  fi
  if command -v ufw >/dev/null 2>&1 && ufw status | grep -q '^Status: active'; then
    ufw allow in on tailscale0 to any port "${LISTEN_PORT}" proto tcp comment 'Home Gateway via Tailscale' >/dev/null
  fi
else
  echo "未找到 Tailscale，跳过远程访问配置。"
fi

echo "[3/6] 安装 AdGuard Home"
if [[ ! -x /opt/AdGuardHome/AdGuardHome ]]; then
  archive="$(mktemp)"
  cleanup_archive() { rm -f "${archive}"; }
  trap cleanup_archive EXIT
  curl -fL --retry 3 --connect-timeout 15 -o "${archive}" \
    https://static.adguard.com/adguardhome/release/AdGuardHome_linux_amd64.tar.gz
  temp_dir="$(mktemp -d)"
  tar -xzf "${archive}" -C "${temp_dir}"
  install -d -m 0750 /opt/AdGuardHome
  install -m 0755 "${temp_dir}/AdGuardHome/AdGuardHome" /opt/AdGuardHome/AdGuardHome
  rm -rf "${temp_dir}"
fi

ADGUARD_USER=""
ADGUARD_PASSWORD=""
if [[ ! -s /opt/AdGuardHome/AdGuardHome.yaml ]]; then
  ADGUARD_USER="homegateway"
  ADGUARD_PASSWORD="$(tr -dc 'A-Za-z0-9' </dev/urandom | head -c 28 || true)"
  if [[ ${#ADGUARD_PASSWORD} -ne 28 ]]; then
    echo "无法生成 AdGuard Home 管理凭据。" >&2
    exit 1
  fi
  /opt/AdGuardHome/AdGuardHome -w /opt/AdGuardHome -c /opt/AdGuardHome/AdGuardHome.yaml \
    --web-addr "127.0.0.1:${ADGUARD_WEB_PORT}" >/tmp/home-gateway-adguard-setup.log 2>&1 &
  setup_pid=$!
  setup_ready=0
  for _ in $(seq 1 30); do
    if curl -fsS "http://127.0.0.1:${ADGUARD_WEB_PORT}/control/install/get_addresses" >/dev/null 2>&1; then
      setup_ready=1
      break
    fi
    sleep 0.5
  done
  if [[ ${setup_ready} -ne 1 ]]; then
    kill "${setup_pid}" 2>/dev/null || true
    echo "AdGuard Home 初始化接口未就绪。" >&2
    exit 1
  fi
  payload="$(printf '{\"web\":{\"ip\":\"127.0.0.1\",\"port\":%s},\"dns\":{\"ip\":\"127.0.0.1\",\"port\":53,\"autofix\":false},\"username\":\"%s\",\"password\":\"%s\"}' "${ADGUARD_WEB_PORT}" "${ADGUARD_USER}" "${ADGUARD_PASSWORD}")"
  curl -fsS -X POST -H 'Content-Type: application/json' -d "${payload}" \
    "http://127.0.0.1:${ADGUARD_WEB_PORT}/control/install/configure" >/dev/null
  sleep 1
  kill "${setup_pid}" 2>/dev/null || true
  wait "${setup_pid}" 2>/dev/null || true
  sed -i "/^  bind_hosts:$/,/^  port:/ { /^    - 127\.0\.0\.1$/a\\    - ${LAN_IP}
  }" /opt/AdGuardHome/AdGuardHome.yaml
  sed -i "/^  upstream_dns:$/,/^  upstream_dns_file:/ { /^    - /c\\    - 127.0.0.1:5353
  }" /opt/AdGuardHome/AdGuardHome.yaml
  sed -i 's/^  ratelimit: .*/  ratelimit: 0/' /opt/AdGuardHome/AdGuardHome.yaml
  sed -i "s|^http_proxy:.*|http_proxy: \"http://127.0.0.1:${MIXED_PORT}\"|" /opt/AdGuardHome/AdGuardHome.yaml
  chmod 0600 /opt/AdGuardHome/AdGuardHome.yaml
else
  echo "检测到现有 AdGuard Home 配置，将保留用户名、过滤规则和历史统计。"
  ADGUARD_USER="$(awk -F= '$1=="HG_ADGUARD_API_USER" {print substr($0,index($0,"=")+1)}' /etc/home-gateway.env 2>/dev/null | tail -n1)"
  ADGUARD_PASSWORD="$(awk -F= '$1=="HG_ADGUARD_API_PASSWORD" {print substr($0,index($0,"=")+1)}' /etc/home-gateway.env 2>/dev/null | tail -n1)"
  if [[ -z "${ADGUARD_USER}" || -z "${ADGUARD_PASSWORD}" ]]; then
    echo "现有 AdGuard 未保存 8088 统计凭据；DNS 过滤继续工作，但统计卡会提示接口不可用。" >&2
  fi
fi

echo "[4/6] 连接 AdGuard 与智能 DNS 分流"
set_env() {
  local key="$1" value="$2" file=/etc/home-gateway.env
  if grep -q "^${key}=" "${file}"; then
    sed -i "s|^${key}=.*|${key}=${value}|" "${file}"
  else
    printf '%s=%s\n' "${key}" "${value}" >>"${file}"
  fi
}
set_env HG_ADGUARD_DNS 127.0.0.1:53
set_env HG_ADGUARD_API_URL "http://127.0.0.1:${ADGUARD_WEB_PORT}"
if [[ -n "${ADGUARD_USER}" ]]; then
  set_env HG_ADGUARD_API_USER "${ADGUARD_USER}"
fi
if [[ -n "${ADGUARD_PASSWORD}" ]]; then
  set_env HG_ADGUARD_API_PASSWORD "${ADGUARD_PASSWORD}"
fi
set_env HG_TELEMETRY_PATH /run/home-gateway/telemetry.json
set_env HG_TAILSCALE_LAN_ROUTE "${LAN_CIDR}"
chown root:home-gateway /etc/home-gateway.env
chmod 0640 /etc/home-gateway.env

install -m 0644 "${SOURCE_DIR}/systemd/AdGuardHome.service" /etc/systemd/system/AdGuardHome.service
systemctl daemon-reload
systemctl enable --now AdGuardHome.service
sleep 1
if command -v ufw >/dev/null 2>&1 && ufw status | grep -q '^Status: active'; then
  ufw allow in on "${LAN_INTERFACE}" from "${LAN_CIDR}" to any port 53 proto udp comment 'AdGuard Home DNS' >/dev/null
  ufw allow in on "${LAN_INTERFACE}" from "${LAN_CIDR}" to any port 53 proto tcp comment 'AdGuard Home DNS' >/dev/null
fi
env HG_ADGUARD_DNS=127.0.0.1:53 PYTHONPATH=/opt/home-gateway \
  /usr/bin/python3 /opt/home-gateway/tools/apply_current_config.py

echo "[5/6] 启动实时设备与流量统计"
systemctl enable --now home-gateway-telemetry.service
systemctl restart home-gateway.service

echo "[6/6] 验证集成状态"
systemctl is-active --quiet tailscaled || echo "提醒：Tailscale 当前未运行"
systemctl is-active --quiet AdGuardHome.service
systemctl is-active --quiet home-gateway-telemetry.service
systemctl is-active --quiet home-gateway.service
curl -fsS --max-time 5 "http://127.0.0.1:${LISTEN_PORT}/" >/dev/null
echo "家庭网络集成完成：http://${LAN_IP}:${LISTEN_PORT}/#network"
echo "远程地址：$(tailscale ip -4 2>/dev/null | awk 'NR==1 {print "http://"$1":'"${LISTEN_PORT}"'"}')"
echo "如需远程访问整个家庭子网，请在 Tailscale 管理台批准 ${LAN_CIDR}。"
