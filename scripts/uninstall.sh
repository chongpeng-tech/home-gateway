#!/usr/bin/env bash
set -euo pipefail
if [[ ${EUID} -ne 0 ]]; then echo "请使用 sudo 运行" >&2; exit 1; fi
systemctl disable --now home-gateway.service 2>/dev/null || true
systemctl disable --now home-gateway-subscription.path 2>/dev/null || true
rm -f /etc/systemd/system/home-gateway.service /etc/systemd/system/home-gateway-subscription.service /etc/systemd/system/home-gateway-subscription.path
rm -f /usr/local/libexec/home-gateway-subscription-import /etc/home-gateway.env /etc/sysctl.d/90-home-gateway.conf /etc/polkit-1/rules.d/49-home-gateway.rules
rm -rf /run/home-gateway-subscription
rm -rf /opt/home-gateway
systemctl daemon-reload
echo "管理服务已移除。用户配置与 home-gateway 系统账号保留，sing-box 也未卸载。"
