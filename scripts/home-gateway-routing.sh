#!/usr/bin/env bash
# Managed by Home Gateway
set -euo pipefail
PATH=/usr/sbin:/usr/bin:/sbin:/bin
export PATH

INPUT_CHAIN=HG-SINGBOX-IN
FORWARD_CHAIN=HG-SINGBOX-FWD
RULE_MARKER=home-gateway-routing-v1
IPT=(iptables -w 5)

assert_owned_rules() {
  iptables-save -t filter | /usr/bin/python3 /usr/local/libexec/home-gateway-routing-rules
}

remove_jump() {
  local parent="$1" child="$2"
  while "${IPT[@]}" -C "${parent}" -m comment --comment "${RULE_MARKER}" -j "${child}" 2>/dev/null; do
    "${IPT[@]}" -D "${parent}" -m comment --comment "${RULE_MARKER}" -j "${child}"
  done
}

clear_rules() {
  assert_owned_rules || {
    echo "同名 iptables 规则不属于 Home Gateway，已拒绝删除。" >&2
    return 1
  }
  remove_jump ufw-before-input "${INPUT_CHAIN}"
  remove_jump ufw-before-forward "${FORWARD_CHAIN}"
  "${IPT[@]}" -F "${INPUT_CHAIN}" 2>/dev/null || true
  "${IPT[@]}" -X "${INPUT_CHAIN}" 2>/dev/null || true
  "${IPT[@]}" -F "${FORWARD_CHAIN}" 2>/dev/null || true
  "${IPT[@]}" -X "${FORWARD_CHAIN}" 2>/dev/null || true
}

if [[ ${1:-} == "--clear" ]]; then
  clear_rules
  exit 0
fi

LAN_INTERFACE="${HG_LAN_INTERFACE:-}"
LAN_CIDR="${HG_LAN_CIDR:-}"
if [[ ! "${LAN_INTERFACE}" =~ ^[A-Za-z0-9_.:-]{1,32}$ || ! -e "/sys/class/net/${LAN_INTERFACE}" ]]; then
  echo "HG_LAN_INTERFACE 无效或网卡不存在" >&2
  exit 1
fi
LAN_ADDRESS="$(ip -4 -o address show dev "${LAN_INTERFACE}" scope global | awk 'NR==1 {print $4}')"
if [[ -z "${LAN_ADDRESS}" ]]; then
  echo "LAN 网卡没有可用 IPv4 地址" >&2
  exit 1
fi
LAN_CIDR="$(/usr/bin/python3 - "${LAN_ADDRESS}" "${LAN_CIDR}" <<'PY'
import ipaddress
import sys

interface = ipaddress.ip_interface(sys.argv[1])
network = ipaddress.ip_network(sys.argv[2], strict=False)
if network.version != 4 or network.prefixlen < 16 or interface.ip not in network:
    raise SystemExit("LAN CIDR 与网卡地址不匹配")
private_ranges = tuple(map(ipaddress.ip_network, ("10.0.0.0/8", "172.16.0.0/12", "192.168.0.0/16")))
if not any(network.subnet_of(private) for private in private_ranges):
    raise SystemExit("LAN CIDR 必须完全位于 RFC1918 私有网段")
print(network)
PY
)"

NFT_DOCUMENT="$(nft -j list table inet sing-box 2>/dev/null)" || {
  echo "无法读取 sing-box nftables 规则" >&2
  exit 1
}
redirect_port="$(printf '%s' "${NFT_DOCUMENT}" | /usr/bin/python3 -c '
import json
import sys

document = json.load(sys.stdin)
ports = set()

def add_port(value):
    if isinstance(value, int):
        ports.add(value)
    elif isinstance(value, str) and value.isascii() and value.isdigit():
        ports.add(int(value))

def walk(value):
    if isinstance(value, dict):
        redirect = value.get("redirect")
        if isinstance(redirect, dict):
            add_port(redirect.get("port"))
        else:
            add_port(redirect)
        for child in value.values():
            walk(child)
    elif isinstance(value, list):
        for child in value:
            walk(child)

walk(document)
valid = sorted(port for port in ports if 1024 <= port <= 65535)
if len(valid) != 1:
    raise SystemExit("sing-box nftables 规则中没有唯一的安全 redirect 端口")
print(valid[0])
')" || {
  echo "无法从结构化 nftables 规则识别 sing-box redirect 端口" >&2
  exit 1
}

clear_rules
if ! "${IPT[@]}" -nL ufw-before-input >/dev/null 2>&1 || \
   ! "${IPT[@]}" -nL ufw-before-forward >/dev/null 2>&1; then
  exit 0
fi

rollback_rules() {
  trap - ERR
  clear_rules
}
trap rollback_rules ERR

"${IPT[@]}" -N "${INPUT_CHAIN}"
"${IPT[@]}" -N "${FORWARD_CHAIN}"
"${IPT[@]}" -A "${INPUT_CHAIN}" -i "${LAN_INTERFACE}" -s "${LAN_CIDR}" \
  -m mark --mark 0x2024/0xffffffff -m conntrack --ctstate NEW,ESTABLISHED \
  -m comment --comment "${RULE_MARKER}" -j ACCEPT
"${IPT[@]}" -A "${INPUT_CHAIN}" -i "${LAN_INTERFACE}" -s "${LAN_CIDR}" \
  -p tcp --dport "${redirect_port}" -m conntrack --ctstate NEW,ESTABLISHED \
  -m comment --comment "${RULE_MARKER}" -j ACCEPT
"${IPT[@]}" -A "${FORWARD_CHAIN}" -i "${LAN_INTERFACE}" -s "${LAN_CIDR}" -o hg-tun0 \
  -m conntrack --ctstate NEW,ESTABLISHED -m comment --comment "${RULE_MARKER}" -j ACCEPT
"${IPT[@]}" -A "${FORWARD_CHAIN}" -i hg-tun0 -o "${LAN_INTERFACE}" -d "${LAN_CIDR}" \
  -m conntrack --ctstate ESTABLISHED,RELATED -m comment --comment "${RULE_MARKER}" -j ACCEPT
"${IPT[@]}" -I ufw-before-input 1 -m comment --comment "${RULE_MARKER}" -j "${INPUT_CHAIN}"
"${IPT[@]}" -I ufw-before-forward 1 -m comment --comment "${RULE_MARKER}" -j "${FORWARD_CHAIN}"

trap - ERR
