#!/usr/bin/env bash
set -euo pipefail

if [[ -r /etc/default/home-gateway-v2raya ]]; then
  # shellcheck disable=SC1091
  . /etc/default/home-gateway-v2raya
fi
BASE_URL="${1:-${V2RAYA_URL:-http://127.0.0.1:2017}}"
SCRIPT_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
PROFILE="${HG_ROUTING_PROFILE:-${SCRIPT_DIR}/profiles/smart-cn-routing-a.txt}"

if ! command -v curl >/dev/null 2>&1; then
  echo "缺少命令：curl" >&2
  exit 1
fi
if command -v python3 >/dev/null 2>&1 && python3 -c '' >/dev/null 2>&1; then
  PYTHON_BIN=python3
elif command -v python >/dev/null 2>&1 && python -c '' >/dev/null 2>&1; then
  PYTHON_BIN=python
else
  echo "缺少命令：python3" >&2
  exit 1
fi
if [[ ! -r "${PROFILE}" ]]; then
  echo "找不到分流预设：${PROFILE}" >&2
  exit 1
fi

TMP_DIR="$(mktemp -d)"
trap 'rm -rf "${TMP_DIR}"' EXIT
chmod 0700 "${TMP_DIR}"

read -r -p "v2rayA 管理员用户名：" USERNAME
read -r -s -p "v2rayA 管理员密码：" PASSWORD
echo

printf '%s\0%s\0' "${USERNAME}" "${PASSWORD}" | "${PYTHON_BIN}" -c '
import json
import sys
parts = sys.stdin.buffer.read().split(b"\0")
with open(sys.argv[1], "w", encoding="utf-8") as handle:
    json.dump({"username": parts[0].decode(), "password": parts[1].decode()}, handle)
' "${TMP_DIR}/login.json"
unset PASSWORD
chmod 0600 "${TMP_DIR}/login.json"

curl -fsS --connect-timeout 5 --max-time 20 \
  -H 'Content-Type: application/json' \
  --data-binary "@${TMP_DIR}/login.json" \
  "${BASE_URL%/}/api/login" >"${TMP_DIR}/login-response.json"

TOKEN="$("${PYTHON_BIN}" - "${TMP_DIR}/login-response.json" <<'PY'
import json
import sys
with open(sys.argv[1], encoding="utf-8") as handle:
    value = json.load(handle)
if value.get("code") != "SUCCESS" or not value.get("data", {}).get("token"):
    raise SystemExit(value.get("message") or "登录失败")
print(value["data"]["token"])
PY
)"

curl -fsS --connect-timeout 5 --max-time 20 \
  -H "Authorization: ${TOKEN}" \
  "${BASE_URL%/}/api/setting" >"${TMP_DIR}/setting-response.json"

"${PYTHON_BIN}" - "${TMP_DIR}/setting-response.json" "${TMP_DIR}/setting.json" <<'PY'
import json
import sys
with open(sys.argv[1], encoding="utf-8") as handle:
    response = json.load(handle)
if response.get("code") != "SUCCESS":
    raise SystemExit(response.get("message") or "读取设置失败")
setting = response["data"]["setting"]
setting.update({
    "transparent": "pac",
    "transparentType": "tproxy",
    "ipforward": True,
    "portSharing": False,
    "routeOnly": False,
    "pacMode": "routingA",
    "inboundSniffing": "http,tls,quic",
    "proxyModeWhenSubscribe": "pac",
    "subscriptionAutoUpdateMode": "auto_update_at_intervals",
    "subscriptionAutoUpdateIntervalHour": 24,
    "logLevel": "info",
})
with open(sys.argv[2], "w", encoding="utf-8") as handle:
    json.dump(setting, handle, ensure_ascii=False)
PY

"${PYTHON_BIN}" - "${PROFILE}" "${TMP_DIR}/routing.json" <<'PY'
import json
import sys
with open(sys.argv[1], encoding="utf-8") as handle:
    routing = handle.read()
with open(sys.argv[2], "w", encoding="utf-8") as handle:
    json.dump({"routingA": routing}, handle, ensure_ascii=False)
PY

curl -fsS --connect-timeout 5 --max-time 30 \
  -X PUT -H 'Content-Type: application/json' -H "Authorization: ${TOKEN}" \
  --data-binary "@${TMP_DIR}/routing.json" \
  "${BASE_URL%/}/api/routingA" >"${TMP_DIR}/routing-response.json"

"${PYTHON_BIN}" - "${TMP_DIR}/routing-response.json" <<'PY'
import json
import sys
with open(sys.argv[1], encoding="utf-8") as handle:
    response = json.load(handle)
if response.get("code") != "SUCCESS":
    raise SystemExit(response.get("message") or "写入分流规则失败")
PY

curl -fsS --connect-timeout 5 --max-time 60 \
  -X PUT -H 'Content-Type: application/json' -H "Authorization: ${TOKEN}" \
  --data-binary "@${TMP_DIR}/setting.json" \
  "${BASE_URL%/}/api/setting" >"${TMP_DIR}/apply-response.json"

"${PYTHON_BIN}" - "${TMP_DIR}/apply-response.json" <<'PY'
import json
import sys
with open(sys.argv[1], encoding="utf-8") as handle:
    response = json.load(handle)
if response.get("code") != "SUCCESS":
    raise SystemExit(response.get("message") or "应用设置失败")
PY

echo "家庭智能分流已应用：大陆域名/IP 直连，其他流量默认代理，TProxy 与 IP 转发已开启。"
echo "请回到 Web 页面选择节点并点击启动，然后运行 home-gateway-diagnose。"
