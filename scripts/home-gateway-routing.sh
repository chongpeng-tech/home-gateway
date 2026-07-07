#!/usr/bin/env bash
set -euo pipefail

INPUT_CHAIN=HG-SINGBOX-IN
FORWARD_CHAIN=HG-SINGBOX-FWD
IPT=(iptables -w 5)

remove_jump() {
  local parent=$1 child=$2
  while "${IPT[@]}" -C "${parent}" -j "${child}" 2>/dev/null; do
    "${IPT[@]}" -D "${parent}" -j "${child}"
  done
}

clear_rules() {
  remove_jump ufw-before-input "${INPUT_CHAIN}"
  remove_jump ufw-before-forward "${FORWARD_CHAIN}"
  "${IPT[@]}" -F "${INPUT_CHAIN}" 2>/dev/null || true
  "${IPT[@]}" -X "${INPUT_CHAIN}" 2>/dev/null || true
  "${IPT[@]}" -F "${FORWARD_CHAIN}" 2>/dev/null || true
  "${IPT[@]}" -X "${FORWARD_CHAIN}" 2>/dev/null || true
  nft delete table inet home_gateway 2>/dev/null || true
}

if [[ ${1:-} == "--clear" ]]; then
  clear_rules
  exit 0
fi

redirect_port=""
for _ in $(seq 1 100); do
  redirect_port="$(nft -n list table inet sing-box 2>/dev/null | sed -n 's/.*redirect to :\([0-9][0-9]*\).*/\1/p' | head -n 1)"
  [[ -n "${redirect_port}" ]] && break
  sleep 0.1
done

if [[ ! ${redirect_port} =~ ^[0-9]+$ ]] || ((redirect_port < 1024 || redirect_port > 65535)); then
  echo "无法识别 sing-box 自动重定向端口" >&2
  exit 1
fi

clear_rules
if ! "${IPT[@]}" -nL ufw-before-input >/dev/null 2>&1; then
  exit 0
fi

"${IPT[@]}" -N "${INPUT_CHAIN}"
"${IPT[@]}" -N "${FORWARD_CHAIN}"
"${IPT[@]}" -A "${INPUT_CHAIN}" -m mark --mark 0x2024/0xffffffff -j ACCEPT
for cidr in 10.0.0.0/8 172.16.0.0/12 192.168.0.0/16; do
  "${IPT[@]}" -A "${INPUT_CHAIN}" -s "${cidr}" -p tcp --dport "${redirect_port}" -j ACCEPT
  "${IPT[@]}" -A "${FORWARD_CHAIN}" -s "${cidr}" -o hg-tun0 -j ACCEPT
  "${IPT[@]}" -A "${FORWARD_CHAIN}" -i hg-tun0 -d "${cidr}" -j ACCEPT
done
"${IPT[@]}" -I ufw-before-input 1 -j "${INPUT_CHAIN}"
"${IPT[@]}" -I ufw-before-forward 1 -j "${FORWARD_CHAIN}"
