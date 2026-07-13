#!/usr/bin/env bash
set -euo pipefail
umask 077
PATH=/usr/sbin:/usr/bin:/sbin:/bin
export PATH

SOURCE_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")/.." && pwd -P)"

if [[ ${EUID} -ne 0 ]]; then
  echo "请使用 sudo 运行：sudo bash uninstall.sh" >&2
  exit 1
fi

MAINTENANCE_LOCK=/run/lock/home-gateway-maintenance.lock
if [[ -L "${MAINTENANCE_LOCK}" || ( -e "${MAINTENANCE_LOCK}" && ! -f "${MAINTENANCE_LOCK}" ) ]]; then
  echo "维护锁必须是普通文件且不能是符号链接：${MAINTENANCE_LOCK}" >&2
  exit 1
fi
if [[ ! -e "${MAINTENANCE_LOCK}" ]]; then
  install -o root -g root -m 0600 /dev/null "${MAINTENANCE_LOCK}"
fi
if [[ "$(stat -c '%u' "${MAINTENANCE_LOCK}")" != "0" ]] || \
   (( (8#$(stat -c '%a' "${MAINTENANCE_LOCK}") & 8#022) != 0 )); then
  echo "维护锁的属主或权限不安全。" >&2
  exit 1
fi
exec 9<>"${MAINTENANCE_LOCK}"
/usr/bin/flock -n 9 || { echo "另一个安装、集成或卸载任务正在运行。" >&2; exit 1; }

PURGE=0
case "${1:-}" in
  "") ;;
  --purge) PURGE=1 ;;
  *) echo "仅支持 --purge 参数。" >&2; exit 2 ;;
esac

SYSTEM_STATE_DIR=/var/lib/home-gateway-system
OWNERSHIP_STATE_PATH=${SYSTEM_STATE_DIR}/ownership-before-install.json
SYSCTL_STATE_PATH=${SYSTEM_STATE_DIR}/sysctl-before-install.env
SINGBOX_ENABLE_STATE_PATH=${SYSTEM_STATE_DIR}/sing-box-enabled-before-install
WIFI_MODE_STATUS_DIR=/var/lib/home-gateway-status
WIFI_MODE_MARKER_PATH=${WIFI_MODE_STATUS_DIR}/wifi-mode.json
SINGBOX_ENABLE_RESTORE=""
if [[ -f "${SINGBOX_ENABLE_STATE_PATH}" && ! -L "${SINGBOX_ENABLE_STATE_PATH}" ]]; then
  singbox_state_owner="$(stat -c '%u' "${SINGBOX_ENABLE_STATE_PATH}" 2>/dev/null || printf 'invalid')"
  singbox_state_mode="$(stat -c '%a' "${SINGBOX_ENABLE_STATE_PATH}" 2>/dev/null || printf 'invalid')"
  singbox_state_size="$(stat -c '%s' "${SINGBOX_ENABLE_STATE_PATH}" 2>/dev/null || printf '999')"
  if [[ "${singbox_state_owner}" == "0" && "${singbox_state_mode}" =~ ^[0-7]+$ ]] && \
     (( (8#${singbox_state_mode} & 8#022) == 0 )) && ((singbox_state_size <= 16)); then
    singbox_state_value="$(tr -d '\r\n' <"${SINGBOX_ENABLE_STATE_PATH}")"
    if [[ "${singbox_state_value}" == "enabled" || "${singbox_state_value}" == "disabled" ]]; then
      SINGBOX_ENABLE_RESTORE="${singbox_state_value}"
    fi
  fi
  [[ -n "${SINGBOX_ENABLE_RESTORE}" ]] || \
    echo "sing-box 启用状态快照不安全或无效；卸载不会猜测其原始状态。" >&2
fi

stop_unit() {
  local unit="$1"
  local load_state
  load_state="$(systemctl show "${unit}" -p LoadState --value 2>/dev/null || true)"
  [[ -z "${load_state}" || "${load_state}" == "not-found" ]] && return 0
  if ! systemctl stop "${unit}"; then
    if systemctl is-active --quiet "${unit}"; then
      echo "无法停止 ${unit}；为避免留下运行中的旧进程，卸载已中止。" >&2
      return 1
    fi
    echo "${unit} 的停止钩子报告失败，但进程已经退出；将继续执行显式规则清理。" >&2
  fi
  if systemctl is-active --quiet "${unit}"; then
    echo "${unit} 仍在运行；卸载已中止。" >&2
    return 1
  fi
  systemctl disable "${unit}" >/dev/null 2>&1 || true
}

remove_managed_file() {
  local path="$1" marker="$2" owner mode links size
  [[ ! -e "${path}" && ! -L "${path}" ]] && return 0
  if [[ -L "${path}" || ! -f "${path}" ]]; then
    echo "${path} 不是项目管理的普通文件，已保留。" >&2
    return 0
  fi
  owner="$(stat -c '%u' "${path}")"
  mode="$((8#$(stat -c '%a' "${path}")))"
  links="$(stat -c '%h' "${path}")"
  size="$(stat -c '%s' "${path}")"
  if [[ "${owner}" == "0" && $((mode & 8#022)) -eq 0 && "${links}" == "1" && \
        "${size}" -le 16777216 ]] && grep -Fqx -- "${marker}" "${path}"; then
    rm -f -- "${path}"
  else
    echo "${path} 缺少安全的项目所有权标记，已保留而未删除。" >&2
  fi
}

remove_wifi_mode_marker() {
  /usr/bin/python3 - "${WIFI_MODE_STATUS_DIR}" "${WIFI_MODE_MARKER_PATH}" <<'PY'
import grp
import json
import os
import pwd
import re
import stat
import sys

directory_path, marker_path = sys.argv[1:3]
marker_name = os.path.basename(marker_path)
nofollow = getattr(os, "O_NOFOLLOW", 0)
cloexec = getattr(os, "O_CLOEXEC", 0)


def fail(message):
    raise SystemExit(message)


if not os.path.lexists(directory_path):
    raise SystemExit(0)
try:
    account = pwd.getpwnam("home-gateway")
    group = grp.getgrnam("home-gateway")
except KeyError:
    fail("home-gateway 账户或组不存在，无法证明 Wi-Fi 模式标记的归属")
if account.pw_gid != group.gr_gid:
    fail("home-gateway 账户的主组不符合预期")

try:
    directory_fd = os.open(
        directory_path,
        os.O_RDONLY | getattr(os, "O_DIRECTORY", 0) | cloexec | nofollow,
    )
except FileNotFoundError:
    raise SystemExit(0)
except OSError as exc:
    fail(f"Wi-Fi 模式状态路径不是可安全清理的真实目录：{exc}")
try:
    directory = os.fstat(directory_fd)
    if not stat.S_ISDIR(directory.st_mode) or directory.st_uid != account.pw_uid \
            or directory.st_gid != group.gr_gid or stat.S_IMODE(directory.st_mode) != 0o750:
        fail("Wi-Fi 模式状态目录的属主或权限不符合项目格式")
    try:
        before = os.stat(marker_name, dir_fd=directory_fd, follow_symlinks=False)
    except FileNotFoundError:
        raise SystemExit(0)
    if not stat.S_ISREG(before.st_mode) or before.st_nlink != 1:
        fail("Wi-Fi 模式标记不是项目管理的单链接普通文件")
    if before.st_uid != account.pw_uid or before.st_gid != group.gr_gid \
            or stat.S_IMODE(before.st_mode) != 0o640 or before.st_size > 128:
        fail("Wi-Fi 模式标记的属主、权限或大小不符合项目格式")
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
        fail("Wi-Fi 模式标记的字段不符合项目格式")
    if type(payload["interface"]) is not str or \
            re.fullmatch(r"[A-Za-z0-9_.-]{1,15}", payload["interface"]) is None:
        fail("Wi-Fi 模式标记的接口名不符合项目格式")
    if type(payload["mode"]) is not str or payload["mode"] not in {"smart", "direct"}:
        fail("Wi-Fi 模式标记的模式不符合项目格式")
    if type(payload["version"]) is not int or payload["version"] != 1:
        fail("Wi-Fi 模式标记的版本不符合项目格式")
    canonical = (json.dumps(payload, separators=(",", ":"), sort_keys=True) + "\n").encode("utf-8")
    if raw != canonical:
        fail("Wi-Fi 模式标记不是项目生成的规范格式")
    current = os.stat(marker_name, dir_fd=directory_fd, follow_symlinks=False)
    if (current.st_dev, current.st_ino, current.st_mode, current.st_nlink, current.st_uid,
            current.st_gid, current.st_size, current.st_mtime_ns, current.st_ctime_ns) != \
            (before.st_dev, before.st_ino, before.st_mode, before.st_nlink, before.st_uid,
             before.st_gid, before.st_size, before.st_mtime_ns, before.st_ctime_ns):
        fail("Wi-Fi 模式标记在删除前发生变化")
    os.unlink(marker_name, dir_fd=directory_fd)
    os.fsync(directory_fd)
finally:
    os.close(directory_fd)
PY
}

has_nested_mount() {
  /usr/bin/python3 - "$1" <<'PY'
import re
import sys

prefix = sys.argv[1].rstrip("/") or "/"
with open("/proc/self/mountinfo", encoding="utf-8", errors="strict") as stream:
    for line in stream:
        fields = line.split()
        if len(fields) < 5:
            continue
        mount = re.sub(r"\\([0-7]{3})", lambda item: chr(int(item.group(1), 8)), fields[4])
        if mount == prefix or mount.startswith(prefix + "/"):
            raise SystemExit(0)
raise SystemExit(1)
PY
}

echo "[1/6] 停止栖流服务"
stop_unit home-gateway-wifi-status.timer
stop_unit home-gateway-wifi-status.service
stop_unit home-gateway-wifi-dhcp.service
stop_unit home-gateway-wifi-ap.service
stop_unit home-gateway-wifi-network.service
stop_unit home-gateway-subscription.path
stop_unit home-gateway-subscription.service
stop_unit home-gateway-telemetry.service
stop_unit home-gateway.service
stop_unit home-gateway-routing.service

if id -u home-gateway >/dev/null 2>&1; then
  gateway_uid="$(id -u home-gateway)"
  /usr/bin/pkill -TERM -u "${gateway_uid}" 2>/dev/null || true
  sleep 1
  /usr/bin/pkill -KILL -u "${gateway_uid}" 2>/dev/null || true
  if /usr/bin/pgrep -u "${gateway_uid}" >/dev/null 2>&1; then
    echo "home-gateway 账户仍有残留进程；卸载在修改权限前中止。" >&2
    exit 1
  fi
fi

OWNERSHIP_HELPER=""
if [[ -x /usr/local/libexec/home-gateway-ownership && ! -L /usr/local/libexec/home-gateway-ownership ]]; then
  OWNERSHIP_HELPER=/usr/local/libexec/home-gateway-ownership
elif [[ -f "${SOURCE_DIR}/scripts/ownership_state.py" && ! -L "${SOURCE_DIR}/scripts/ownership_state.py" ]]; then
  OWNERSHIP_HELPER="${SOURCE_DIR}/scripts/ownership_state.py"
fi
if [[ -e "${OWNERSHIP_STATE_PATH}" || -L "${OWNERSHIP_STATE_PATH}" ]]; then
  [[ -n "${OWNERSHIP_HELPER}" ]] || {
    echo "缺少权限恢复助手；为避免带着残留权限继续卸载，已中止。" >&2
    exit 1
  }
  /usr/bin/python3 "${OWNERSHIP_HELPER}" --state "${OWNERSHIP_STATE_PATH}" restore
fi

echo "[2/6] 撤销路由、采集与防火墙规则"
if [[ -x /usr/local/libexec/home-gateway-ufw ]]; then
  /usr/bin/python3 /usr/local/libexec/home-gateway-ufw clear || \
    echo "UFW 状态文件无效或规则清理失败；将继续执行受限的兼容清理。" >&2
fi
if [[ -x /usr/local/libexec/home-gateway-routing ]]; then
  /usr/local/libexec/home-gateway-routing --clear 2>/dev/null || true
fi
if command -v iptables >/dev/null 2>&1; then
  if iptables -w 5 -nL HG-SINGBOX-IN >/dev/null 2>&1 || \
     iptables -w 5 -nL HG-SINGBOX-FWD >/dev/null 2>&1; then
    echo "仍存在同名 iptables 链；受管 helper 未能证明所有权，因此卸载器没有盲目删除管理员规则。" >&2
  fi
fi
if command -v nft >/dev/null 2>&1; then
  if nft -j list table inet home_gateway_telemetry 2>/dev/null | /usr/bin/python3 -c '
import ipaddress, json, re, sys
document = json.load(sys.stdin)
comments = [item["table"].get("comment", "") for item in document.get("nftables", [])
            if isinstance(item, dict) and isinstance(item.get("table"), dict)
            and item["table"].get("family") == "inet"
            and item["table"].get("name") == "home_gateway_telemetry"]
def owned(value):
    match = re.fullmatch(r"home-gateway-telemetry-v1:(.+)", str(value))
    if not match:
        match = re.fullmatch(r"home-gateway-telemetry-v2:(.+):([0-9a-f]{32})", str(value))
    if not match:
        return False
    try:
        network = ipaddress.ip_network(match.group(1), strict=True)
    except ValueError:
        return False
    private = tuple(map(ipaddress.ip_network, ("10.0.0.0/8", "172.16.0.0/12", "192.168.0.0/16")))
    return network.version == 4 and network.prefixlen >= 16 and any(network.subnet_of(item) for item in private)
raise SystemExit(0 if len(comments) == 1 and owned(comments[0]) else 1)
'; then
    nft delete table inet home_gateway_telemetry
  elif nft list table inet home_gateway_telemetry >/dev/null 2>&1; then
    echo "同名遥测表没有栖流标记，已保留而未接管。" >&2
  fi
fi

# Releases before 0.1.1 had no rule inventory.  Remove only their exact fixed
# grammar so an inactive UFW cannot silently retain rules until the next boot.
UFW_BIN=""
for ufw_candidate in /usr/sbin/ufw /usr/bin/ufw; do
  if [[ -x "${ufw_candidate}" && -f "${ufw_candidate}" ]]; then
    UFW_BIN="${ufw_candidate}"
    break
  fi
done
LEGACY_ADMIN_PORT=8088
LAN_RULE_INTERFACE=""
LAN_RULE_CIDR=""
if [[ -x /usr/bin/python3 ]]; then
  mapfile -t legacy_network < <(/usr/bin/python3 - /etc/home-gateway.env /etc/home-gateway-routing.env <<'PY'
import ipaddress
import os
import re
import shlex
import stat
import sys

def values(path):
    try:
        metadata = os.lstat(path)
        if not stat.S_ISREG(metadata.st_mode) or metadata.st_uid != 0 or metadata.st_mode & 0o022 \
                or metadata.st_size > 1024 * 1024:
            return {}
        text = open(path, encoding="utf-8", errors="strict").read()
    except (OSError, UnicodeError):
        return {}
    result = {}
    for line in text.splitlines():
        match = re.fullmatch(r"[ \t]*([A-Z][A-Z0-9_]*)[ \t]*=(.*)", line)
        if not match:
            continue
        try:
            parts = shlex.split(match.group(2), posix=True)
        except ValueError:
            continue
        result[match.group(1)] = " ".join(parts)
    return result

core = values(sys.argv[1])
routing = values(sys.argv[2])
port = core.get("HG_LISTEN_PORT", "8088")
interface = routing.get("HG_LAN_INTERFACE", "")
cidr = routing.get("HG_LAN_CIDR", "")
if not port.isascii() or not port.isdigit() or not 1024 <= int(port) <= 65535:
    port = "8088"
if not re.fullmatch(r"[A-Za-z0-9_.:-]{1,32}", interface):
    interface = ""
try:
    network = ipaddress.ip_network(cidr, strict=False)
    private = tuple(map(ipaddress.ip_network, ("10.0.0.0/8", "172.16.0.0/12", "192.168.0.0/16")))
    if network.version != 4 or network.prefixlen < 16 or not any(network.subnet_of(item) for item in private):
        cidr = ""
    else:
        cidr = str(network)
except ValueError:
    cidr = ""
print(port)
print(interface)
print(cidr)
PY
  )
  LEGACY_ADMIN_PORT="${legacy_network[0]:-8088}"
  LAN_RULE_INTERFACE="${legacy_network[1]:-}"
  LAN_RULE_CIDR="${legacy_network[2]:-}"
fi
if [[ -n "${UFW_BIN}" ]]; then
  for legacy_cidr in 10.0.0.0/8 172.16.0.0/12 192.168.0.0/16; do
    "${UFW_BIN}" --force delete allow from "${legacy_cidr}" to any port "${LEGACY_ADMIN_PORT}" \
      proto tcp comment 'Home Gateway admin' >/dev/null 2>&1 || true
  done
  "${UFW_BIN}" --force delete allow in on tailscale0 to any port "${LEGACY_ADMIN_PORT}" \
    proto tcp comment 'Home Gateway via Tailscale' >/dev/null 2>&1 || true
  if [[ -n "${LAN_RULE_INTERFACE}" && -n "${LAN_RULE_CIDR}" ]]; then
    "${UFW_BIN}" --force delete allow in on "${LAN_RULE_INTERFACE}" from "${LAN_RULE_CIDR}" \
      to any port "${LEGACY_ADMIN_PORT}" proto tcp comment 'Home Gateway admin' >/dev/null 2>&1 || true
    for dns_proto in udp tcp; do
      "${UFW_BIN}" --force delete allow in on "${LAN_RULE_INTERFACE}" from "${LAN_RULE_CIDR}" \
        to any port 53 proto "${dns_proto}" comment 'AdGuard Home DNS' >/dev/null 2>&1 || true
    done
  fi
fi

echo "[3/6] 恢复安装前的内核转发状态"
SYSCTL_CONFIG_PATH=/etc/sysctl.d/90-home-gateway.conf
SYSCTL_MARKER='# Managed by Home Gateway; uninstall.sh may remove this file.'
SYSCTL_CONFIG_REMOVED=1
if [[ -e "${SYSCTL_CONFIG_PATH}" || -L "${SYSCTL_CONFIG_PATH}" ]]; then
  SYSCTL_MANAGED_CONTENTS=""
  if [[ -f "${SYSCTL_CONFIG_PATH}" && ! -L "${SYSCTL_CONFIG_PATH}" ]]; then
    SYSCTL_MANAGED_CONTENTS="$(grep -Ev '^[[:space:]]*(#|$)' "${SYSCTL_CONFIG_PATH}" | tr -d ' \t\r')"
  fi
  if [[ -f "${SYSCTL_CONFIG_PATH}" && ! -L "${SYSCTL_CONFIG_PATH}" ]] && \
     [[ "$(grep -Fxc "${SYSCTL_MARKER}" "${SYSCTL_CONFIG_PATH}" || true)" == "1" ]] && \
     [[ "${SYSCTL_MANAGED_CONTENTS}" == $'net.ipv4.ip_forward=1\nnet.ipv4.conf.all.src_valid_mark=1' ]]; then
      rm -f -- "${SYSCTL_CONFIG_PATH}"
  else
    SYSCTL_CONFIG_REMOVED=0
    echo "${SYSCTL_CONFIG_PATH} 不是栖流管理的普通文件，已保留且不会自动恢复运行值。" >&2
  fi
fi
SYSCTL_STATE_RESTORED=0
if [[ -f "${SYSCTL_STATE_PATH}" && ! -L "${SYSCTL_STATE_PATH}" ]]; then
  state_owner="$(stat -c '%u' "${SYSCTL_STATE_PATH}" 2>/dev/null || printf 'invalid')"
  state_mode="$(stat -c '%a' "${SYSCTL_STATE_PATH}" 2>/dev/null || printf 'invalid')"
  if [[ "${state_owner}" == "0" && "${state_mode}" =~ ^[0-7]+$ ]]; then
    if (( (8#${state_mode} & 8#022) == 0 )) && [[ ${SYSCTL_CONFIG_REMOVED} -eq 1 ]]; then
      known_count="$(grep -c '^HG_SYSCTL_STATE_KNOWN=1$' "${SYSCTL_STATE_PATH}" || true)"
      if [[ "${known_count}" == "1" ]]; then
        SYSCTL_RESTORE_FAILED=0
        restore_sysctl() {
          local key="$1" values=()
          mapfile -t values < <(sed -n "s/^${key}=\\([01]\\)$/\\1/p" "${SYSCTL_STATE_PATH}")
          if [[ ${#values[@]} -ne 1 ]]; then
            echo "内核状态快照中的 ${key} 无效；未自动修改该值。" >&2
            SYSCTL_RESTORE_FAILED=1
            return
          fi
          if ! sysctl -w "${key}=${values[0]}" >/dev/null; then
            echo "无法恢复 ${key}，请稍后手动检查。" >&2
            SYSCTL_RESTORE_FAILED=1
          fi
        }
        restore_sysctl net.ipv4.ip_forward
        restore_sysctl net.ipv4.conf.all.src_valid_mark
        if ! grep -Fxq 'HG_SYSCTL_STATE_VERSION=2' "${SYSCTL_STATE_PATH}"; then
          restore_sysctl net.ipv6.conf.all.forwarding
        fi
        [[ ${SYSCTL_RESTORE_FAILED} -eq 0 ]] && SYSCTL_STATE_RESTORED=1
      elif [[ "$(grep -c '^HG_SYSCTL_STATE_KNOWN=0$' "${SYSCTL_STATE_PATH}" || true)" == "1" ]]; then
        SYSCTL_STATE_RESTORED=1
        echo "这是从旧版本升级的安装，缺少安装前快照；已移除持久规则，但没有猜测原来的转发值。" >&2
      else
        echo "内核状态快照内容无效；已保留快照供管理员检查。" >&2
      fi
    else
      echo "内核状态快照权限不安全；已忽略，未使用其中内容。" >&2
    fi
  else
    echo "内核状态快照权限不安全；已忽略，未使用其中内容。" >&2
  fi
else
  echo "没有找到安装前的内核状态快照；已移除持久规则，但未修改当前运行值。" >&2
fi
if [[ ${SYSCTL_STATE_RESTORED} -eq 1 ]]; then
  rm -f -- "${SYSCTL_STATE_PATH}"
  rmdir -- "${SYSTEM_STATE_DIR}" 2>/dev/null || true
else
  echo "内核状态未完整恢复；快照保留在 ${SYSCTL_STATE_PATH}。" >&2
fi

echo "[4/6] 移除项目服务和程序"
ADGUARD_RESTART_AFTER_UNINSTALL=0
ADGUARD_UNIT_BACKUP=${SYSTEM_STATE_DIR}/AdGuardHome.service.before-home-gateway
ADGUARD_UNIT_STATE=${SYSTEM_STATE_DIR}/AdGuardHome.service.before-home-gateway.state
ADGUARD_RESTORE_UID=0
ADGUARD_RESTORE_GID=0
ADGUARD_RESTORE_MODE=0644
ADGUARD_RESTORE_ENABLED=""
ADGUARD_RESTORE_ACTIVE=""
ADGUARD_RESTORE_CONFIG_PRESENT=0
ADGUARD_RESTORE_CONFIG_UID=0
ADGUARD_RESTORE_CONFIG_GID=0
ADGUARD_RESTORE_CONFIG_MODE=000
ADGUARD_RESTORE_OPT_PRESENT=0
ADGUARD_RESTORE_OPT_UID=0
ADGUARD_RESTORE_OPT_GID=0
ADGUARD_RESTORE_OPT_MODE=000
ADGUARD_RESTORE_DATA_PRESENT=0
ADGUARD_RESTORE_DATA_UID=0
ADGUARD_RESTORE_DATA_GID=0
ADGUARD_RESTORE_DATA_MODE=000
if [[ -f "${ADGUARD_UNIT_STATE}" && ! -L "${ADGUARD_UNIT_STATE}" ]] && \
   [[ "$(stat -c '%u' "${ADGUARD_UNIT_STATE}")" == "0" ]] && \
   (( (8#$(stat -c '%a' "${ADGUARD_UNIT_STATE}") & 8#022) == 0 )) && \
   [[ "$(stat -c '%h' "${ADGUARD_UNIT_STATE}")" == "1" ]] && \
   [[ "$(stat -c '%s' "${ADGUARD_UNIT_STATE}")" -le 1024 ]]; then
  state_version="$(sed -n 's/^version=\([0-9][0-9]*\)$/\1/p' "${ADGUARD_UNIT_STATE}")"
  state_uid="$(sed -n 's/^uid=\([0-9][0-9]*\)$/\1/p' "${ADGUARD_UNIT_STATE}")"
  state_gid="$(sed -n 's/^gid=\([0-9][0-9]*\)$/\1/p' "${ADGUARD_UNIT_STATE}")"
  state_unit_mode="$(sed -n 's/^mode=\([0-7][0-7][0-7][0-7]*\)$/\1/p' "${ADGUARD_UNIT_STATE}")"
  state_enabled="$(sed -n 's/^enabled=\([01]\)$/\1/p' "${ADGUARD_UNIT_STATE}")"
  state_active="$(sed -n 's/^active=\([01]\)$/\1/p' "${ADGUARD_UNIT_STATE}")"
  state_config_present="$(sed -n 's/^config_present=\([01]\)$/\1/p' "${ADGUARD_UNIT_STATE}")"
  state_config_uid="$(sed -n 's/^config_uid=\([0-9][0-9]*\)$/\1/p' "${ADGUARD_UNIT_STATE}")"
  state_config_gid="$(sed -n 's/^config_gid=\([0-9][0-9]*\)$/\1/p' "${ADGUARD_UNIT_STATE}")"
  state_config_mode="$(sed -n 's/^config_mode=\([0-7][0-7][0-7][0-7]*\)$/\1/p' "${ADGUARD_UNIT_STATE}")"
  state_opt_present="$(sed -n 's/^opt_present=\([01]\)$/\1/p' "${ADGUARD_UNIT_STATE}")"
  state_opt_uid="$(sed -n 's/^opt_uid=\([0-9][0-9]*\)$/\1/p' "${ADGUARD_UNIT_STATE}")"
  state_opt_gid="$(sed -n 's/^opt_gid=\([0-9][0-9]*\)$/\1/p' "${ADGUARD_UNIT_STATE}")"
  state_opt_mode="$(sed -n 's/^opt_mode=\([0-7][0-7][0-7][0-7]*\)$/\1/p' "${ADGUARD_UNIT_STATE}")"
  state_data_present="$(sed -n 's/^data_present=\([01]\)$/\1/p' "${ADGUARD_UNIT_STATE}")"
  state_data_uid="$(sed -n 's/^data_uid=\([0-9][0-9]*\)$/\1/p' "${ADGUARD_UNIT_STATE}")"
  state_data_gid="$(sed -n 's/^data_gid=\([0-9][0-9]*\)$/\1/p' "${ADGUARD_UNIT_STATE}")"
  state_data_mode="$(sed -n 's/^data_mode=\([0-7][0-7][0-7][0-7]*\)$/\1/p' "${ADGUARD_UNIT_STATE}")"
  if [[ "${state_version}" =~ ^[12]$ && "${state_uid}" == "0" && "${state_gid}" =~ ^[0-9]+$ && \
        "${state_unit_mode}" =~ ^[0-7]{3,4}$ && "${state_enabled}" =~ ^[01]$ && "${state_active}" =~ ^[01]$ && \
        "${state_config_present}" =~ ^[01]$ && "${state_config_uid}" =~ ^[0-9]+$ && \
        "${state_config_gid}" =~ ^[0-9]+$ && "${state_config_mode}" =~ ^[0-7]{3,4}$ ]] && \
     { [[ "${state_version}" == "1" && "$(wc -l <"${ADGUARD_UNIT_STATE}")" -eq 10 ]] || \
       [[ "${state_version}" == "2" && "$(wc -l <"${ADGUARD_UNIT_STATE}")" -eq 18 && \
          "${state_opt_present}" =~ ^[01]$ && "${state_opt_uid}" =~ ^[0-9]+$ && \
          "${state_opt_gid}" =~ ^[0-9]+$ && "${state_opt_mode}" =~ ^[0-7]{3,4}$ && \
          "${state_data_present}" =~ ^[01]$ && "${state_data_uid}" =~ ^[0-9]+$ && \
          "${state_data_gid}" =~ ^[0-9]+$ && "${state_data_mode}" =~ ^[0-7]{3,4}$ ]]; } && \
     (( (8#${state_unit_mode} & 8#022) == 0 )) && (( (8#${state_config_mode} & 8#022) == 0 )) && \
     { [[ "${state_version}" == "1" ]] || \
       (( (8#${state_opt_mode} & 8#022) == 0 && (8#${state_data_mode} & 8#022) == 0 )); }; then
    ADGUARD_RESTORE_UID="${state_uid}"
    ADGUARD_RESTORE_GID="${state_gid}"
    ADGUARD_RESTORE_MODE="${state_unit_mode}"
    ADGUARD_RESTORE_ENABLED="${state_enabled}"
    ADGUARD_RESTORE_ACTIVE="${state_active}"
    ADGUARD_RESTORE_CONFIG_PRESENT="${state_config_present}"
    ADGUARD_RESTORE_CONFIG_UID="${state_config_uid}"
    ADGUARD_RESTORE_CONFIG_GID="${state_config_gid}"
    ADGUARD_RESTORE_CONFIG_MODE="${state_config_mode}"
    if [[ "${state_version}" == "2" ]]; then
      ADGUARD_RESTORE_OPT_PRESENT="${state_opt_present}"
      ADGUARD_RESTORE_OPT_UID="${state_opt_uid}"
      ADGUARD_RESTORE_OPT_GID="${state_opt_gid}"
      ADGUARD_RESTORE_OPT_MODE="${state_opt_mode}"
      ADGUARD_RESTORE_DATA_PRESENT="${state_data_present}"
      ADGUARD_RESTORE_DATA_UID="${state_data_uid}"
      ADGUARD_RESTORE_DATA_GID="${state_data_gid}"
      ADGUARD_RESTORE_DATA_MODE="${state_data_mode}"
    fi
  else
    echo "AdGuard unit 恢复状态内容无效；将恢复安全权限，但不猜测原来的启用状态。" >&2
  fi
fi
if [[ -f "${ADGUARD_UNIT_BACKUP}" && ! -L "${ADGUARD_UNIT_BACKUP}" ]] && \
   [[ -f /etc/systemd/system/AdGuardHome.service && ! -L /etc/systemd/system/AdGuardHome.service ]] && \
   grep -Fq '# Managed by Home Gateway' /etc/systemd/system/AdGuardHome.service; then
  backup_owner="$(stat -c '%u' "${ADGUARD_UNIT_BACKUP}")"
  backup_mode="$((8#$(stat -c '%a' "${ADGUARD_UNIT_BACKUP}")))"
  backup_links="$(stat -c '%h' "${ADGUARD_UNIT_BACKUP}")"
  backup_size="$(stat -c '%s' "${ADGUARD_UNIT_BACKUP}")"
  if [[ "${backup_owner}" == "0" && $((backup_mode & 8#022)) -eq 0 && \
        "${backup_links}" == "1" && "${backup_size}" -le 1048576 ]]; then
    if [[ -z "${ADGUARD_RESTORE_ACTIVE}" ]] && systemctl is-active --quiet AdGuardHome.service; then
      ADGUARD_RESTART_AFTER_UNINSTALL=1
    elif [[ "${ADGUARD_RESTORE_ACTIVE}" == "1" ]]; then
      ADGUARD_RESTART_AFTER_UNINSTALL=1
    fi
    ADGUARD_CAN_RESTORE=1
    if ! systemctl stop AdGuardHome.service; then
      if systemctl is-active --quiet AdGuardHome.service; then
        ADGUARD_CAN_RESTORE=0
        echo "AdGuardHome.service 无法停止；已保留当前 unit 与恢复备份，不会强行覆盖运行中文件。" >&2
      fi
    fi
    if [[ ${ADGUARD_CAN_RESTORE} -eq 1 ]]; then
    ADGUARD_METADATA_RESTORE_FAILED=0
    if [[ ${ADGUARD_RESTORE_CONFIG_PRESENT} -eq 1 && -f /var/lib/AdGuardHome/AdGuardHome.yaml && \
          ! -L /var/lib/AdGuardHome/AdGuardHome.yaml ]]; then
      if ! /usr/bin/python3 - /var/lib/AdGuardHome/AdGuardHome.yaml \
        "${ADGUARD_RESTORE_CONFIG_UID}" "${ADGUARD_RESTORE_CONFIG_GID}" "${ADGUARD_RESTORE_CONFIG_MODE}" <<'PY'
import os
import stat
import sys

flags = os.O_RDONLY | getattr(os, "O_CLOEXEC", 0) | getattr(os, "O_NOFOLLOW", 0)
descriptor = os.open(sys.argv[1], flags)
try:
    metadata = os.fstat(descriptor)
    current = os.lstat(sys.argv[1])
    if not stat.S_ISREG(metadata.st_mode) or metadata.st_nlink != 1 \
            or current.st_dev != metadata.st_dev or current.st_ino != metadata.st_ino:
        raise SystemExit("AdGuard config metadata cannot be restored safely")
    os.fchown(descriptor, int(sys.argv[2]), int(sys.argv[3]))
    os.fchmod(descriptor, int(sys.argv[4], 8))
finally:
    os.close(descriptor)
PY
      then
        ADGUARD_METADATA_RESTORE_FAILED=1
        echo "AdGuard 配置元数据无法安全恢复；已继续保留恢复证据。" >&2
      fi
    elif [[ ${ADGUARD_RESTORE_CONFIG_PRESENT} -eq 1 ]]; then
      ADGUARD_METADATA_RESTORE_FAILED=1
      echo "原 AdGuard 配置已不存在，无法恢复其元数据；将继续恢复 unit。" >&2
    fi
    if [[ ${ADGUARD_RESTORE_DATA_PRESENT} -eq 1 ]]; then
      if [[ -d /var/lib/AdGuardHome && ! -L /var/lib/AdGuardHome ]]; then
        if ! chown "${ADGUARD_RESTORE_DATA_UID}:${ADGUARD_RESTORE_DATA_GID}" /var/lib/AdGuardHome || \
           ! chmod "${ADGUARD_RESTORE_DATA_MODE}" /var/lib/AdGuardHome; then
          ADGUARD_METADATA_RESTORE_FAILED=1
          echo "AdGuard 数据目录元数据恢复失败；已继续保留恢复证据。" >&2
        fi
      else
        ADGUARD_METADATA_RESTORE_FAILED=1
        echo "原 AdGuard 数据目录已不存在，无法恢复目录元数据。" >&2
      fi
    fi
    if [[ ${ADGUARD_RESTORE_OPT_PRESENT} -eq 1 ]]; then
      if [[ -d /opt/AdGuardHome && ! -L /opt/AdGuardHome ]]; then
        if ! chown "${ADGUARD_RESTORE_OPT_UID}:${ADGUARD_RESTORE_OPT_GID}" /opt/AdGuardHome || \
           ! chmod "${ADGUARD_RESTORE_OPT_MODE}" /opt/AdGuardHome; then
          ADGUARD_METADATA_RESTORE_FAILED=1
          echo "AdGuard 程序目录元数据恢复失败；已继续保留恢复证据。" >&2
        fi
      else
        ADGUARD_METADATA_RESTORE_FAILED=1
        echo "原 AdGuard 程序目录已不存在，无法恢复目录元数据。" >&2
      fi
    fi
    if install -o "${ADGUARD_RESTORE_UID}" -g "${ADGUARD_RESTORE_GID}" -m "${ADGUARD_RESTORE_MODE}" \
      "${ADGUARD_UNIT_BACKUP}" /etc/systemd/system/AdGuardHome.service; then
      rm -f -- "${ADGUARD_UNIT_BACKUP}"
      if [[ -n "${ADGUARD_RESTORE_ENABLED}" && ${ADGUARD_METADATA_RESTORE_FAILED} -eq 0 ]]; then
        rm -f -- "${ADGUARD_UNIT_STATE}"
      fi
      echo "已恢复安装前的自定义 AdGuardHome.service。"
    else
      echo "AdGuard 自定义 unit 恢复失败；当前文件和备份均已保留。" >&2
    fi
    fi
  else
    echo "AdGuard unit 备份权限不安全，已保留当前 unit 和备份供人工检查。" >&2
  fi
fi
for managed_unit in \
  /etc/systemd/system/home-gateway.service \
  /etc/systemd/system/home-gateway-routing.service \
  /etc/systemd/system/home-gateway-subscription.service \
  /etc/systemd/system/home-gateway-subscription.path \
  /etc/systemd/system/home-gateway-telemetry.service \
  /etc/systemd/system/home-gateway-wifi-network.service \
  /etc/systemd/system/home-gateway-wifi-ap.service \
  /etc/systemd/system/home-gateway-wifi-dhcp.service \
  /etc/systemd/system/home-gateway-wifi-status.service \
  /etc/systemd/system/home-gateway-wifi-status.timer \
  /etc/systemd/system/sing-box.service.d/home-gateway.conf; do
  remove_managed_file "${managed_unit}" '# Managed by Home Gateway'
done
remove_managed_file /opt/home-gateway/scripts/home-gateway-wifi.py '# Managed by Home Gateway'
rmdir -- /opt/home-gateway/scripts 2>/dev/null || true
remove_managed_file /etc/tmpfiles.d/home-gateway-xtables.conf '# Managed by Home Gateway'
remove_managed_file /etc/home-gateway-routing.env 'HG_MANAGED_BY=home-gateway-v1'
remove_managed_file /etc/home-gateway-telemetry.env 'HG_MANAGED_BY=home-gateway-v1'
remove_managed_file /etc/polkit-1/rules.d/49-home-gateway.rules '// Managed by Home Gateway'
remove_managed_file /etc/apt/preferences.d/home-gateway-sing-box '# Managed by Home Gateway'
for managed_helper in \
  /usr/local/libexec/home-gateway-routing \
  /usr/local/libexec/home-gateway-routing-rules \
  /usr/local/libexec/home-gateway-subscription-import \
  /usr/local/libexec/home-gateway-ufw \
  /usr/local/libexec/home-gateway-singbox-version; do
  remove_managed_file "${managed_helper}" '# Managed by Home Gateway'
done
rmdir -- /etc/systemd/system/sing-box.service.d /usr/local/libexec 2>/dev/null || true
rm -rf -- /run/home-gateway /run/home-gateway-subscription /run/home-gateway-subscription-root
if remove_wifi_mode_marker; then
  rmdir -- "${WIFI_MODE_STATUS_DIR}" 2>/dev/null || true
else
  echo "${WIFI_MODE_MARKER_PATH} 未通过严格的项目格式校验，已原样保留。" >&2
fi
if [[ -d /opt/home-gateway && ! -L /opt/home-gateway && \
      -f /opt/home-gateway/.home-gateway-managed && ! -L /opt/home-gateway/.home-gateway-managed ]] && \
   [[ "$(stat -c '%u:%a:%h' /opt/home-gateway/.home-gateway-managed)" == "0:644:1" ]] && \
   grep -Fxq 'home-gateway-install-root-v1' /opt/home-gateway/.home-gateway-managed; then
  if has_nested_mount /opt/home-gateway; then
    echo "/opt/home-gateway 内存在挂载点，已保留整个目录以避免跨挂载删除。" >&2
  else
    rm -rf -- /opt/home-gateway
  fi
elif [[ -e /opt/home-gateway || -L /opt/home-gateway ]]; then
  echo "/opt/home-gateway 缺少安全的项目根标记，已保留而未递归删除。" >&2
fi

echo "[5/6] 处理用户配置"
if [[ ${PURGE} -eq 1 ]]; then
  rm -f -- /etc/home-gateway.env
  if [[ -f /etc/home-gateway-wifi.env || -L /etc/home-gateway-wifi.env ]]; then
    rm -f -- /etc/home-gateway-wifi.env
  elif [[ -e /etc/home-gateway-wifi.env ]]; then
    echo "/etc/home-gateway-wifi.env 不是普通文件，已保留而未递归删除。" >&2
  fi
  for wifi_user_dir in /etc/home-gateway-wifi /var/lib/home-gateway-wifi; do
    if [[ -L "${wifi_user_dir}" ]]; then
      rm -f -- "${wifi_user_dir}"
    elif [[ -d "${wifi_user_dir}" ]]; then
      if has_nested_mount "${wifi_user_dir}"; then
        echo "${wifi_user_dir} 内存在挂载点，已保留而未递归删除。" >&2
      else
        rm -rf -- "${wifi_user_dir}"
      fi
    elif [[ -e "${wifi_user_dir}" ]]; then
      echo "${wifi_user_dir} 不是目录，已保留。" >&2
    fi
  done
  if [[ -L /var/lib/home-gateway ]]; then
    rm -f -- /var/lib/home-gateway
  elif [[ -d /var/lib/home-gateway ]]; then
    if has_nested_mount /var/lib/home-gateway; then
      echo "/var/lib/home-gateway 内存在挂载点，已保留而未递归删除。" >&2
    else
      rm -rf -- /var/lib/home-gateway
    fi
  fi
  if [[ -d /var/lib/home-gateway-telemetry && ! -L /var/lib/home-gateway-telemetry ]]; then
    if has_nested_mount /var/lib/home-gateway-telemetry; then
      echo "/var/lib/home-gateway-telemetry 内存在挂载点，已保留而未递归删除。" >&2
    else
      rm -rf -- /var/lib/home-gateway-telemetry
    fi
  elif [[ -L /var/lib/home-gateway-telemetry ]]; then
    rm -f -- /var/lib/home-gateway-telemetry
  fi
  if [[ -d /var/backups && ! -L /var/backups ]]; then
    find /var/backups -maxdepth 1 -type f -name 'home-gateway.env.*' -delete
  fi
  if [[ -e "${OWNERSHIP_STATE_PATH}" || -L "${OWNERSHIP_STATE_PATH}" ]]; then
    if ! /usr/bin/python3 "${OWNERSHIP_HELPER}" --state "${OWNERSHIP_STATE_PATH}" purge-accounts; then
      echo "项目账户未能安全清理；权限快照已保留供人工检查。" >&2
    fi
  fi
else
  if [[ -f /etc/home-gateway.env && ! -L /etc/home-gateway.env ]]; then
    env_temp="$(mktemp /etc/.home-gateway.env.XXXXXX)"
    grep -Ev '^[[:space:]]*HG_INITIAL_PASSWORD[[:space:]]*=' /etc/home-gateway.env >"${env_temp}" || [[ $? -eq 1 ]]
    chown root:root "${env_temp}"
    chmod 0600 "${env_temp}"
    mv -fT -- "${env_temp}" /etc/home-gateway.env
  elif [[ -L /etc/home-gateway.env ]]; then
    echo "/etc/home-gateway.env 是符号链接，为避免跟随到项目外，已原样保留。" >&2
  fi
fi
remove_managed_file /usr/local/libexec/home-gateway-ownership '# Managed by Home Gateway'
rmdir -- /usr/local/libexec 2>/dev/null || true

echo "[6/6] 刷新 systemd"
systemctl daemon-reload
if [[ "${ADGUARD_RESTORE_ENABLED}" == "1" ]]; then
  systemctl enable AdGuardHome.service >/dev/null
elif [[ "${ADGUARD_RESTORE_ENABLED}" == "0" ]]; then
  systemctl disable AdGuardHome.service >/dev/null
fi
if [[ "${SINGBOX_ENABLE_RESTORE}" == "enabled" ]]; then
  systemctl enable sing-box.service >/dev/null
  rm -f -- "${SINGBOX_ENABLE_STATE_PATH}"
elif [[ "${SINGBOX_ENABLE_RESTORE}" == "disabled" ]]; then
  systemctl disable sing-box.service >/dev/null
  rm -f -- "${SINGBOX_ENABLE_STATE_PATH}"
fi
rmdir -- "${SYSTEM_STATE_DIR}" 2>/dev/null || true
systemctl reset-failed 2>/dev/null || true
if [[ ${ADGUARD_RESTART_AFTER_UNINSTALL} -eq 1 ]]; then
  systemctl start AdGuardHome.service
fi

if [[ ${PURGE} -eq 1 ]]; then
  echo "栖流 Home Gateway 已卸载，项目配置和备份已清除。"
else
  echo "栖流 Home Gateway 已卸载；配置已安全保留，可在以后重装时复用。"
fi
echo "sing-box、ShellCrash、Tailscale 和 AdGuard Home 数据保持不变；AdGuard 恢复凭据保留在 /etc/adguardhome-home-gateway.env。"
