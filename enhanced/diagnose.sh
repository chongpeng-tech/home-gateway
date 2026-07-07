#!/usr/bin/env bash
set -uo pipefail

if [[ -r /etc/default/home-gateway-v2raya ]]; then
  # shellcheck disable=SC1091
  . /etc/default/home-gateway-v2raya
fi
ADMIN_PORT="${HG_ADMIN_PORT:-2017}"
FAILURES=0

ok() { printf '  [通过] %s\n' "$1"; }
warn() { printf '  [注意] %s\n' "$1"; }
fail() { printf '  [失败] %s\n' "$1"; FAILURES=$((FAILURES + 1)); }

echo "家庭软路由诊断"
echo

if systemctl is-active --quiet v2raya.service; then
  ok "v2rayA 服务正在运行"
else
  fail "v2rayA 服务未运行；查看：journalctl -u v2raya -n 100"
fi

if command -v xray >/dev/null 2>&1 || command -v v2ray >/dev/null 2>&1 || command -v v2raya_core >/dev/null 2>&1; then
  ok "代理核心已安装"
else
  fail "未找到 Xray/V2Ray 核心"
fi

if [[ "$(cat /proc/sys/net/ipv4/ip_forward 2>/dev/null)" == "1" ]]; then
  ok "IPv4 转发已开启"
else
  fail "IPv4 转发未开启"
fi

if command -v nft >/dev/null 2>&1; then
  ok "nftables 可用"
else
  fail "nftables 未安装"
fi

if command -v ss >/dev/null 2>&1 && ss -ltnH | awk '{print $4}' | grep -Eq "[:.]${ADMIN_PORT}$"; then
  ok "管理端口 ${ADMIN_PORT}/tcp 正在监听"
else
  warn "未检测到管理端口 ${ADMIN_PORT}/tcp；如果使用了自定义端口，请设置 HG_ADMIN_PORT"
fi

if curl -fsS --connect-timeout 3 --max-time 5 "http://127.0.0.1:${ADMIN_PORT}/api/version" >/dev/null; then
  ok "本机 Web API 可访问"
else
  fail "本机 Web API 不可访问"
fi

DEFAULT_ROUTE="$(ip -4 route show default 2>/dev/null | head -n 1)"
if [[ -n "${DEFAULT_ROUTE}" ]]; then
  ok "默认路由：${DEFAULT_ROUTE}"
else
  fail "没有 IPv4 默认路由"
fi

LAN_IPS="$(hostname -I 2>/dev/null || true)"
if [[ -n "${LAN_IPS}" ]]; then
  ok "服务器地址：${LAN_IPS}"
else
  warn "未取得服务器局域网地址"
fi

if command -v ufw >/dev/null 2>&1 && ufw status 2>/dev/null | grep -q '^Status: active'; then
  ok "UFW 已启用；请确认管理端口仅向局域网放行"
else
  warn "UFW 未启用；切勿把管理端口映射到公网"
fi

echo
if ((FAILURES == 0)); then
  echo "基础检查通过。节点是否可用仍需在 v2rayA 页面中连接并测试延迟。"
else
  echo "发现 ${FAILURES} 项故障。"
  exit 1
fi
