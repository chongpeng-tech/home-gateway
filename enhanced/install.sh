#!/usr/bin/env bash
set -euo pipefail

if [[ ${EUID} -ne 0 ]]; then
  echo "请使用 sudo bash enhanced/install.sh 运行。" >&2
  exit 1
fi

if [[ ! -r /etc/os-release ]]; then
  echo "无法识别操作系统；此安装器仅支持 Ubuntu/Debian。" >&2
  exit 1
fi

# shellcheck disable=SC1091
. /etc/os-release
case "${ID:-}" in
  ubuntu|debian) ;;
  *)
    echo "当前系统 ${ID:-unknown} 未经过验证；仅支持 Ubuntu/Debian。" >&2
    exit 1
    ;;
esac

SOURCE_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
TOOLS_DIR=/usr/local/lib/home-gateway-v2raya
ADMIN_PORT="${HG_ADMIN_PORT:-2017}"

if [[ ! "${ADMIN_PORT}" =~ ^[0-9]+$ ]] || ((ADMIN_PORT < 1024 || ADMIN_PORT > 65535)); then
  echo "HG_ADMIN_PORT 必须是 1024 到 65535 之间的端口。" >&2
  exit 1
fi

echo "[1/7] 安装系统依赖"
apt-get update
DEBIAN_FRONTEND=noninteractive apt-get install -y ca-certificates curl gnupg nftables python3 tar

echo "[2/7] 添加 v2rayA 官方 APT 软件源"
install -d -m 0755 /etc/apt/keyrings
curl -fsSL https://apt.v2raya.org/key/public-key.asc -o /etc/apt/keyrings/v2raya.asc
chmod 0644 /etc/apt/keyrings/v2raya.asc
cat >/etc/apt/sources.list.d/v2raya.list <<'EOF'
deb [signed-by=/etc/apt/keyrings/v2raya.asc] https://apt.v2raya.org/ v2raya main
EOF

echo "[3/7] 安装 v2rayA 与 Xray 核心"
apt-get update
DEBIAN_FRONTEND=noninteractive apt-get install -y v2raya xray

echo "[4/7] 开启 Linux 路由转发"
cat >/etc/sysctl.d/90-home-gateway-v2raya.conf <<'EOF'
net.ipv4.ip_forward=1
net.ipv4.conf.all.src_valid_mark=1
net.ipv6.conf.all.forwarding=1
EOF
sysctl --system >/dev/null

echo "[5/7] 配置服务和增强工具"
install -d -m 0755 /etc/systemd/system/v2raya.service.d "${TOOLS_DIR}/profiles"
cat >/etc/systemd/system/v2raya.service.d/home-gateway.conf <<EOF
[Service]
Environment=V2RAYA_NFTABLES_SUPPORT=on
Environment=V2RAYA_ADDRESS=0.0.0.0:${ADMIN_PORT}
Restart=always
RestartSec=3
EOF
cat >/etc/default/home-gateway-v2raya <<EOF
HG_ADMIN_PORT=${ADMIN_PORT}
V2RAYA_URL=http://127.0.0.1:${ADMIN_PORT}
EOF
chmod 0644 /etc/default/home-gateway-v2raya
install -m 0644 "${SOURCE_DIR}/profiles/smart-cn-routing-a.txt" "${TOOLS_DIR}/profiles/smart-cn-routing-a.txt"
install -m 0755 "${SOURCE_DIR}/apply-smart-profile.sh" "${TOOLS_DIR}/apply-smart-profile.sh"
install -m 0755 "${SOURCE_DIR}/diagnose.sh" "${TOOLS_DIR}/diagnose.sh"
install -m 0755 "${SOURCE_DIR}/backup.sh" "${TOOLS_DIR}/backup.sh"
install -m 0755 "${SOURCE_DIR}/restore.sh" "${TOOLS_DIR}/restore.sh"
ln -sfn "${TOOLS_DIR}/apply-smart-profile.sh" /usr/local/bin/home-gateway-profile
ln -sfn "${TOOLS_DIR}/diagnose.sh" /usr/local/bin/home-gateway-diagnose
ln -sfn "${TOOLS_DIR}/backup.sh" /usr/local/bin/home-gateway-backup
ln -sfn "${TOOLS_DIR}/restore.sh" /usr/local/bin/home-gateway-restore

echo "[6/7] 启动 v2rayA"
systemctl daemon-reload
systemctl enable --now nftables.service
systemctl enable --now v2raya.service

echo "[7/7] 检查防火墙"
if command -v ufw >/dev/null 2>&1 && ufw status | grep -q '^Status: active'; then
  ufw allow from 10.0.0.0/8 to any port "${ADMIN_PORT}" proto tcp comment 'v2rayA Home Gateway'
  ufw allow from 172.16.0.0/12 to any port "${ADMIN_PORT}" proto tcp comment 'v2rayA Home Gateway'
  ufw allow from 192.168.0.0/16 to any port "${ADMIN_PORT}" proto tcp comment 'v2rayA Home Gateway'
else
  echo "提示：UFW 未启用。请确认 ${ADMIN_PORT}/tcp 只允许可信局域网访问。"
fi

LAN_IP="$(hostname -I 2>/dev/null | tr ' ' '\n' | awk '/^(10\.|192\.168\.|172\.(1[6-9]|2[0-9]|3[01])\.)/{print; exit}')"
if [[ -z "${LAN_IP}" ]]; then
  LAN_IP="$(hostname -I 2>/dev/null | awk '{print $1}')"
fi

echo
echo "安装完成。"
echo "管理地址：http://${LAN_IP:-服务器局域网IP}:${ADMIN_PORT}"
echo "首次打开时请创建管理员账号，然后导入你有权使用的节点/订阅。"
echo "完成首次设置后运行：sudo home-gateway-profile"
echo "系统诊断：sudo home-gateway-diagnose"
echo
echo "不要把 ${ADMIN_PORT} 端口映射到公网。给这台服务器配置固定局域网 IP 后再修改家庭 DHCP 网关。"
