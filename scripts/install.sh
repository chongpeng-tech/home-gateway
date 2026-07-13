#!/usr/bin/env bash
set -euo pipefail
umask 077
PATH=/usr/sbin:/usr/bin:/sbin:/bin
export PATH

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
SYSTEM_STATE_DIR=/var/lib/home-gateway-system
OWNERSHIP_STATE_PATH=${SYSTEM_STATE_DIR}/ownership-before-install.json
WIFI_MODE_STATUS_DIR=/var/lib/home-gateway-status
WIFI_MODE_MARKER_PATH=${WIFI_MODE_STATUS_DIR}/wifi-mode.json
APT_UPDATED=0
APT_BOOTSTRAP_COMPLETE=1
APT_BACKUP_DIR=""
APT_BACKUP_READY=0
SINGBOX_PACKAGE_WAS_INSTALLED=0
SINGBOX_PACKAGE_INSTALLED_BY_US=0
APT_MANAGED_PATHS=(
  /etc/apt/keyrings/sagernet.gpg
  /etc/apt/sources.list.d/sagernet.sources
  /etc/apt/preferences.d/home-gateway-sing-box
)

apt_bootstrap_cleanup() {
  [[ ${APT_BOOTSTRAP_COMPLETE:-1} -eq 1 ]] && return
  set +e
  if [[ ${SINGBOX_PACKAGE_INSTALLED_BY_US:-0} -eq 1 ]]; then
    systemctl stop sing-box.service >/dev/null 2>&1 || true
    DEBIAN_FRONTEND=noninteractive apt-get remove -y sing-box >/dev/null 2>&1 || \
      echo "sing-box 安装回滚失败；软件包仍保留，请人工检查。" >&2
  fi
  for temporary in "${SAGERNET_KEY_TEMP:-}" "${SAGERNET_KEYRING_TEMP:-}" \
      "${SAGERNET_SOURCE_TEMP:-}" "${SAGERNET_PREFERENCES_TEMP:-}"; do
    [[ -z "${temporary}" ]] && continue
    case "${temporary}" in
      /etc/apt/keyrings/.sagernet.*|/etc/apt/sources.list.d/.sagernet.sources.*|/etc/apt/preferences.d/.home-gateway-sing-box.*)
        rm -f -- "${temporary}" 2>/dev/null || true
        ;;
    esac
  done
  if [[ "${SAGERNET_GNUPG_HOME:-}" == /etc/apt/keyrings/.sagernet-gnupg.* && \
        -d "${SAGERNET_GNUPG_HOME:-}" && ! -L "${SAGERNET_GNUPG_HOME:-}" ]]; then
    rm -rf -- "${SAGERNET_GNUPG_HOME}"
  fi
  if [[ "${APT_BACKUP_DIR:-}" == /var/backups/.home-gateway-apt.* && \
        -d "${APT_BACKUP_DIR:-}" && ! -L "${APT_BACKUP_DIR:-}" ]]; then
    if [[ ${APT_BACKUP_READY:-0} -eq 1 ]]; then
      for managed_path in "${APT_MANAGED_PATHS[@]}"; do
        rm -f -- "${managed_path}"
        backup_target="${APT_BACKUP_DIR}/root${managed_path}"
        if [[ -f "${backup_target}" && ! -L "${backup_target}" ]]; then
          install -d -m 0755 "$(dirname -- "${managed_path}")"
          cp -a -- "${backup_target}" "${managed_path}"
        fi
      done
    fi
    rm -rf -- "${APT_BACKUP_DIR}"
  fi
}

if [[ ! -x /usr/bin/python3 ]]; then
  apt-get update
  APT_UPDATED=1
  DEBIAN_FRONTEND=noninteractive apt-get install -y python3
fi
if ! /usr/bin/python3 -c 'import sys; raise SystemExit(0 if sys.version_info >= (3, 10) else 1)'; then
  echo "Home Gateway 需要 Python 3.10 或更高版本；请使用 Ubuntu 22.04/24.04 或 Debian 12+。" >&2
  exit 1
fi
if [[ ! -d /run/systemd/system ]] || ! command -v systemctl >/dev/null 2>&1; then
  echo "Home Gateway 需要以 systemd 作为系统服务管理器。" >&2
  exit 1
fi

validate_existing_env() {
  [[ ! -e "${ENV_PATH}" ]] && return 1
  if [[ -L "${ENV_PATH}" || ! -f "${ENV_PATH}" ]]; then
    echo "${ENV_PATH} 必须是普通文件，不能是符号链接。" >&2
    exit 1
  fi
  local owner group mode numeric_mode size gateway_gid
  owner="$(stat -c '%u' "${ENV_PATH}")"
  group="$(stat -c '%g' "${ENV_PATH}")"
  mode="$(stat -c '%a' "${ENV_PATH}")"
  size="$(stat -c '%s' "${ENV_PATH}")"
  numeric_mode=$((8#${mode}))
  gateway_gid="$(getent group home-gateway 2>/dev/null | cut -d: -f3 || true)"
  if [[ "${owner}" != "0" || $((numeric_mode & 8#037)) -ne 0 || ${size} -gt 1048576 ]] || \
     { ((numeric_mode & 8#040)) && [[ -z "${gateway_gid}" || "${group}" != "${gateway_gid}" ]]; }; then
    echo "${ENV_PATH} 的属主、权限或大小不安全；只接受 root 私有文件，或 root:home-gateway 0640。" >&2
    exit 1
  fi
  return 0
}

read_env_value() {
  local key="$1"
  /usr/bin/python3 - "${ENV_PATH}" "${key}" <<'PY'
import re
import shlex
import sys
from pathlib import Path

path = Path(sys.argv[1])
key = sys.argv[2]
pattern = re.compile(rf"^[ \t]*{re.escape(key)}[ \t]*=(.*)$")
for line in path.read_text(encoding="utf-8", errors="strict").splitlines():
    match = pattern.match(line)
    if not match:
        continue
    lexer = shlex.shlex(match.group(1), posix=True)
    lexer.whitespace_split = True
    lexer.commenters = ""
    try:
        parts = list(lexer)
    except ValueError as exc:
        raise SystemExit(f"invalid {key}: {exc}")
    value = " ".join(parts)
    if len(value) > 65536 or any(ord(char) < 32 for char in value):
        raise SystemExit(f"invalid {key}")
    print(value, end="")
    raise SystemExit(0)
raise SystemExit(3)
PY
}

resolve_setting() {
  local key="$1" default="$2" existing
  if [[ -v "${key}" ]]; then
    printf '%s' "${!key}"
  elif [[ -r "${ENV_PATH}" ]] && existing="$(read_env_value "${key}")"; then
    printf '%s' "${existing}"
  else
    printf '%s' "${default}"
  fi
}

if validate_existing_env; then
  echo "检测到已有 ${ENV_PATH}，将按白名单安全读取可复用配置并创建脱敏备份。"
fi

LISTEN_HOST="$(resolve_setting HG_LISTEN_HOST 0.0.0.0)"
LISTEN_PORT="$(resolve_setting HG_LISTEN_PORT 8088)"
MAX_WORKERS="$(resolve_setting HG_MAX_WORKERS 12)"
STATUS_CACHE_TTL="$(resolve_setting HG_STATUS_CACHE_TTL 3)"
SECURE_COOKIE="$(resolve_setting HG_SECURE_COOKIE 0)"
ALLOWED_HOSTS="$(resolve_setting HG_ALLOWED_HOSTS '')"
STATE_PATH="$(resolve_setting HG_STATE_PATH /var/lib/home-gateway/config.json)"
SINGBOX_CONFIG="$(resolve_setting HG_SINGBOX_CONFIG /etc/sing-box/config.json)"
CLASH_API_URL="$(resolve_setting HG_CLASH_API_URL http://127.0.0.1:9999)"
CLASH_API_SECRET="$(resolve_setting HG_CLASH_API_SECRET '')"
ADGUARD_DNS="$(resolve_setting HG_ADGUARD_DNS '')"
ADGUARD_API_URL="$(resolve_setting HG_ADGUARD_API_URL '')"
ADGUARD_API_USER="$(resolve_setting HG_ADGUARD_API_USER '')"
ADGUARD_API_PASSWORD="$(resolve_setting HG_ADGUARD_API_PASSWORD '')"
TELEMETRY_PATH="$(resolve_setting HG_TELEMETRY_PATH '')"
TAILSCALE_LAN_ROUTE="$(resolve_setting HG_TAILSCALE_LAN_ROUTE '')"

STATE_PATH="$(/usr/bin/python3 - "${STATE_PATH}" /var/lib/home-gateway <<'PY'
import os
import sys
from pathlib import Path

candidate = Path(os.path.normpath(sys.argv[1]))
base = Path(sys.argv[2])
if not candidate.is_absolute() or candidate.parent != base:
    raise SystemExit("HG_STATE_PATH 必须是 /var/lib/home-gateway 下的直接文件")
for path in (base, candidate.parent, candidate):
    current = Path(path.anchor)
    for part in path.parts[1:]:
        current /= part
        if current.exists() or current.is_symlink():
            if current.is_symlink():
                raise SystemExit(f"受管路径不能包含符号链接：{current}")
resolved_base = base.resolve(strict=False)
resolved = candidate.resolve(strict=False)
try:
    resolved.relative_to(resolved_base)
except ValueError as exc:
    raise SystemExit("HG_STATE_PATH 逃逸出受管目录") from exc
print(candidate)
PY
)"
SINGBOX_CONFIG="$(/usr/bin/python3 - "${SINGBOX_CONFIG}" /etc/sing-box <<'PY'
import os
import sys
from pathlib import Path

candidate = Path(os.path.normpath(sys.argv[1]))
base = Path(sys.argv[2])
if candidate != base / "config.json":
    raise SystemExit("HG_SINGBOX_CONFIG 当前只允许 /etc/sing-box/config.json")
for path in (base, candidate.parent, candidate):
    current = Path(path.anchor)
    for part in path.parts[1:]:
        current /= part
        if current.exists() or current.is_symlink():
            if current.is_symlink():
                raise SystemExit(f"受管路径不能包含符号链接：{current}")
resolved_base = base.resolve(strict=False)
resolved = candidate.resolve(strict=False)
try:
    resolved.relative_to(resolved_base)
except ValueError as exc:
    raise SystemExit("HG_SINGBOX_CONFIG 逃逸出受管目录") from exc
print(candidate)
PY
)"

STATE_EXISTS=0
if [[ -L "${STATE_PATH}" ]]; then
  echo "HG_STATE_PATH 不能指向符号链接。" >&2
  exit 1
elif [[ -e "${STATE_PATH}" ]]; then
  if [[ ! -f "${STATE_PATH}" || ! -s "${STATE_PATH}" ]]; then
    echo "已有 HG_STATE_PATH 不是有效的非空普通文件，请先恢复备份。" >&2
    exit 1
  fi
  STATE_EXISTS=1
fi

ADMIN_PASSWORD=""
if [[ ${STATE_EXISTS} -eq 0 ]]; then
  if [[ -v HG_ADMIN_PASSWORD && -n "${HG_ADMIN_PASSWORD}" ]]; then
    ADMIN_PASSWORD="${HG_ADMIN_PASSWORD}"
  else
    ADMIN_PASSWORD="$(tr -dc 'A-Za-z0-9' </dev/urandom | head -c 20 || true)"
  fi
elif [[ -v HG_ADMIN_PASSWORD && -n "${HG_ADMIN_PASSWORD}" ]]; then
  echo "检测到已有状态文件；HG_ADMIN_PASSWORD 不会覆盖现有密码，请登录网页修改或使用密码重置流程。" >&2
fi
if [[ ! "${LISTEN_PORT}" =~ ^[0-9]+$ ]] || ((LISTEN_PORT < 1024 || LISTEN_PORT > 65535)); then
  echo "HG_LISTEN_PORT 必须在 1024–65535 之间。" >&2
  exit 1
fi
if [[ ! "${MAX_WORKERS}" =~ ^[0-9]+$ ]] || ((MAX_WORKERS < 8 || MAX_WORKERS > 64)); then
  echo "HG_MAX_WORKERS 必须在 8–64 之间；J4125 推荐 12。" >&2
  exit 1
fi
if [[ ${STATE_EXISTS} -eq 0 && (${#ADMIN_PASSWORD} -lt 12 || ${#ADMIN_PASSWORD} -gt 256) ]]; then
  echo "HG_ADMIN_PASSWORD 需要 12–256 个字符。" >&2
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
for value in "${ADMIN_PASSWORD}" "${LISTEN_HOST}" "${STATE_PATH}" "${SINGBOX_CONFIG}" "${CLASH_API_URL}" "${CLASH_API_SECRET}" \
  "${ADGUARD_DNS}" "${ADGUARD_API_URL}" "${ADGUARD_API_USER}" "${ADGUARD_API_PASSWORD}" "${TELEMETRY_PATH}" "${TAILSCALE_LAN_ROUTE}"; do
  if [[ "${value}" == *$'\n'* || "${value}" == *$'\r'* ]]; then
    echo "环境变量不能包含换行符。" >&2
    exit 1
  fi
done
if [[ ${#ALLOWED_HOSTS} -gt 8192 || "${ALLOWED_HOSTS}" == *$'\n'* || "${ALLOWED_HOSTS}" == *$'\r'* ]]; then
  echo "HG_ALLOWED_HOSTS 过长或包含换行符。" >&2
  exit 1
fi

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
if [[ ${APT_UPDATED} -eq 0 ]]; then
  apt-get update
fi
DEBIAN_FRONTEND=noninteractive apt-get install -y ca-certificates curl gnupg iproute2 iptables nftables polkitd procps python3 util-linux

MAINTENANCE_LOCK=/run/lock/home-gateway-maintenance.lock
if [[ -L "${MAINTENANCE_LOCK}" || ( -e "${MAINTENANCE_LOCK}" && ! -f "${MAINTENANCE_LOCK}" ) ]]; then
  echo "维护锁必须是普通文件且不能是符号链接：${MAINTENANCE_LOCK}" >&2
  exit 1
fi
if [[ ! -e "${MAINTENANCE_LOCK}" ]]; then
  install -o root -g root -m 0600 /dev/null "${MAINTENANCE_LOCK}"
fi
lock_owner="$(stat -c '%u' "${MAINTENANCE_LOCK}")"
lock_mode="$((8#$(stat -c '%a' "${MAINTENANCE_LOCK}")))"
if [[ "${lock_owner}" != "0" || $((lock_mode & 8#022)) -ne 0 ]]; then
  echo "维护锁的属主或权限不安全。" >&2
  exit 1
fi
exec 9<>"${MAINTENANCE_LOCK}"
/usr/bin/flock -n 9 || { echo "另一个安装、集成或卸载任务正在运行。" >&2; exit 1; }

# A core upgrade may adopt an already configured dedicated hotspot, but it must
# never invent a radio, SSID or passphrase on a new machine.  Treat a partial
# setup as administrator-owned evidence and leave it untouched.
WIFI_UPGRADE=0
WIFI_ENV_PATH=/etc/home-gateway-wifi.env
WIFI_CONFIG_DIR=/etc/home-gateway-wifi
WIFI_HOSTAPD_CONFIG=${WIFI_CONFIG_DIR}/hostapd.conf
WIFI_DNSMASQ_CONFIG=${WIFI_CONFIG_DIR}/dnsmasq.conf
WIFI_EXISTING_PATHS=("${WIFI_ENV_PATH}" "${WIFI_HOSTAPD_CONFIG}" "${WIFI_DNSMASQ_CONFIG}")
WIFI_EXISTING_COUNT=0
for wifi_config_path in "${WIFI_EXISTING_PATHS[@]}"; do
  if [[ -e "${wifi_config_path}" || -L "${wifi_config_path}" ]]; then
    WIFI_EXISTING_COUNT=$((WIFI_EXISTING_COUNT + 1))
  fi
done
if [[ ${WIFI_EXISTING_COUNT} -eq ${#WIFI_EXISTING_PATHS[@]} ]]; then
  /usr/bin/python3 - "${WIFI_ENV_PATH}" "${WIFI_HOSTAPD_CONFIG}" "${WIFI_DNSMASQ_CONFIG}" <<'PY'
import os
import stat
import sys

config_directory = os.lstat(os.path.dirname(sys.argv[2]))
if not stat.S_ISDIR(config_directory.st_mode) or config_directory.st_uid != 0 \
        or config_directory.st_mode & 0o022:
    raise SystemExit("Wi-Fi 配置目录必须是真实、root 所有且不可由组或其他用户写入")
for index, path in enumerate(sys.argv[1:]):
    metadata = os.lstat(path)
    if not stat.S_ISREG(metadata.st_mode) or metadata.st_uid != 0 or metadata.st_nlink != 1:
        raise SystemExit(f"Wi-Fi 配置必须是 root 所有的单链接普通文件：{path}")
    if metadata.st_mode & 0o022 or metadata.st_size > 1024 * 1024:
        raise SystemExit(f"Wi-Fi 配置权限或大小不安全：{path}")
    # The environment and hostapd files can contain the ownership token or PSK.
    if index < 2 and metadata.st_mode & 0o007:
        raise SystemExit(f"Wi-Fi 私密配置不能由其他用户读取：{path}")
PY
  /usr/bin/python3 - "${SOURCE_DIR}/scripts/home-gateway-wifi.py" <<'PY'
import importlib.util
import sys

spec = importlib.util.spec_from_file_location("home_gateway_wifi_upgrade", sys.argv[1])
if spec is None or spec.loader is None:
    raise SystemExit("无法加载 Wi-Fi 配置校验助手")
module = importlib.util.module_from_spec(spec)
spec.loader.exec_module(module)
module.load_config()
PY
  WIFI_UPGRADE=1
  echo "检测到完整的专用 Wi-Fi 配置；将只升级已有热点组件，不会改写 MAC、SSID 或密码。"
elif [[ ${WIFI_EXISTING_COUNT} -gt 0 ]]; then
  echo "检测到不完整的专用 Wi-Fi 配置；已原样保留，并跳过热点组件升级。" >&2
fi

if [[ ${WIFI_UPGRADE} -eq 1 ]]; then
  WIFI_DEPENDENCIES=()
  [[ -x /usr/sbin/hostapd ]] || WIFI_DEPENDENCIES+=(hostapd)
  [[ -x /usr/sbin/dnsmasq ]] || WIFI_DEPENDENCIES+=(dnsmasq-base)
  [[ -x /usr/sbin/iw ]] || WIFI_DEPENDENCIES+=(iw)
  HOSTAPD_DEFAULT_WAS_ACTIVE=0
  HOSTAPD_DEFAULT_WAS_ENABLED=0
  systemctl is-active --quiet hostapd.service 2>/dev/null && HOSTAPD_DEFAULT_WAS_ACTIVE=1
  systemctl is-enabled --quiet hostapd.service 2>/dev/null && HOSTAPD_DEFAULT_WAS_ENABLED=1
  if [[ ${#WIFI_DEPENDENCIES[@]} -gt 0 ]]; then
    # dnsmasq-base provides only the binary, avoiding a second machine-wide DNS
    # daemon.  The distribution hostapd unit is restored to its prior state;
    # only the dedicated Home Gateway unit may own the configured USB radio.
    DEBIAN_FRONTEND=noninteractive apt-get install -y --no-install-recommends "${WIFI_DEPENDENCIES[@]}"
    if [[ ${HOSTAPD_DEFAULT_WAS_ACTIVE} -eq 1 ]]; then
      systemctl start hostapd.service >/dev/null
    else
      systemctl stop hostapd.service >/dev/null 2>&1 || true
    fi
    if [[ ${HOSTAPD_DEFAULT_WAS_ENABLED} -eq 1 ]]; then
      systemctl enable hostapd.service >/dev/null
    else
      systemctl disable hostapd.service >/dev/null 2>&1 || true
    fi
  fi
  for wifi_binary in /usr/sbin/hostapd /usr/sbin/dnsmasq /usr/sbin/iw; do
    if [[ ! -x "${wifi_binary}" || -L "${wifi_binary}" || ! -f "${wifi_binary}" ]] || \
       [[ "$(stat -c '%u' "${wifi_binary}")" != "0" ]] || \
       (( (8#$(stat -c '%a' "${wifi_binary}") & 8#022) != 0 )); then
      echo "Wi-Fi 依赖必须是 root 管理且不可由组或其他用户写入的普通可执行文件：${wifi_binary}" >&2
      exit 1
    fi
  done
  /usr/sbin/dnsmasq --test --conf-file="${WIFI_DNSMASQ_CONFIG}" >/dev/null
fi

LAN_INTERFACE="${HG_LAN_INTERFACE:-$(ip -4 route show default | awk 'NR==1 {print $5}')}"
if [[ ! "${LAN_INTERFACE}" =~ ^[A-Za-z0-9_.:-]{1,32}$ || ! -e "/sys/class/net/${LAN_INTERFACE}" ]]; then
  echo "无法识别安全的 LAN 网卡；请通过 HG_LAN_INTERFACE 指定真实网卡。" >&2
  exit 1
fi
LAN_ADDRESS="$(ip -4 -o address show dev "${LAN_INTERFACE}" scope global | awk 'NR==1 {print $4}')"
if [[ -z "${LAN_ADDRESS}" ]]; then
  echo "LAN 网卡 ${LAN_INTERFACE} 没有全局作用域 IPv4 地址。" >&2
  exit 1
fi
LAN_CIDR="$(/usr/bin/python3 - "${LAN_ADDRESS}" "${HG_LAN_CIDR:-}" <<'PY'
import ipaddress
import sys

interface = ipaddress.ip_interface(sys.argv[1])
network = ipaddress.ip_network(sys.argv[2], strict=False) if sys.argv[2] else interface.network
if network.version != 4 or network.prefixlen < 16 or interface.ip not in network:
    raise SystemExit("LAN CIDR 必须是包含本机 LAN IPv4 的 /16 或更小 IPv4 网段")
private_ranges = tuple(map(ipaddress.ip_network, ("10.0.0.0/8", "172.16.0.0/12", "192.168.0.0/16")))
if not any(network.subnet_of(private) for private in private_ranges):
    raise SystemExit("LAN CIDR 必须完全位于 RFC1918 私有网段，拒绝在公网网卡上安装")
print(network)
PY
)"
LAN_IP="${LAN_ADDRESS%/*}"

validate_singbox_binary() {
  local path=/usr/bin/sing-box output
  if [[ ! -x "${path}" || -L "${path}" || ! -f "${path}" ]] || \
     [[ "$(stat -c '%u' "${path}" 2>/dev/null || printf invalid)" != "0" ]] || \
     (( (8#$(stat -c '%a' "${path}" 2>/dev/null || printf 777) & 8#022) != 0 )); then
    echo "sing-box 必须是 /usr/bin 下由 root 管理且不可被组或其他用户写入的普通可执行文件。" >&2
    return 1
  fi
  output="$(timeout 5 "${path}" version 2>/dev/null || true)"
  /usr/bin/python3 - "${output}" <<'PY'
import re
import sys

match = re.search(r"(?<!\d)(\d+)\.(\d+)\.(\d+)(?!\d)", sys.argv[1])
if not match:
    raise SystemExit("无法识别 sing-box 版本")
version = tuple(map(int, match.groups()))
if not (version >= (1, 12, 0) and version < (1, 14, 0)):
    raise SystemExit(f"Home Gateway 当前只支持 sing-box 1.12.x–1.13.x，当前为 {version}")
PY
}

if [[ -x /usr/bin/sing-box ]]; then
  echo "[2/6] 复用并校验现有 sing-box（安装器不会自动升级运行中的路由核心）"
  validate_singbox_binary
else
  if [[ -s "${SINGBOX_CONFIG}" ]]; then
    echo "检测到已有 sing-box 配置但没有受支持的 /usr/bin/sing-box；为避免软件包安装脚本用未验证配置自动启动，已中止。" >&2
    exit 1
  fi
  echo "[2/6] 安装 sing-box 官方软件源"
  SAGERNET_FINGERPRINT=2C317FBD5D886B4E89BAE8DA6D9152172A2B2F0C
  for managed_path in "${APT_MANAGED_PATHS[@]}"; do
    if [[ -L "${managed_path}" || ( -e "${managed_path}" && ! -f "${managed_path}" ) ]]; then
      echo "APT 受管目标必须是普通文件且不能是符号链接：${managed_path}" >&2
      exit 1
    fi
    if [[ -f "${managed_path}" ]]; then
      managed_owner="$(stat -c '%u' "${managed_path}")"
      managed_mode="$((8#$(stat -c '%a' "${managed_path}")))"
      managed_size="$(stat -c '%s' "${managed_path}")"
      if [[ "${managed_owner}" != "0" || $((managed_mode & 8#022)) -ne 0 || "${managed_size}" -gt 1048576 ]]; then
        echo "APT 受管文件属主、权限或大小不安全：${managed_path}" >&2
        exit 1
      fi
    fi
  done
  if [[ -f /etc/apt/sources.list.d/sagernet.sources ]] && ! /usr/bin/python3 - /etc/apt/sources.list.d/sagernet.sources <<'PY'
import sys

value = open(sys.argv[1], encoding="utf-8", errors="strict").read().replace("\r\n", "\n")
allowed = {
    """Types: deb
URIs: https://deb.sagernet.org/
Suites: *
Components: *
Enabled: yes
Signed-By: /etc/apt/keyrings/sagernet.asc
""",
    """Types: deb
URIs: https://deb.sagernet.org/
Suites: *
Components: *
Enabled: yes
Signed-By: /etc/apt/keyrings/sagernet.gpg
""",
}
raise SystemExit(0 if value in allowed else 1)
PY
  then
    echo "现有 sagernet.sources 不是栖流已知的固定内容，已拒绝覆盖管理员配置。" >&2
    exit 1
  fi
  if [[ -f /etc/apt/preferences.d/home-gateway-sing-box ]] && \
     ! /usr/bin/python3 - /etc/apt/preferences.d/home-gateway-sing-box <<'PY'
import sys

value = open(sys.argv[1], encoding="utf-8", errors="strict").read().replace("\r\n", "\n")
allowed = {"""# Managed by Home Gateway
Package: sing-box
Pin: version 1.12.*
Pin-Priority: 1001

Package: *
Pin: origin "deb.sagernet.org"
Pin-Priority: -1
""", """# Managed by Home Gateway
Package: sing-box
Pin: version 1.13.*
Pin-Priority: 1001

Package: *
Pin: origin "deb.sagernet.org"
Pin-Priority: -1
"""}
raise SystemExit(0 if value in allowed else 1)
PY
  then
    echo "现有 sing-box APT preference 不是栖流管理的限制文件，已拒绝覆盖。" >&2
    exit 1
  fi
  APT_BOOTSTRAP_COMPLETE=0
  if dpkg-query -W -f='${db:Status-Abbrev}' sing-box 2>/dev/null | grep -q '^ii '; then
    SINGBOX_PACKAGE_WAS_INSTALLED=1
  fi
  APT_BACKUP_DIR="$(mktemp -d /var/backups/.home-gateway-apt.XXXXXX)"
  chmod 0700 "${APT_BACKUP_DIR}"
  trap apt_bootstrap_cleanup EXIT
  for managed_path in "${APT_MANAGED_PATHS[@]}"; do
    if [[ -f "${managed_path}" ]]; then
      backup_target="${APT_BACKUP_DIR}/root${managed_path}"
      install -d -m 0700 "$(dirname -- "${backup_target}")"
      cp -a -- "${managed_path}" "${backup_target}"
    fi
  done
  APT_BACKUP_READY=1
  install -d -m 0755 /etc/apt/keyrings
  SAGERNET_KEY_TEMP="$(mktemp /etc/apt/keyrings/.sagernet.asc.XXXXXX)"
  SAGERNET_GNUPG_HOME="$(mktemp -d /etc/apt/keyrings/.sagernet-gnupg.XXXXXX)"
  SAGERNET_KEYRING_TEMP="$(mktemp /etc/apt/keyrings/.sagernet.gpg.XXXXXX)"
  chmod 0700 "${SAGERNET_GNUPG_HOME}"
  if ! curl --proto '=https' --tlsv1.2 -fsSL https://sing-box.app/gpg.key -o "${SAGERNET_KEY_TEMP}"; then
    rm -f -- "${SAGERNET_KEY_TEMP}" "${SAGERNET_KEYRING_TEMP}"
    rm -rf -- "${SAGERNET_GNUPG_HOME}"
    exit 1
  fi
  if ! gpg --homedir "${SAGERNET_GNUPG_HOME}" --batch --import "${SAGERNET_KEY_TEMP}" >/dev/null 2>&1; then
    rm -f -- "${SAGERNET_KEY_TEMP}" "${SAGERNET_KEYRING_TEMP}"
    rm -rf -- "${SAGERNET_GNUPG_HOME}"
    echo "sing-box 软件源签名密钥无法导入，已中止安装。" >&2
    exit 1
  fi
  KEY_LISTING="$(gpg --homedir "${SAGERNET_GNUPG_HOME}" --batch --with-colons --fingerprint 2>/dev/null)"
  if ! /usr/bin/python3 - "${SAGERNET_FINGERPRINT}" "${KEY_LISTING}" <<'PY'
import sys

expected, listing = sys.argv[1:]
pub_count = 0
primary_fingerprints = []
waiting_for_primary = False
for line in listing.splitlines():
    fields = line.split(":")
    kind = fields[0] if fields else ""
    if kind == "pub":
        pub_count += 1
        waiting_for_primary = True
    elif kind == "fpr" and waiting_for_primary:
        primary_fingerprints.append(fields[9].upper() if len(fields) > 9 else "")
        waiting_for_primary = False
if pub_count != 1 or primary_fingerprints != [expected]:
    raise SystemExit("下载的 APT keyring 必须只含固定的一把主密钥")
PY
  then
    rm -f -- "${SAGERNET_KEY_TEMP}" "${SAGERNET_KEYRING_TEMP}"
    rm -rf -- "${SAGERNET_GNUPG_HOME}"
    exit 1
  fi
  if ! gpg --homedir "${SAGERNET_GNUPG_HOME}" --batch --export "${SAGERNET_FINGERPRINT}" \
      >"${SAGERNET_KEYRING_TEMP}" || [[ ! -s "${SAGERNET_KEYRING_TEMP}" ]]; then
    rm -f -- "${SAGERNET_KEY_TEMP}" "${SAGERNET_KEYRING_TEMP}"
    rm -rf -- "${SAGERNET_GNUPG_HOME}"
    echo "无法导出固定的 sing-box APT 密钥。" >&2
    exit 1
  fi
  install -o root -g root -m 0644 "${SAGERNET_KEYRING_TEMP}" /etc/apt/keyrings/sagernet.gpg
  rm -f -- "${SAGERNET_KEY_TEMP}" "${SAGERNET_KEYRING_TEMP}"
  rm -rf -- "${SAGERNET_GNUPG_HOME}"
  SAGERNET_SOURCE_TEMP="$(mktemp /etc/apt/sources.list.d/.sagernet.sources.XXXXXX)"
  cat >"${SAGERNET_SOURCE_TEMP}" <<'EOF'
Types: deb
URIs: https://deb.sagernet.org/
Suites: *
Components: *
Enabled: yes
Signed-By: /etc/apt/keyrings/sagernet.gpg
EOF
  chown root:root "${SAGERNET_SOURCE_TEMP}"
  chmod 0644 "${SAGERNET_SOURCE_TEMP}"
  mv -fT -- "${SAGERNET_SOURCE_TEMP}" /etc/apt/sources.list.d/sagernet.sources
  install -d -m 0755 /etc/apt/preferences.d
  SAGERNET_PREFERENCES_TEMP="$(mktemp /etc/apt/preferences.d/.home-gateway-sing-box.XXXXXX)"
  cat >"${SAGERNET_PREFERENCES_TEMP}" <<'EOF'
# Managed by Home Gateway
Package: sing-box
Pin: version 1.13.*
Pin-Priority: 1001

Package: *
Pin: origin "deb.sagernet.org"
Pin-Priority: -1
EOF
  chown root:root "${SAGERNET_PREFERENCES_TEMP}"
  chmod 0644 "${SAGERNET_PREFERENCES_TEMP}"
  mv -fT -- "${SAGERNET_PREFERENCES_TEMP}" /etc/apt/preferences.d/home-gateway-sing-box
  apt-get update
  if [[ ${SINGBOX_PACKAGE_WAS_INSTALLED} -eq 0 ]]; then
    SINGBOX_PACKAGE_INSTALLED_BY_US=1
  fi
  SINGBOX_PACKAGE_VERSION="$(apt-cache madison sing-box | awk '{print $3}' | /usr/bin/python3 -c '
import re, sys
for line in sys.stdin:
    value = line.strip()
    upstream = value.split(":", 1)[-1]
    if re.fullmatch(r"1\.13\.\d+(?:[-+~][A-Za-z0-9.+~:-]+)?", upstream):
        print(value)
        break
')"
  [[ -n "${SINGBOX_PACKAGE_VERSION}" ]] || {
    echo "官方仓库当前没有受支持的 sing-box 1.13.x 包，已拒绝安装未审计的新主次版本。" >&2
    exit 1
  }
  DEBIAN_FRONTEND=noninteractive apt-get install -y "sing-box=${SINGBOX_PACKAGE_VERSION}"
  validate_singbox_binary
fi

echo "[3/6] 安装栖流管理服务"
HOME_GATEWAY_WAS_ACTIVE=0
TELEMETRY_WAS_ACTIVE=0
SUBSCRIPTION_PATH_WAS_ACTIVE=0
ROUTING_WAS_ACTIVE=0
HOME_GATEWAY_WAS_ENABLED=0
SUBSCRIPTION_PATH_WAS_ENABLED=0
SINGBOX_WAS_ENABLED=0
WIFI_NETWORK_WAS_ACTIVE=0
WIFI_AP_WAS_ACTIVE=0
WIFI_DHCP_WAS_ACTIVE=0
WIFI_STATUS_WAS_ACTIVE=0
WIFI_TIMER_WAS_ACTIVE=0
WIFI_NETWORK_WAS_ENABLED=0
WIFI_AP_WAS_ENABLED=0
WIFI_DHCP_WAS_ENABLED=0
WIFI_TIMER_WAS_ENABLED=0
HOME_GATEWAY_GROUP_CREATED=0
HOME_GATEWAY_SINGBOX_GROUP_CREATED=0
HOME_GATEWAY_USER_CREATED=0
HOME_GATEWAY_IN_SINGBOX_GROUP_BEFORE=0
HOME_GATEWAY_IN_JOURNAL_BEFORE=0
SINGBOX_IN_HOME_GATEWAY_GROUP_BEFORE=0
SINGBOX_IN_SHARED_GROUP_BEFORE=0
HOME_GATEWAY_STATE_DIR_EXISTED=0
MEMBERSHIP_SNAPSHOT_READY=0
CORE_INSTALL_COMPLETE=0
CORE_SERVICES_STOPPED=0
CORE_BACKUP_DIR=""
stop_wifi_units_reverse() {
  [[ ${WIFI_UPGRADE:-0} -eq 1 ]] || return 0
  local unit
  for unit in home-gateway-wifi-status.timer home-gateway-wifi-status.service \
    home-gateway-wifi-dhcp.service home-gateway-wifi-ap.service home-gateway-wifi-network.service; do
    systemctl stop "${unit}" >/dev/null 2>&1 || true
  done
}

restore_wifi_enabled_state() {
  [[ ${WIFI_UPGRADE:-0} -eq 1 ]] || return 0
  local unit wanted
  while read -r unit wanted; do
    if [[ "${wanted}" == "1" ]]; then
      systemctl enable "${unit}" >/dev/null
    else
      systemctl disable "${unit}" >/dev/null 2>&1 || true
    fi
  done <<EOF
home-gateway-wifi-network.service ${WIFI_NETWORK_WAS_ENABLED:-0}
home-gateway-wifi-ap.service ${WIFI_AP_WAS_ENABLED:-0}
home-gateway-wifi-dhcp.service ${WIFI_DHCP_WAS_ENABLED:-0}
home-gateway-wifi-status.timer ${WIFI_TIMER_WAS_ENABLED:-0}
EOF
}

restore_wifi_active_state() {
  [[ ${WIFI_UPGRADE:-0} -eq 1 ]] || return 0
  [[ ${WIFI_NETWORK_WAS_ACTIVE:-0} -eq 1 ]] && systemctl start home-gateway-wifi-network.service
  [[ ${WIFI_AP_WAS_ACTIVE:-0} -eq 1 ]] && systemctl start home-gateway-wifi-ap.service
  [[ ${WIFI_DHCP_WAS_ACTIVE:-0} -eq 1 ]] && systemctl start home-gateway-wifi-dhcp.service
  [[ ${WIFI_STATUS_WAS_ACTIVE:-0} -eq 1 ]] && systemctl start home-gateway-wifi-status.service
  [[ ${WIFI_TIMER_WAS_ACTIVE:-0} -eq 1 ]] && systemctl start home-gateway-wifi-status.timer
  return 0
}

EARLY_BACKUP_ACTIVE=1
early_backup_cleanup() {
  if [[ ${EARLY_BACKUP_ACTIVE:-0} -eq 1 && \
        "${CORE_BACKUP_DIR:-}" == /var/backups/.home-gateway-install.* && \
        -d "${CORE_BACKUP_DIR:-}" && ! -L "${CORE_BACKUP_DIR:-}" ]]; then
    rm -rf -- "${CORE_BACKUP_DIR}"
  fi
}
trap 'early_backup_cleanup; apt_bootstrap_cleanup' EXIT
CORE_BACKUP_DIR="$(mktemp -d /var/backups/.home-gateway-install.XXXXXX)"
chmod 0700 "${CORE_BACKUP_DIR}"
[[ -d /var/lib/home-gateway && ! -L /var/lib/home-gateway ]] && HOME_GATEWAY_STATE_DIR_EXISTED=1
CORE_MANAGED_PATHS=(
  /opt/home-gateway
  /etc/home-gateway.env
  /etc/home-gateway-routing.env
  /etc/systemd/system/home-gateway.service
  /etc/systemd/system/home-gateway-routing.service
  /etc/systemd/system/home-gateway-subscription.service
  /etc/systemd/system/home-gateway-subscription.path
  /etc/systemd/system/sing-box.service.d/home-gateway.conf
  /etc/polkit-1/rules.d/49-home-gateway.rules
  /etc/tmpfiles.d/home-gateway-xtables.conf
  /etc/sysctl.d/90-home-gateway.conf
  /usr/local/libexec/home-gateway-routing
  /usr/local/libexec/home-gateway-routing-rules
  /usr/local/libexec/home-gateway-subscription-import
  /usr/local/libexec/home-gateway-ufw
  /usr/local/libexec/home-gateway-ownership
  /usr/local/libexec/home-gateway-singbox-version
  /var/lib/home-gateway-system/sysctl-before-install.env
  /var/lib/home-gateway-system/sing-box-enabled-before-install
  "${OWNERSHIP_STATE_PATH}"
  "${SINGBOX_CONFIG}"
)
if [[ ${WIFI_UPGRADE} -eq 1 ]]; then
  CORE_MANAGED_PATHS+=(
    /etc/systemd/system/home-gateway-wifi-network.service
    /etc/systemd/system/home-gateway-wifi-ap.service
    /etc/systemd/system/home-gateway-wifi-dhcp.service
    /etc/systemd/system/home-gateway-wifi-status.service
    /etc/systemd/system/home-gateway-wifi-status.timer
  )
  for wifi_managed_unit in \
    /etc/systemd/system/home-gateway-wifi-network.service \
    /etc/systemd/system/home-gateway-wifi-ap.service \
    /etc/systemd/system/home-gateway-wifi-dhcp.service \
    /etc/systemd/system/home-gateway-wifi-status.service \
    /etc/systemd/system/home-gateway-wifi-status.timer; do
    if [[ -f "${wifi_managed_unit}" && ! -L "${wifi_managed_unit}" ]]; then
      if [[ "$(stat -c '%u' "${wifi_managed_unit}")" != "0" ]] || \
         (( (8#$(stat -c '%a' "${wifi_managed_unit}") & 8#022) != 0 )) || \
         ! grep -Fqx '# Managed by Home Gateway' "${wifi_managed_unit}"; then
        echo "现有 Wi-Fi unit 不是安全的栖流受管文件，已拒绝覆盖：${wifi_managed_unit}" >&2
        exit 1
      fi
    fi
  done
fi
for managed_path in "${CORE_MANAGED_PATHS[@]}"; do
  if [[ -L "${managed_path}" ]]; then
    echo "受管安装目标不能是符号链接：${managed_path}" >&2
    exit 1
  fi
  if [[ "${managed_path}" == "/opt/home-gateway" && -e "${managed_path}" ]]; then
    managed_owner="$(stat -c '%u' "${managed_path}")"
    managed_mode="$((8#$(stat -c '%a' "${managed_path}")))"
    if [[ ! -d "${managed_path}" || "${managed_owner}" != "0" || $((managed_mode & 8#022)) -ne 0 ]]; then
      echo "/opt/home-gateway 必须是 root 所有且不可由组或其他用户写入的目录。" >&2
      exit 1
    fi
  elif [[ -e "${managed_path}" && ! -f "${managed_path}" ]]; then
    echo "受管安装目标必须是普通文件：${managed_path}" >&2
    exit 1
  fi
  if [[ -e "${managed_path}" || -L "${managed_path}" ]]; then
    backup_target="${CORE_BACKUP_DIR}/root${managed_path}"
    install -d -m 0700 "$(dirname -- "${backup_target}")"
    cp -a -- "${managed_path}" "${backup_target}"
  fi
done

core_cleanup() {
  [[ ${CORE_INSTALL_COMPLETE:-0} -eq 1 ]] && return
  set +e
  if [[ ${CORE_SERVICES_STOPPED:-0} -eq 1 ]]; then
    stop_wifi_units_reverse
    systemctl stop home-gateway-subscription.path home-gateway-subscription.service \
      home-gateway-telemetry.service home-gateway.service home-gateway-routing.service >/dev/null 2>&1 || true
    for managed_path in "${CORE_MANAGED_PATHS[@]}"; do
      if [[ "${managed_path}" == "/opt/home-gateway" ]]; then
        rm -rf -- "${managed_path}"
      else
        rm -f -- "${managed_path}"
      fi
      backup_target="${CORE_BACKUP_DIR}/root${managed_path}"
      if [[ -e "${backup_target}" || -L "${backup_target}" ]]; then
        mkdir -p -- "$(dirname -- "${managed_path}")"
        cp -a -- "${backup_target}" "${managed_path}"
      fi
    done
    if [[ ${STATE_EXISTS:-1} -eq 0 ]]; then
      rm -f -- "${STATE_PATH}"
    fi
    if [[ -n "${ROLLBACK_IPV4_FORWARD:-}" ]]; then
      sysctl -w "net.ipv4.ip_forward=${ROLLBACK_IPV4_FORWARD}" >/dev/null 2>&1 || true
    fi
    if [[ -n "${ROLLBACK_SRC_VALID_MARK:-}" ]]; then
      sysctl -w "net.ipv4.conf.all.src_valid_mark=${ROLLBACK_SRC_VALID_MARK}" >/dev/null 2>&1 || true
    fi
    systemctl daemon-reload >/dev/null 2>&1 || true
    restore_wifi_enabled_state >/dev/null 2>&1 || true
    restore_wifi_active_state >/dev/null 2>&1 || true
    if [[ ${MEMBERSHIP_SNAPSHOT_READY:-0} -eq 1 ]]; then
      restore_membership home-gateway home-gateway-singbox "${HOME_GATEWAY_IN_SINGBOX_GROUP_BEFORE:-0}"
      restore_membership home-gateway systemd-journal "${HOME_GATEWAY_IN_JOURNAL_BEFORE:-0}"
      restore_membership sing-box home-gateway "${SINGBOX_IN_HOME_GATEWAY_GROUP_BEFORE:-0}"
      restore_membership sing-box home-gateway-singbox "${SINGBOX_IN_SHARED_GROUP_BEFORE:-0}"
    fi
    for managed_dir in "${CORE_METADATA_DIRS[@]:-}"; do
      [[ -n "${managed_dir}" ]] || continue
      if [[ "${CORE_DIR_EXISTED[${managed_dir}]:-0}" == "1" ]]; then
        if [[ -d "${managed_dir}" && ! -L "${managed_dir}" ]]; then
          chown "${CORE_DIR_UID[${managed_dir}]}:${CORE_DIR_GID[${managed_dir}]}" "${managed_dir}" 2>/dev/null || true
          chmod "${CORE_DIR_MODE[${managed_dir}]}" "${managed_dir}" 2>/dev/null || true
        fi
      else
        rmdir -- "${managed_dir}" 2>/dev/null || true
      fi
    done
    if [[ ${HOME_GATEWAY_USER_CREATED:-0} -eq 1 ]]; then
      userdel home-gateway >/dev/null 2>&1 || true
    fi
    if [[ ${HOME_GATEWAY_SINGBOX_GROUP_CREATED:-0} -eq 1 ]]; then
      groupdel home-gateway-singbox >/dev/null 2>&1 || true
    fi
    if [[ ${HOME_GATEWAY_GROUP_CREATED:-0} -eq 1 ]]; then
      groupdel home-gateway >/dev/null 2>&1 || true
    fi
    if [[ ${HOME_GATEWAY_STATE_DIR_EXISTED:-1} -eq 0 ]]; then
      rmdir -- /var/lib/home-gateway 2>/dev/null || true
    fi
    rmdir -- /var/lib/home-gateway-system 2>/dev/null || true
    if [[ ${SINGBOX_WAS_ENABLED:-0} -eq 1 ]]; then
      systemctl enable sing-box.service >/dev/null 2>&1 || true
    else
      systemctl disable sing-box.service >/dev/null 2>&1 || true
    fi
    if [[ ${HOME_GATEWAY_WAS_ENABLED:-0} -eq 1 ]]; then
      systemctl enable home-gateway.service >/dev/null 2>&1 || true
    else
      systemctl disable home-gateway.service >/dev/null 2>&1 || true
    fi
    if [[ ${SUBSCRIPTION_PATH_WAS_ENABLED:-0} -eq 1 ]]; then
      systemctl enable home-gateway-subscription.path >/dev/null 2>&1 || true
    else
      systemctl disable home-gateway-subscription.path >/dev/null 2>&1 || true
    fi
    if [[ ${HOME_GATEWAY_WAS_ACTIVE:-0} -eq 1 ]]; then
      systemctl start home-gateway.service >/dev/null 2>&1 || true
    fi
    if [[ ${SUBSCRIPTION_PATH_WAS_ACTIVE:-0} -eq 1 ]]; then
      systemctl start home-gateway-subscription.path >/dev/null 2>&1 || true
    fi
    if [[ ${TELEMETRY_WAS_ACTIVE:-0} -eq 1 ]]; then
      systemctl start home-gateway-telemetry.service >/dev/null 2>&1 || true
    fi
    if [[ ${ROUTING_WAS_ACTIVE:-0} -eq 1 ]]; then
      systemctl start home-gateway-routing.service >/dev/null 2>&1 || true
    fi
  fi
  if [[ "${CORE_BACKUP_DIR:-}" == /var/backups/.home-gateway-install.* && \
        -d "${CORE_BACKUP_DIR:-}" && ! -L "${CORE_BACKUP_DIR:-}" ]]; then
    rm -rf -- "${CORE_BACKUP_DIR}"
  fi
}
EARLY_BACKUP_ACTIVE=0
trap 'core_cleanup; apt_bootstrap_cleanup' EXIT

has_group() {
  local user="$1" group="$2"
  id -u "${user}" >/dev/null 2>&1 && getent group "${group}" >/dev/null 2>&1 && \
    id -nG "${user}" | tr ' ' '\n' | grep -Fxq "${group}"
}

restore_membership() {
  local user="$1" group="$2" wanted="$3"
  id -u "${user}" >/dev/null 2>&1 || return 0
  getent group "${group}" >/dev/null 2>&1 || return 0
  if [[ "${wanted}" == "1" ]]; then
    has_group "${user}" "${group}" || usermod -a -G "${group}" "${user}" >/dev/null 2>&1 || true
  elif has_group "${user}" "${group}" && [[ "$(id -gn "${user}")" != "${group}" ]]; then
    gpasswd -d "${user}" "${group}" >/dev/null 2>&1 || true
  fi
}

validate_wifi_mode_status_dir() {
  local phase="$1"
  /usr/bin/python3 - "${WIFI_MODE_STATUS_DIR}" "${WIFI_MODE_MARKER_PATH}" "${phase}" \
    "$(id -u home-gateway)" "$(id -g home-gateway)" <<'PY'
import json
import os
import re
import stat
import sys

directory_path, marker_path, phase = sys.argv[1:4]
expected_uid, expected_gid = map(int, sys.argv[4:6])
marker_name = os.path.basename(marker_path)
nofollow = getattr(os, "O_NOFOLLOW", 0)
cloexec = getattr(os, "O_CLOEXEC", 0)


def fail(message):
    raise SystemExit(message)


def validate_marker(directory_fd):
    try:
        before = os.stat(marker_name, dir_fd=directory_fd, follow_symlinks=False)
    except FileNotFoundError:
        return
    if not stat.S_ISREG(before.st_mode) or before.st_nlink != 1:
        fail("Wi-Fi 模式标记必须是单链接普通文件，不能是符号链接")
    if before.st_uid != expected_uid or before.st_gid != expected_gid \
            or stat.S_IMODE(before.st_mode) != 0o640 or before.st_size > 128:
        fail("Wi-Fi 模式标记的属主、权限或大小不安全")
    try:
        descriptor = os.open(marker_name, os.O_RDONLY | cloexec | nofollow, dir_fd=directory_fd)
    except OSError as exc:
        fail(f"无法安全打开 Wi-Fi 模式标记：{exc}")
    try:
        opened = os.fstat(descriptor)
        if (opened.st_dev, opened.st_ino) != (before.st_dev, before.st_ino):
            fail("Wi-Fi 模式标记在校验期间发生变化")
        chunks = []
        remaining = 129
        while remaining:
            chunk = os.read(descriptor, remaining)
            if not chunk:
                break
            chunks.append(chunk)
            remaining -= len(chunk)
        raw = b"".join(chunks)
        after = os.fstat(descriptor)
        if len(raw) > 128 or after.st_size != len(raw) or \
                (after.st_dev, after.st_ino, after.st_mtime_ns, after.st_ctime_ns) != \
                (opened.st_dev, opened.st_ino, opened.st_mtime_ns, opened.st_ctime_ns):
            fail("Wi-Fi 模式标记在读取期间发生变化或大小超限")
    finally:
        os.close(descriptor)
    try:
        payload = json.loads(raw.decode("utf-8", errors="strict"))
    except (UnicodeDecodeError, json.JSONDecodeError) as exc:
        fail(f"Wi-Fi 模式标记不是有效的严格 JSON：{exc}")
    if type(payload) is not dict or set(payload) != {"interface", "mode", "version"}:
        fail("Wi-Fi 模式标记只能包含 interface、mode 和 version")
    if type(payload["interface"]) is not str or \
            re.fullmatch(r"[A-Za-z0-9_.-]{1,15}", payload["interface"]) is None:
        fail("Wi-Fi 模式标记包含无效接口名")
    if type(payload["mode"]) is not str or payload["mode"] not in {"smart", "direct"}:
        fail("Wi-Fi 模式标记包含无效模式")
    if type(payload["version"]) is not int or payload["version"] != 1:
        fail("Wi-Fi 模式标记包含不受支持的版本")
    canonical = (json.dumps(payload, separators=(",", ":"), sort_keys=True) + "\n").encode("utf-8")
    if raw != canonical:
        fail("Wi-Fi 模式标记不是项目生成的规范格式")


if not os.path.lexists(directory_path):
    if phase == "installed":
        fail("Wi-Fi 模式状态目录没有成功创建")
    raise SystemExit(0)
try:
    directory_fd = os.open(
        directory_path,
        os.O_RDONLY | getattr(os, "O_DIRECTORY", 0) | cloexec | nofollow,
    )
except OSError as exc:
    fail(f"Wi-Fi 模式状态路径必须是真实目录：{exc}")
try:
    metadata = os.fstat(directory_fd)
    if not stat.S_ISDIR(metadata.st_mode):
        fail("Wi-Fi 模式状态路径必须是真实目录")
    mode = stat.S_IMODE(metadata.st_mode)
    if phase == "installed":
        if metadata.st_uid != expected_uid or metadata.st_gid != expected_gid or mode != 0o750:
            fail("Wi-Fi 模式状态目录必须是 home-gateway:home-gateway 0750")
    elif metadata.st_uid not in {0, expected_uid} or metadata.st_gid not in {0, expected_gid} \
            or mode & 0o022:
        fail("既有 Wi-Fi 模式状态目录的属主或权限不安全")
    entries = os.listdir(directory_fd)
    if any(entry != marker_name for entry in entries):
        fail("Wi-Fi 模式状态目录包含未知文件，已拒绝接管")
    validate_marker(directory_fd)
finally:
    os.close(directory_fd)
PY
}

CORE_METADATA_DIRS=(
  /etc/sing-box
  /var/lib/sing-box
  /var/lib/home-gateway
  "${WIFI_MODE_STATUS_DIR}"
  /var/lib/home-gateway-system
  /usr/local/libexec
  /etc/systemd/system/sing-box.service.d
)
if [[ ${WIFI_UPGRADE} -eq 1 ]]; then
  CORE_METADATA_DIRS+=(/opt/home-gateway/scripts)
fi
declare -A CORE_DIR_EXISTED CORE_DIR_UID CORE_DIR_GID CORE_DIR_MODE
for managed_dir in "${CORE_METADATA_DIRS[@]}"; do
  CORE_DIR_EXISTED["${managed_dir}"]=0
  if [[ -e "${managed_dir}" || -L "${managed_dir}" ]]; then
    if [[ -L "${managed_dir}" || ! -d "${managed_dir}" ]]; then
      echo "受管目录必须是真实目录而不能是链接：${managed_dir}" >&2
      exit 1
    fi
    CORE_DIR_EXISTED["${managed_dir}"]=1
    CORE_DIR_UID["${managed_dir}"]="$(stat -c '%u' "${managed_dir}")"
    CORE_DIR_GID["${managed_dir}"]="$(stat -c '%g' "${managed_dir}")"
    CORE_DIR_MODE["${managed_dir}"]="$(stat -c '%a' "${managed_dir}")"
  fi
done

systemctl is-active --quiet home-gateway.service 2>/dev/null && HOME_GATEWAY_WAS_ACTIVE=1
systemctl is-active --quiet home-gateway-telemetry.service 2>/dev/null && TELEMETRY_WAS_ACTIVE=1
systemctl is-active --quiet home-gateway-subscription.path 2>/dev/null && SUBSCRIPTION_PATH_WAS_ACTIVE=1
systemctl is-active --quiet home-gateway-routing.service 2>/dev/null && ROUTING_WAS_ACTIVE=1
systemctl is-enabled --quiet home-gateway.service 2>/dev/null && HOME_GATEWAY_WAS_ENABLED=1
systemctl is-enabled --quiet home-gateway-subscription.path 2>/dev/null && SUBSCRIPTION_PATH_WAS_ENABLED=1
systemctl is-enabled --quiet sing-box.service 2>/dev/null && SINGBOX_WAS_ENABLED=1
CORE_SERVICES_STOPPED=1
if [[ ${WIFI_UPGRADE} -eq 1 ]]; then
  systemctl is-active --quiet home-gateway-wifi-network.service 2>/dev/null && WIFI_NETWORK_WAS_ACTIVE=1
  systemctl is-active --quiet home-gateway-wifi-ap.service 2>/dev/null && WIFI_AP_WAS_ACTIVE=1
  systemctl is-active --quiet home-gateway-wifi-dhcp.service 2>/dev/null && WIFI_DHCP_WAS_ACTIVE=1
  systemctl is-active --quiet home-gateway-wifi-status.service 2>/dev/null && WIFI_STATUS_WAS_ACTIVE=1
  systemctl is-active --quiet home-gateway-wifi-status.timer 2>/dev/null && WIFI_TIMER_WAS_ACTIVE=1
  systemctl is-enabled --quiet home-gateway-wifi-network.service 2>/dev/null && WIFI_NETWORK_WAS_ENABLED=1
  systemctl is-enabled --quiet home-gateway-wifi-ap.service 2>/dev/null && WIFI_AP_WAS_ENABLED=1
  systemctl is-enabled --quiet home-gateway-wifi-dhcp.service 2>/dev/null && WIFI_DHCP_WAS_ENABLED=1
  systemctl is-enabled --quiet home-gateway-wifi-status.timer 2>/dev/null && WIFI_TIMER_WAS_ENABLED=1
  stop_wifi_units_reverse
  for stopped_unit in home-gateway-wifi-status.timer home-gateway-wifi-status.service \
    home-gateway-wifi-dhcp.service home-gateway-wifi-ap.service home-gateway-wifi-network.service; do
    if systemctl is-active --quiet "${stopped_unit}" 2>/dev/null; then
      echo "无法停止 ${stopped_unit}；为避免覆盖运行中的热点组件，安装已中止。" >&2
      exit 1
    fi
  done
fi
systemctl stop home-gateway-subscription.path home-gateway-subscription.service \
  home-gateway-telemetry.service home-gateway.service home-gateway-routing.service 2>/dev/null || true
for stopped_unit in home-gateway-subscription.path home-gateway-subscription.service \
  home-gateway-telemetry.service home-gateway.service home-gateway-routing.service; do
  if systemctl is-active --quiet "${stopped_unit}" 2>/dev/null; then
    echo "无法停止 ${stopped_unit}；为避免覆盖运行中的程序，安装已中止。" >&2
    exit 1
  fi
done
if id -u home-gateway >/dev/null 2>&1; then
  gateway_uid="$(id -u home-gateway)"
  /usr/bin/pkill -TERM -u "${gateway_uid}" 2>/dev/null || true
  sleep 1
  /usr/bin/pkill -KILL -u "${gateway_uid}" 2>/dev/null || true
  if /usr/bin/pgrep -u "${gateway_uid}" >/dev/null 2>&1; then
    echo "home-gateway 账户仍有残留进程；为避免配置文件竞态，安装已中止。" >&2
    exit 1
  fi
fi
if ! getent group home-gateway >/dev/null; then
  groupadd --system home-gateway
  HOME_GATEWAY_GROUP_CREATED=1
fi
if ! getent group home-gateway-singbox >/dev/null; then
  groupadd --system home-gateway-singbox
  HOME_GATEWAY_SINGBOX_GROUP_CREATED=1
fi
if ! id -u home-gateway >/dev/null 2>&1; then
  useradd --system --gid home-gateway --home-dir /var/lib/home-gateway --shell /usr/sbin/nologin home-gateway
  HOME_GATEWAY_USER_CREATED=1
fi
/usr/bin/python3 - <<'PY'
import grp
import pathlib
import pwd

users = pwd.getpwall()
groups = grp.getgrall()

def login_limit(name, default):
    try:
        for line in pathlib.Path("/etc/login.defs").read_text(encoding="utf-8", errors="strict").splitlines():
            fields = line.split()
            if len(fields) >= 2 and fields[0] == name and fields[1].isdigit():
                return int(fields[1])
    except OSError:
        pass
    return default

uid_min = login_limit("UID_MIN", 1000)
gid_min = login_limit("GID_MIN", 1000)

def checked_group(name, allowed_members, allowed_primary):
    value = grp.getgrnam(name)
    if not 0 < value.gr_gid < gid_min or sum(item.gr_gid == value.gr_gid for item in groups) != 1:
        raise SystemExit(f"{name} 组的 GID 不安全或与其他组冲突")
    if not set(value.gr_mem).issubset(allowed_members):
        raise SystemExit(f"{name} 组包含未授权的既有成员")
    primary = {item.pw_name for item in users if item.pw_gid == value.gr_gid}
    if not primary.issubset(allowed_primary):
        raise SystemExit(f"{name} 组被其他本地账户用作主组")
    return value

gateway_group = checked_group("home-gateway", {"sing-box"}, {"home-gateway"})
checked_group("home-gateway-singbox", {"home-gateway", "sing-box"}, set())
gateway = pwd.getpwnam("home-gateway")
if not 0 < gateway.pw_uid < uid_min or sum(item.pw_uid == gateway.pw_uid for item in users) != 1 \
        or gateway.pw_gid != gateway_group.gr_gid \
        or gateway.pw_dir != "/var/lib/home-gateway" \
        or pathlib.PurePosixPath(gateway.pw_shell).name not in {"nologin", "false"}:
    raise SystemExit("既有 home-gateway 账户不是预期的独占 nologin 系统身份")

try:
    singbox = pwd.getpwnam("sing-box")
except KeyError:
    pass
else:
    if not 0 < singbox.pw_uid < uid_min or sum(item.pw_uid == singbox.pw_uid for item in users) != 1 \
            or pathlib.PurePosixPath(singbox.pw_shell).name not in {"nologin", "false"}:
        raise SystemExit("既有 sing-box 账户不是安全的独占 nologin 身份")
PY
has_group home-gateway home-gateway-singbox && HOME_GATEWAY_IN_SINGBOX_GROUP_BEFORE=1
has_group home-gateway systemd-journal && HOME_GATEWAY_IN_JOURNAL_BEFORE=1
has_group sing-box home-gateway && SINGBOX_IN_HOME_GATEWAY_GROUP_BEFORE=1
has_group sing-box home-gateway-singbox && SINGBOX_IN_SHARED_GROUP_BEFORE=1
MEMBERSHIP_SNAPSHOT_READY=1
install -d -o root -g root -m 0700 "${SYSTEM_STATE_DIR}"
/usr/bin/python3 "${SOURCE_DIR}/scripts/ownership_state.py" --state "${OWNERSHIP_STATE_PATH}" create \
  --home-gateway-user-created "${HOME_GATEWAY_USER_CREATED}" \
  --home-gateway-group-created "${HOME_GATEWAY_GROUP_CREATED}" \
  --home-gateway-singbox-group-created "${HOME_GATEWAY_SINGBOX_GROUP_CREATED}" \
  --gateway-shared-before "${HOME_GATEWAY_IN_SINGBOX_GROUP_BEFORE}" \
  --gateway-journal-before "${HOME_GATEWAY_IN_JOURNAL_BEFORE}" \
  --singbox-gateway-before "${SINGBOX_IN_HOME_GATEWAY_GROUP_BEFORE}" \
  --singbox-shared-before "${SINGBOX_IN_SHARED_GROUP_BEFORE}"
usermod -a -G home-gateway-singbox home-gateway
if [[ "$(id -gn home-gateway)" != "systemd-journal" ]] && id -nG home-gateway | tr ' ' '\n' | grep -qx systemd-journal; then
  gpasswd -d home-gateway systemd-journal >/dev/null
fi
if id -u sing-box >/dev/null 2>&1; then
  usermod -a -G home-gateway-singbox sing-box
  if [[ "$(id -gn sing-box)" != "home-gateway" ]] && id -nG sing-box | tr ' ' '\n' | grep -qx home-gateway; then
    gpasswd -d sing-box home-gateway >/dev/null
  fi
fi
install -d -o root -g root -m 0755 /opt/home-gateway /opt/home-gateway/gateway /opt/home-gateway/static /opt/home-gateway/static/fonts
if [[ ${WIFI_UPGRADE} -eq 1 ]]; then
  install -d -o root -g root -m 0755 /opt/home-gateway/scripts
fi
install -m 0755 "${SOURCE_DIR}/app.py" /opt/home-gateway/app.py
install -m 0644 "${SOURCE_DIR}/gateway/"*.py /opt/home-gateway/gateway/
find "${SOURCE_DIR}/static" -maxdepth 1 -type f -exec install -m 0644 {} /opt/home-gateway/static/ \;
install -m 0644 "${SOURCE_DIR}/static/fonts/"* /opt/home-gateway/static/fonts/
printf 'home-gateway-install-root-v1\n' >/opt/home-gateway/.home-gateway-managed
chown root:root /opt/home-gateway/.home-gateway-managed
chmod 0644 /opt/home-gateway/.home-gateway-managed
install -d -o home-gateway -g home-gateway -m 0700 /var/lib/home-gateway
validate_wifi_mode_status_dir adopt
install -d -o home-gateway -g home-gateway -m 0750 "${WIFI_MODE_STATUS_DIR}"
validate_wifi_mode_status_dir installed
if id -u sing-box >/dev/null 2>&1; then
  install -d -o sing-box -g sing-box -m 0750 /var/lib/sing-box
else
  install -d -o root -g root -m 0750 /var/lib/sing-box
fi
install -d -o home-gateway -g home-gateway-singbox -m 2750 /etc/sing-box
if [[ -f "${SINGBOX_CONFIG}" && ! -L "${SINGBOX_CONFIG}" ]]; then
  /usr/bin/python3 - "${SINGBOX_CONFIG}" "$(id -u home-gateway)" "$(getent group home-gateway-singbox | cut -d: -f3)" <<'PY'
import os
import stat
import sys
from pathlib import Path

path = Path(sys.argv[1])
flags = os.O_RDONLY | getattr(os, "O_CLOEXEC", 0) | getattr(os, "O_NOFOLLOW", 0)
descriptor = os.open(path, flags)
try:
    metadata = os.fstat(descriptor)
    if not stat.S_ISREG(metadata.st_mode) or metadata.st_nlink != 1:
        raise SystemExit("现有 sing-box 配置不是安全的普通文件")
    if metadata.st_size > 8 * 1024 * 1024:
        raise SystemExit("现有 sing-box 配置过大")
    os.fchown(descriptor, int(sys.argv[2]), int(sys.argv[3]))
    os.fchmod(descriptor, 0o640)
finally:
    os.close(descriptor)
PY
fi

STATE_PARENT="$(dirname -- "${STATE_PATH}")"
if [[ ! -d "${STATE_PARENT}" ]]; then
  install -d -o home-gateway -g home-gateway -m 0700 "${STATE_PARENT}"
fi
if ! runuser -u home-gateway -- test -w "${STATE_PARENT}"; then
  echo "状态目录 ${STATE_PARENT} 必须可由 home-gateway 安全写入。" >&2
  exit 1
fi
if [[ ${STATE_EXISTS} -eq 0 ]]; then
  SINGBOX_UID="$(id -u sing-box 2>/dev/null || printf '')"
  printf '%s' "${ADMIN_PASSWORD}" | runuser -u home-gateway -- env PYTHONPATH=/opt/home-gateway \
    /usr/bin/python3 -c '
import sys
from gateway.config import ConfigStore
store = ConfigStore(sys.argv[1], sys.stdin.read())
config = store.load()
config["gateway"]["lan_interface"] = sys.argv[2]
config["gateway"]["exclude_uid"] = [int(sys.argv[3])] if sys.argv[3] else []
store.save(config)
' "${STATE_PATH}" "${LAN_INTERFACE}" "${SINGBOX_UID}"
fi
/usr/bin/python3 - "${STATE_PATH}" "$(id -u home-gateway)" <<'PY'
import os
import stat
import sys
from pathlib import Path

path = Path(sys.argv[1])
flags = os.O_RDONLY | getattr(os, "O_CLOEXEC", 0) | getattr(os, "O_NOFOLLOW", 0)
descriptor = os.open(path, flags)
try:
    metadata = os.fstat(descriptor)
    current = path.lstat()
    if (
        not stat.S_ISREG(metadata.st_mode)
        or metadata.st_nlink != 1
        or metadata.st_uid != int(sys.argv[2])
        or metadata.st_mode & 0o077
        or metadata.st_size > 8 * 1024 * 1024
        or current.st_dev != metadata.st_dev
        or current.st_ino != metadata.st_ino
    ):
        raise SystemExit("状态文件必须由 home-gateway 独占、不可被其他用户读取且不是链接")
finally:
    os.close(descriptor)
PY
runuser -u home-gateway -- env PYTHONPATH=/opt/home-gateway \
  /usr/bin/python3 -c 'import sys; from gateway.config import ConfigStore, validate_config; validate_config(ConfigStore(sys.argv[1], "", create=False).load())' "${STATE_PATH}"

if [[ -f "${ENV_PATH}" ]]; then
  backup_path="/var/backups/home-gateway.env.$(date +%Y%m%d%H%M%S)"
  install -m 0600 "${ENV_PATH}" "${backup_path}"
  sed -i '/^[[:space:]]*HG_INITIAL_PASSWORD[[:space:]]*=/d' "${backup_path}"
  echo "已备份旧环境配置：${backup_path}"
fi
ENV_TEMP="$(mktemp /etc/.home-gateway.env.XXXXXX)"
ROUTING_ENV_TEMP=""
cleanup_env_temp() {
  [[ -n "${ENV_TEMP:-}" ]] && rm -f -- "${ENV_TEMP}"
  [[ -n "${ROUTING_ENV_TEMP:-}" ]] && rm -f -- "${ROUTING_ENV_TEMP}"
  # EXIT traps run with errexit enabled.  Empty temp variables are normal on
  # the success path and must not turn a completed installation into exit 1.
  return 0
}
trap 'cleanup_env_temp; core_cleanup; apt_bootstrap_cleanup' EXIT
{
  write_env_line HG_LISTEN_HOST "${LISTEN_HOST}"
  printf 'HG_LISTEN_PORT=%s\n' "${LISTEN_PORT}"
  write_env_line HG_STATE_PATH "${STATE_PATH}"
  write_env_line HG_SINGBOX_CONFIG "${SINGBOX_CONFIG}"
  printf 'HG_MAX_WORKERS=%s\n' "${MAX_WORKERS}"
  printf 'HG_STATUS_CACHE_TTL=%s\n' "${STATUS_CACHE_TTL}"
  printf 'HG_SECURE_COOKIE=%s\n' "${SECURE_COOKIE}"
  [[ -n "${ALLOWED_HOSTS}" ]] && write_env_line HG_ALLOWED_HOSTS "${ALLOWED_HOSTS}"
  write_env_line HG_CLASH_API_URL "${CLASH_API_URL}"
  write_env_line HG_CLASH_API_SECRET "${CLASH_API_SECRET}"
  [[ -n "${ADGUARD_DNS}" ]] && write_env_line HG_ADGUARD_DNS "${ADGUARD_DNS}"
  [[ -n "${ADGUARD_API_URL}" ]] && write_env_line HG_ADGUARD_API_URL "${ADGUARD_API_URL}"
  [[ -n "${ADGUARD_API_USER}" ]] && write_env_line HG_ADGUARD_API_USER "${ADGUARD_API_USER}"
  [[ -n "${ADGUARD_API_PASSWORD}" ]] && write_env_line HG_ADGUARD_API_PASSWORD "${ADGUARD_API_PASSWORD}"
  [[ -n "${TELEMETRY_PATH}" ]] && write_env_line HG_TELEMETRY_PATH "${TELEMETRY_PATH}"
  [[ -n "${TAILSCALE_LAN_ROUTE}" ]] && write_env_line HG_TAILSCALE_LAN_ROUTE "${TAILSCALE_LAN_ROUTE}"
} >"${ENV_TEMP}"
chown root:home-gateway "${ENV_TEMP}"
chmod 0640 "${ENV_TEMP}"
mv -fT -- "${ENV_TEMP}" "${ENV_PATH}"
ENV_TEMP=""

ROUTING_ENV_TEMP="$(mktemp /etc/.home-gateway-routing.env.XXXXXX)"
{
  printf 'HG_MANAGED_BY=home-gateway-v1\n'
  write_env_line HG_LAN_INTERFACE "${LAN_INTERFACE}"
  write_env_line HG_LAN_CIDR "${LAN_CIDR}"
  write_env_line HG_LAN_IP "${LAN_IP}"
} >"${ROUTING_ENV_TEMP}"
chown root:root "${ROUTING_ENV_TEMP}"
chmod 0600 "${ROUTING_ENV_TEMP}"
mv -fT -- "${ROUTING_ENV_TEMP}" /etc/home-gateway-routing.env
ROUTING_ENV_TEMP=""
install -m 0644 "${SOURCE_DIR}/systemd/home-gateway.service" /etc/systemd/system/home-gateway.service
install -m 0644 "${SOURCE_DIR}/systemd/49-home-gateway.rules" /etc/polkit-1/rules.d/49-home-gateway.rules
install -d -m 0755 /usr/local/libexec /etc/systemd/system/sing-box.service.d
install -m 0755 "${SOURCE_DIR}/scripts/home-gateway-routing.sh" /usr/local/libexec/home-gateway-routing
install -m 0755 "${SOURCE_DIR}/scripts/routing_rules.py" /usr/local/libexec/home-gateway-routing-rules
install -m 0755 "${SOURCE_DIR}/scripts/home-gateway-subscription-import.py" /usr/local/libexec/home-gateway-subscription-import
install -m 0755 "${SOURCE_DIR}/scripts/home-gateway-ufw.py" /usr/local/libexec/home-gateway-ufw
install -m 0755 "${SOURCE_DIR}/scripts/ownership_state.py" /usr/local/libexec/home-gateway-ownership
install -m 0755 "${SOURCE_DIR}/scripts/singbox_version_check.py" /usr/local/libexec/home-gateway-singbox-version
install -m 0644 "${SOURCE_DIR}/systemd/sing-box-home-gateway.conf" /etc/systemd/system/sing-box.service.d/home-gateway.conf
install -m 0644 "${SOURCE_DIR}/systemd/home-gateway-routing.service" /etc/systemd/system/home-gateway-routing.service
install -m 0644 "${SOURCE_DIR}/systemd/home-gateway-subscription.service" /etc/systemd/system/home-gateway-subscription.service
install -m 0644 "${SOURCE_DIR}/systemd/home-gateway-subscription.path" /etc/systemd/system/home-gateway-subscription.path
if [[ ${WIFI_UPGRADE} -eq 1 ]]; then
  install -m 0755 "${SOURCE_DIR}/scripts/home-gateway-wifi.py" /opt/home-gateway/scripts/home-gateway-wifi.py
  for wifi_unit in home-gateway-wifi-network.service home-gateway-wifi-ap.service \
    home-gateway-wifi-dhcp.service home-gateway-wifi-status.service home-gateway-wifi-status.timer; do
    install -m 0644 "${SOURCE_DIR}/systemd/${wifi_unit}" "/etc/systemd/system/${wifi_unit}"
  done
fi
TMPFILES_TEMP="$(mktemp /etc/tmpfiles.d/.home-gateway-xtables.conf.XXXXXX)"
printf '# Managed by Home Gateway\nf /run/xtables.lock 0600 root root -\n' >"${TMPFILES_TEMP}"
chown root:root "${TMPFILES_TEMP}"
chmod 0644 "${TMPFILES_TEMP}"
mv -fT -- "${TMPFILES_TEMP}" /etc/tmpfiles.d/home-gateway-xtables.conf
systemd-tmpfiles --create /etc/tmpfiles.d/home-gateway-xtables.conf
if [[ -L /run/xtables.lock || ( -e /run/xtables.lock && ! -f /run/xtables.lock ) ]]; then
  echo "/run/xtables.lock 必须是普通文件，不能是符号链接。" >&2
  exit 1
fi
if [[ ! -e /run/xtables.lock ]]; then
  install -o root -g root -m 0600 /dev/null /run/xtables.lock
else
  xtables_owner="$(stat -c '%u' /run/xtables.lock)"
  xtables_mode="$((8#$(stat -c '%a' /run/xtables.lock)))"
  if [[ "${xtables_owner}" != "0" || $((xtables_mode & 8#022)) -ne 0 ]]; then
    echo "/run/xtables.lock 的属主或权限不安全。" >&2
    exit 1
  fi
fi

echo "[4/6] 开启 Linux 转发能力"
ROLLBACK_IPV4_FORWARD="$(sysctl -n net.ipv4.ip_forward)"
ROLLBACK_SRC_VALID_MARK="$(sysctl -n net.ipv4.conf.all.src_valid_mark)"
for rollback_value in "${ROLLBACK_IPV4_FORWARD}" "${ROLLBACK_SRC_VALID_MARK}"; do
  if [[ "${rollback_value}" != "0" && "${rollback_value}" != "1" ]]; then
    echo "无法安全记录本次安装前的内核运行状态。" >&2
    exit 1
  fi
done
SYSCTL_STATE_PATH=${SYSTEM_STATE_DIR}/sysctl-before-install.env
SINGBOX_ENABLE_STATE_PATH=${SYSTEM_STATE_DIR}/sing-box-enabled-before-install
SYSCTL_CONFIG_PATH=/etc/sysctl.d/90-home-gateway.conf
SYSCTL_MARKER='# Managed by Home Gateway; uninstall.sh may remove this file.'
install -d -o root -g root -m 0700 "${SYSTEM_STATE_DIR}"
if [[ -e "${SINGBOX_ENABLE_STATE_PATH}" ]]; then
  if [[ ! -f "${SINGBOX_ENABLE_STATE_PATH}" || -L "${SINGBOX_ENABLE_STATE_PATH}" ]] || \
     [[ "$(stat -c '%u' "${SINGBOX_ENABLE_STATE_PATH}")" != "0" ]] || \
     (( (8#$(stat -c '%a' "${SINGBOX_ENABLE_STATE_PATH}") & 8#022) != 0 )) || \
     [[ "$(stat -c '%h' "${SINGBOX_ENABLE_STATE_PATH}")" != "1" ]] || \
     [[ "$(stat -c '%s' "${SINGBOX_ENABLE_STATE_PATH}")" -gt 16 ]] || \
     ! [[ "$(cat "${SINGBOX_ENABLE_STATE_PATH}")" =~ ^(enabled|disabled)$ ]]; then
    echo "${SINGBOX_ENABLE_STATE_PATH} 不安全或内容无效。" >&2
    exit 1
  fi
else
  SINGBOX_ENABLE_TEMP="$(mktemp "${SYSTEM_STATE_DIR}/.sing-box-enabled.XXXXXX")"
  if [[ ${SINGBOX_WAS_ENABLED} -eq 1 ]]; then
    printf 'enabled\n' >"${SINGBOX_ENABLE_TEMP}"
  else
    printf 'disabled\n' >"${SINGBOX_ENABLE_TEMP}"
  fi
  chown root:root "${SINGBOX_ENABLE_TEMP}"
  chmod 0600 "${SINGBOX_ENABLE_TEMP}"
  mv -fT -- "${SINGBOX_ENABLE_TEMP}" "${SINGBOX_ENABLE_STATE_PATH}"
fi
if [[ -L "${SYSCTL_STATE_PATH}" || ( -e "${SYSCTL_STATE_PATH}" && ! -f "${SYSCTL_STATE_PATH}" ) ]]; then
  echo "${SYSCTL_STATE_PATH} 必须是普通文件，不能是符号链接。" >&2
  exit 1
fi
if [[ -e "${SYSCTL_STATE_PATH}" ]]; then
  sysctl_state_owner="$(stat -c '%u' "${SYSCTL_STATE_PATH}")"
  sysctl_state_mode="$((8#$(stat -c '%a' "${SYSCTL_STATE_PATH}")))"
  sysctl_state_size="$(stat -c '%s' "${SYSCTL_STATE_PATH}")"
  if [[ "${sysctl_state_owner}" != "0" || $((sysctl_state_mode & 8#022)) -ne 0 || ${sysctl_state_size} -gt 4096 ]]; then
    echo "${SYSCTL_STATE_PATH} 的属主、权限或大小不安全。" >&2
    exit 1
  fi
fi

classify_sysctl_config() {
  if [[ ! -e "${SYSCTL_CONFIG_PATH}" && ! -L "${SYSCTL_CONFIG_PATH}" ]]; then
    printf 'absent\n'
    return
  fi
  if [[ -L "${SYSCTL_CONFIG_PATH}" || ! -f "${SYSCTL_CONFIG_PATH}" ]]; then
    echo "${SYSCTL_CONFIG_PATH} 必须是普通文件，不能是符号链接。" >&2
    return 1
  fi
  local owner mode contents
  owner="$(stat -c '%u' "${SYSCTL_CONFIG_PATH}")"
  mode="$((8#$(stat -c '%a' "${SYSCTL_CONFIG_PATH}")))"
  if [[ "${owner}" != "0" || $((mode & 8#022)) -ne 0 ]]; then
    echo "${SYSCTL_CONFIG_PATH} 的属主或权限不安全。" >&2
    return 1
  fi
  contents="$(grep -Ev '^[[:space:]]*(#|$)' "${SYSCTL_CONFIG_PATH}" | tr -d ' \t\r')"
  if grep -Fxq "${SYSCTL_MARKER}" "${SYSCTL_CONFIG_PATH}"; then
    if [[ "$(grep -Fxc "${SYSCTL_MARKER}" "${SYSCTL_CONFIG_PATH}")" == "1" && \
          "${contents}" == $'net.ipv4.ip_forward=1\nnet.ipv4.conf.all.src_valid_mark=1' ]]; then
      printf 'managed\n'
      return
    fi
    echo "${SYSCTL_CONFIG_PATH} 含项目标记但内容已被修改；已拒绝覆盖管理员或损坏的配置。" >&2
    return 1
  fi
  if [[ "${contents}" == $'net.ipv4.ip_forward=1\nnet.ipv4.conf.all.src_valid_mark=1\nnet.ipv6.conf.all.forwarding=1' ]]; then
    printf 'legacy\n'
    return
  fi
  echo "${SYSCTL_CONFIG_PATH} 已存在且不是栖流管理的文件；为避免覆盖管理员配置，已中止。" >&2
  return 1
}

SYSCTL_CONFIG_KIND="$(classify_sysctl_config)"
if [[ ! -e "${SYSCTL_STATE_PATH}" ]]; then
  SYSCTL_STATE_TEMP="$(mktemp "${SYSTEM_STATE_DIR}/.sysctl-before-install.XXXXXX")"
  if [[ "${SYSCTL_CONFIG_KIND}" != "absent" ]]; then
    # Older Home Gateway versions did not record the pre-install values.  Do
    # not pretend the values already forced to 1 are the original settings.
    printf 'HG_SYSCTL_STATE_KNOWN=0\n' >"${SYSCTL_STATE_TEMP}"
  else
    {
      printf 'HG_SYSCTL_STATE_VERSION=2\n'
      printf 'HG_SYSCTL_STATE_KNOWN=1\n'
      printf 'net.ipv4.ip_forward=%s\n' "${ROLLBACK_IPV4_FORWARD}"
      printf 'net.ipv4.conf.all.src_valid_mark=%s\n' "${ROLLBACK_SRC_VALID_MARK}"
    } >"${SYSCTL_STATE_TEMP}"
  fi
  chown root:root "${SYSCTL_STATE_TEMP}"
  chmod 0600 "${SYSCTL_STATE_TEMP}"
  mv -fT -- "${SYSCTL_STATE_TEMP}" "${SYSCTL_STATE_PATH}"
fi
SYSCTL_CONFIG_TEMP="$(mktemp /etc/sysctl.d/.90-home-gateway.conf.XXXXXX)"
cat >"${SYSCTL_CONFIG_TEMP}" <<'EOF'
# Managed by Home Gateway; uninstall.sh may remove this file.
net.ipv4.ip_forward=1
net.ipv4.conf.all.src_valid_mark=1
EOF
chown root:root "${SYSCTL_CONFIG_TEMP}"
chmod 0644 "${SYSCTL_CONFIG_TEMP}"
if [[ "$(classify_sysctl_config)" != "${SYSCTL_CONFIG_KIND}" ]]; then
  rm -f -- "${SYSCTL_CONFIG_TEMP}"
  echo "${SYSCTL_CONFIG_PATH} 在安装过程中被并发修改，已拒绝覆盖。" >&2
  exit 1
fi
mv -fT -- "${SYSCTL_CONFIG_TEMP}" "${SYSCTL_CONFIG_PATH}"
sysctl -p "${SYSCTL_CONFIG_PATH}" >/dev/null

echo "[5/6] 启动管理台"
systemctl daemon-reload
systemctl enable sing-box.service home-gateway.service home-gateway-subscription.path >/dev/null
restore_wifi_enabled_state
if [[ -s "${SINGBOX_CONFIG}" ]]; then
  sing-box check -c "${SINGBOX_CONFIG}"
fi
systemctl start home-gateway.service home-gateway-subscription.path
if [[ -s "${SINGBOX_CONFIG}" ]] && systemctl is-active --quiet sing-box.service; then
  systemctl start home-gateway-routing.service
fi
if [[ ${TELEMETRY_WAS_ACTIVE} -eq 1 && -f /etc/systemd/system/home-gateway-telemetry.service ]]; then
  systemctl start home-gateway-telemetry.service
fi
restore_wifi_active_state
systemctl is-active --quiet home-gateway.service

echo "[6/6] 对账项目防火墙规则（仅局域网）"
/usr/bin/python3 /usr/local/libexec/home-gateway-ufw reconcile \
  --interface "${LAN_INTERFACE}" --cidr "${LAN_CIDR}" --admin-port "${LISTEN_PORT}" \
  --preserve-integrations || echo "UFW 规则对账失败；请检查 ufw status，管理页可能仅能在本机访问。" >&2

CORE_INSTALL_COMPLETE=1
APT_BOOTSTRAP_COMPLETE=1
if [[ "${CORE_BACKUP_DIR}" == /var/backups/.home-gateway-install.* && -d "${CORE_BACKUP_DIR}" && ! -L "${CORE_BACKUP_DIR}" ]]; then
  rm -rf -- "${CORE_BACKUP_DIR}"
fi
if [[ "${APT_BACKUP_DIR:-}" == /var/backups/.home-gateway-apt.* && -d "${APT_BACKUP_DIR}" && ! -L "${APT_BACKUP_DIR}" ]]; then
  rm -rf -- "${APT_BACKUP_DIR}"
fi

echo
echo "安装完成。"
echo "管理地址：http://${LAN_IP:-服务器IP}:${LISTEN_PORT}"
if [[ -s "${SINGBOX_CONFIG}" ]] && systemctl is-active --quiet sing-box.service; then
  echo "sing-box 已使用现有配置运行；安装器没有覆盖它的内容。"
else
  echo "安全待配置模式：透明路由尚未启用。请先在 8088 填入可用节点并点击应用配置。"
fi
if [[ ${STATE_EXISTS} -eq 0 ]]; then
  echo "初始密码：${ADMIN_PASSWORD}"
  echo "请立即登录并在系统设置页面修改密码；明文初始密码不会写入持久环境文件。"
else
  echo "已保留现有状态和管理密码；本次重装没有生成或显示无效的新密码。"
fi
echo
echo "注意：不要把 ${LISTEN_PORT} 端口映射到公网。"
