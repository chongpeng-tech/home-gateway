#!/usr/bin/env bash
set -euo pipefail
umask 077
PATH=/usr/sbin:/usr/bin:/sbin:/bin
export PATH

if [[ ${EUID} -ne 0 ]]; then
  echo "请使用 sudo 运行：sudo bash scripts/install-integrations.sh" >&2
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

SOURCE_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")/.." && pwd)"
ENV_PATH=/etc/home-gateway.env
ADGUARD_VERSION=0.107.77
ADGUARD_BIN=/opt/AdGuardHome/AdGuardHome
ADGUARD_DATA=/var/lib/AdGuardHome
ADGUARD_CONFIG=${ADGUARD_DATA}/AdGuardHome.yaml
LEGACY_ADGUARD_CONFIG=/opt/AdGuardHome/AdGuardHome.yaml
ADGUARD_CREDENTIALS_PATH=/etc/adguardhome-home-gateway.env
SYSTEM_STATE_DIR=/var/lib/home-gateway-system
ADGUARD_MANAGED_MARKER=${SYSTEM_STATE_DIR}/adguard-config-managed
ADGUARD_UNIT_BACKUP_PERSISTENT=${SYSTEM_STATE_DIR}/AdGuardHome.service.before-home-gateway
ADGUARD_UNIT_STATE_PERSISTENT=${SYSTEM_STATE_DIR}/AdGuardHome.service.before-home-gateway.state
SETUP_UNIT=""
TEMP_DIR=""
ADGUARD_WAS_ACTIVE=0
ADGUARD_WAS_ENABLED=0
HOME_GATEWAY_WAS_ACTIVE=0
TELEMETRY_WAS_ENABLED=0
SINGBOX_WAS_ACTIVE=0
INTEGRATION_TRANSACTION_STARTED=0
INTEGRATION_BACKUP_READY=0
SINGBOX_RUNTIME_MAY_HAVE_CHANGED=0
ADGUARD_INSTALL_TOUCHED=0
ADGUARD_OPT_DIR_EXISTED=0
ADGUARD_DATA_DIR_EXISTED=0
ADGUARD_OPT_DIR_UID=""
ADGUARD_OPT_DIR_GID=""
ADGUARD_OPT_DIR_MODE=""
ADGUARD_DATA_DIR_UID=""
ADGUARD_DATA_DIR_GID=""
ADGUARD_DATA_DIR_MODE=""
ADGUARD_DATA_MIGRATION_STARTED=0
ADGUARD_DATA_MIGRATION_CREATED=0
ADGUARD_DATA_MIGRATION_STAGING=""
ADGUARD_DATA_MIGRATION_STATE=""
ADGUARD_USER_CREATED=0
ADGUARD_GROUP_CREATED=0
INSTALL_COMPLETE=0
ADGUARD_BINARY_REPLACED=0
ADGUARD_BINARY_BACKUP=""
ADGUARD_NEW_BINARY=""
ADGUARD_UNIT_CHANGED=0
ADGUARD_UNIT_EXISTED=0
ADGUARD_UNIT_BACKUP=""
ENV_BACKUP=""
ADGUARD_CONFIG_EXISTED=0
ADGUARD_CONFIG_BACKUP=""
ADGUARD_CONFIG_MANAGED=0
ADGUARD_PERSISTENT_BACKUP_CREATED=0
ADGUARD_PERSISTENT_STATE_CREATED=0
ADGUARD_MARKER_CREATED=0
ADGUARD_CREDENTIALS_CHANGED=0
ADGUARD_CREDENTIALS_EXISTED=0
ADGUARD_CREDENTIALS_BACKUP=""
ADGUARD_CONFIG_UID=""
ADGUARD_CONFIG_GID=""
ADGUARD_CONFIG_MODE=""
ADGUARD_BINARY_UID=""
ADGUARD_BINARY_GID=""
ADGUARD_BINARY_MODE=""
ADGUARD_UNIT_UID=""
ADGUARD_UNIT_GID=""
ADGUARD_UNIT_MODE=""
ENV_UID=""
ENV_GID=""
ENV_MODE=""
CLEANUP_RAN=0
INTEGRATION_MANAGED_PATHS=()

cleanup_adguard_data_migration() {
  [[ ${ADGUARD_DATA_MIGRATION_STARTED} -eq 1 ]] || return 0
  [[ -n "${ADGUARD_DATA_MIGRATION_STAGING}" && -n "${ADGUARD_DATA_MIGRATION_STATE}" ]] || return 1
  /usr/bin/python3 - "${ADGUARD_DATA}" "${ADGUARD_DATA_MIGRATION_STATE}" \
    "${ADGUARD_DATA_MIGRATION_STAGING}" "${ADGUARD_UID:-0}" <<'PY'
import os
import re
import stat
import sys

parent_path, state_path, expected_staging, adguard_uid = sys.argv[1], sys.argv[2], sys.argv[3], int(sys.argv[4])
allowed_owners = {0, adguard_uid}
read_flags = os.O_RDONLY | getattr(os, "O_CLOEXEC", 0) | getattr(os, "O_NOFOLLOW", 0) \
    | getattr(os, "O_NONBLOCK", 0)
directory_flags = read_flags | getattr(os, "O_DIRECTORY", 0)

state_fd = os.open(state_path, read_flags)
try:
    state_metadata = os.fstat(state_fd)
    state_current = os.lstat(state_path)
    if not stat.S_ISREG(state_metadata.st_mode) or state_metadata.st_uid != 0 \
            or state_metadata.st_nlink != 1 or state_metadata.st_mode & 0o022 \
            or not 0 < state_metadata.st_size <= 256 \
            or (state_current.st_dev, state_current.st_ino) != (state_metadata.st_dev, state_metadata.st_ino):
        raise SystemExit("AdGuard 数据迁移回滚状态不安全")
    payload = os.read(state_fd, 257)
    if len(payload) != state_metadata.st_size or os.read(state_fd, 1):
        raise SystemExit("AdGuard 数据迁移回滚状态读取不完整")
finally:
    os.close(state_fd)

fields = payload.decode("ascii", errors="strict").strip().split()
if len(fields) not in {2, 4} or fields[0] not in {"PENDING", "READY"} \
        or fields[1] != expected_staging \
        or not re.fullmatch(r"\.home-gateway-data-migration\.[0-9a-f]{32}", expected_staging):
    raise SystemExit("AdGuard 数据迁移回滚状态格式不安全")
expected_identity = None
if fields[0] == "READY":
    if len(fields) != 4 or not fields[2].isdigit() or not fields[3].isdigit():
        raise SystemExit("AdGuard 数据迁移回滚身份无效")
    expected_identity = (int(fields[2]), int(fields[3]))
elif len(fields) != 2:
    raise SystemExit("AdGuard 数据迁移待处理状态无效")

parent_fd = os.open(parent_path, directory_flags)
try:
    parent_metadata = os.fstat(parent_fd)
    parent_current = os.lstat(parent_path)
    if not stat.S_ISDIR(parent_metadata.st_mode) or parent_metadata.st_uid not in allowed_owners \
            or parent_metadata.st_mode & 0o022 \
            or (parent_current.st_dev, parent_current.st_ino) != (parent_metadata.st_dev, parent_metadata.st_ino):
        raise SystemExit("AdGuard 数据迁移回滚父目录不安全")
    filesystem = parent_metadata.st_dev

    def remove_directory(parent, name, identity=None):
        try:
            initial = os.stat(name, dir_fd=parent, follow_symlinks=False)
        except FileNotFoundError:
            return False
        if not stat.S_ISDIR(initial.st_mode) or initial.st_dev != filesystem \
                or initial.st_uid not in allowed_owners or initial.st_mode & 0o022:
            raise SystemExit("AdGuard 数据迁移回滚目标不是安全的同设备目录")
        if identity is not None and (initial.st_dev, initial.st_ino) != identity:
            raise SystemExit("AdGuard 数据迁移回滚目标不是本次创建的目录")
        directory_fd = os.open(name, directory_flags, dir_fd=parent)
        try:
            opened = os.fstat(directory_fd)
            if (opened.st_dev, opened.st_ino) != (initial.st_dev, initial.st_ino):
                raise SystemExit("AdGuard 数据迁移回滚目录在打开时发生变化")
            for child in os.listdir(directory_fd):
                child_metadata = os.stat(child, dir_fd=directory_fd, follow_symlinks=False)
                if child_metadata.st_dev != filesystem or child_metadata.st_uid not in allowed_owners \
                        or child_metadata.st_mode & 0o022:
                    raise SystemExit("AdGuard 数据迁移回滚树含不安全或跨设备条目")
                if stat.S_ISDIR(child_metadata.st_mode):
                    remove_directory(directory_fd, child)
                elif stat.S_ISREG(child_metadata.st_mode) and child_metadata.st_nlink == 1:
                    current = os.stat(child, dir_fd=directory_fd, follow_symlinks=False)
                    if (current.st_dev, current.st_ino) != (child_metadata.st_dev, child_metadata.st_ino):
                        raise SystemExit("AdGuard 数据迁移回滚文件在删除前发生变化")
                    os.unlink(child, dir_fd=directory_fd)
                else:
                    raise SystemExit("AdGuard 数据迁移回滚树含链接、硬链接或特殊文件")
            if os.listdir(directory_fd):
                raise SystemExit("AdGuard 数据迁移回滚目录在删除前发生变化")
            final = os.stat(name, dir_fd=parent, follow_symlinks=False)
            if (final.st_dev, final.st_ino) != (opened.st_dev, opened.st_ino):
                raise SystemExit("AdGuard 数据迁移回滚目录在删除前被替换")
        finally:
            os.close(directory_fd)
        os.rmdir(name, dir_fd=parent)
        return True

    if expected_identity is None:
        remove_directory(parent_fd, expected_staging)
    else:
        removed = remove_directory(parent_fd, expected_staging, expected_identity)
        removed = remove_directory(parent_fd, "data", expected_identity) or removed
        if not removed:
            raise SystemExit("没有找到本次创建的 AdGuard 数据迁移目录")
finally:
    os.close(parent_fd)
PY
}

cleanup() {
  [[ ${CLEANUP_RAN} -eq 1 ]] && return
  CLEANUP_RAN=1
  set +e
  if [[ -n "${SETUP_UNIT}" ]]; then
    systemctl stop "${SETUP_UNIT}.service" >/dev/null 2>&1 || true
    systemctl reset-failed "${SETUP_UNIT}.service" >/dev/null 2>&1 || true
  fi
  [[ -n "${ADGUARD_NEW_BINARY}" ]] && rm -f -- "${ADGUARD_NEW_BINARY}"
  if [[ ${INSTALL_COMPLETE} -eq 0 && ${INTEGRATION_TRANSACTION_STARTED} -eq 1 ]]; then
    systemctl stop home-gateway-telemetry.service home-gateway.service >/dev/null 2>&1 || true
  fi
  if [[ ${INSTALL_COMPLETE} -eq 0 ]]; then
    systemctl stop AdGuardHome.service >/dev/null 2>&1 || true
  fi
  if [[ ${INSTALL_COMPLETE} -eq 0 && ${ADGUARD_BINARY_REPLACED} -eq 1 ]]; then
    if [[ -n "${ADGUARD_BINARY_BACKUP}" && -f "${ADGUARD_BINARY_BACKUP}" ]]; then
      rollback_binary="/opt/AdGuardHome/.AdGuardHome.rollback.$$"
      install -o "${ADGUARD_BINARY_UID}" -g "${ADGUARD_BINARY_GID}" \
        -m "${ADGUARD_BINARY_MODE}" "${ADGUARD_BINARY_BACKUP}" "${rollback_binary}" 2>/dev/null && \
        mv -fT -- "${rollback_binary}" "${ADGUARD_BIN}" 2>/dev/null
    else
      rm -f -- "${ADGUARD_BIN}"
    fi
  fi
  if [[ ${INSTALL_COMPLETE} -eq 0 && ${ADGUARD_UNIT_CHANGED} -eq 1 ]]; then
    if [[ ${ADGUARD_UNIT_EXISTED} -eq 1 && -f "${ADGUARD_UNIT_BACKUP}" ]]; then
      install -o "${ADGUARD_UNIT_UID}" -g "${ADGUARD_UNIT_GID}" -m "${ADGUARD_UNIT_MODE}" \
        "${ADGUARD_UNIT_BACKUP}" /etc/systemd/system/AdGuardHome.service
    else
      rm -f -- /etc/systemd/system/AdGuardHome.service
    fi
  fi
  if [[ ${INSTALL_COMPLETE} -eq 0 && ${INTEGRATION_BACKUP_READY} -eq 1 ]]; then
    for managed_path in "${INTEGRATION_MANAGED_PATHS[@]}"; do
      if [[ "${managed_path}" == "/var/lib/home-gateway-telemetry" ]]; then
        rm -rf -- "${managed_path}"
      else
        rm -f -- "${managed_path}"
      fi
      backup_target="${TEMP_DIR}/integration-backup/root${managed_path}"
      if [[ -e "${backup_target}" || -L "${backup_target}" ]]; then
        mkdir -p -- "$(dirname -- "${managed_path}")"
        cp -a -- "${backup_target}" "${managed_path}"
      fi
    done
    rmdir -- /opt/home-gateway/tools /run/home-gateway 2>/dev/null || true
  fi
  if [[ ${INSTALL_COMPLETE} -eq 0 && -n "${ENV_BACKUP}" && -f "${ENV_BACKUP}" ]]; then
    install -o "${ENV_UID}" -g "${ENV_GID}" -m "${ENV_MODE}" "${ENV_BACKUP}" "${ENV_PATH}"
  fi
  if [[ ${INSTALL_COMPLETE} -eq 0 && ${ADGUARD_PERSISTENT_BACKUP_CREATED} -eq 1 ]]; then
    rm -f -- "${ADGUARD_UNIT_BACKUP_PERSISTENT}"
  fi
  if [[ ${INSTALL_COMPLETE} -eq 0 && ${ADGUARD_PERSISTENT_STATE_CREATED} -eq 1 ]]; then
    rm -f -- "${ADGUARD_UNIT_STATE_PERSISTENT}"
  fi
  if [[ ${INSTALL_COMPLETE} -eq 0 && ${ADGUARD_MARKER_CREATED} -eq 1 ]]; then
    rm -f -- "${ADGUARD_MANAGED_MARKER}"
  fi
  if [[ ${INSTALL_COMPLETE} -eq 0 && ${ADGUARD_CREDENTIALS_CHANGED} -eq 1 ]]; then
    if [[ ${ADGUARD_CREDENTIALS_EXISTED} -eq 1 && -f "${ADGUARD_CREDENTIALS_BACKUP}" ]]; then
      install -o root -g root -m 0600 "${ADGUARD_CREDENTIALS_BACKUP}" "${ADGUARD_CREDENTIALS_PATH}"
    else
      rm -f -- "${ADGUARD_CREDENTIALS_PATH}"
    fi
  fi
  if [[ ${INSTALL_COMPLETE} -eq 0 ]]; then
    if [[ ${ADGUARD_DATA_MIGRATION_STARTED} -eq 1 ]]; then
      cleanup_adguard_data_migration || \
        echo "无法安全清理由本次安装创建的 AdGuard 历史数据目录，请人工检查 ${ADGUARD_DATA}/data。" >&2
    fi
    if [[ ${ADGUARD_CONFIG_EXISTED} -eq 1 && -f "${ADGUARD_CONFIG_BACKUP}" ]]; then
      install -o "${ADGUARD_CONFIG_UID}" -g "${ADGUARD_CONFIG_GID}" -m "${ADGUARD_CONFIG_MODE}" \
        "${ADGUARD_CONFIG_BACKUP}" "${ADGUARD_CONFIG}"
    elif [[ ${ADGUARD_CONFIG_EXISTED} -eq 0 ]]; then
      rm -f -- "${ADGUARD_CONFIG}"
    fi
    if [[ ${ADGUARD_INSTALL_TOUCHED} -eq 1 && ${ADGUARD_DATA_DIR_EXISTED} -eq 0 && \
          "${ADGUARD_DATA}" == "/var/lib/AdGuardHome" && -d "${ADGUARD_DATA}" && ! -L "${ADGUARD_DATA}" ]]; then
      rm -rf -- "${ADGUARD_DATA}"
    elif [[ ${ADGUARD_DATA_DIR_EXISTED} -eq 1 && -d "${ADGUARD_DATA}" && ! -L "${ADGUARD_DATA}" ]]; then
      chown "${ADGUARD_DATA_DIR_UID}:${ADGUARD_DATA_DIR_GID}" "${ADGUARD_DATA}" 2>/dev/null || true
      chmod "${ADGUARD_DATA_DIR_MODE}" "${ADGUARD_DATA}" 2>/dev/null || true
    fi
    if [[ ${ADGUARD_INSTALL_TOUCHED} -eq 1 && ${ADGUARD_OPT_DIR_EXISTED} -eq 0 && \
          "$(dirname -- "${ADGUARD_BIN}")" == "/opt/AdGuardHome" && -d /opt/AdGuardHome && ! -L /opt/AdGuardHome ]]; then
      rm -rf -- /opt/AdGuardHome
    elif [[ ${ADGUARD_OPT_DIR_EXISTED} -eq 1 && -d /opt/AdGuardHome && ! -L /opt/AdGuardHome ]]; then
      chown "${ADGUARD_OPT_DIR_UID}:${ADGUARD_OPT_DIR_GID}" /opt/AdGuardHome 2>/dev/null || true
      chmod "${ADGUARD_OPT_DIR_MODE}" /opt/AdGuardHome 2>/dev/null || true
    fi
    systemctl daemon-reload >/dev/null 2>&1 || true
    if [[ ${ADGUARD_WAS_ENABLED} -eq 1 ]]; then
      systemctl enable AdGuardHome.service >/dev/null 2>&1 || true
    else
      systemctl disable AdGuardHome.service >/dev/null 2>&1 || true
    fi
    if [[ ${TELEMETRY_WAS_ENABLED} -eq 1 ]]; then
      systemctl enable home-gateway-telemetry.service >/dev/null 2>&1 || true
    else
      systemctl disable home-gateway-telemetry.service >/dev/null 2>&1 || true
    fi
    [[ ${ADGUARD_USER_CREATED} -eq 1 ]] && userdel adguardhome >/dev/null 2>&1 || true
    [[ ${ADGUARD_GROUP_CREATED} -eq 1 ]] && groupdel adguardhome >/dev/null 2>&1 || true
  fi
  if [[ "${TEMP_DIR}" == /tmp/home-gateway-adguard.* && -d "${TEMP_DIR}" && ! -L "${TEMP_DIR}" ]]; then
    rm -rf -- "${TEMP_DIR}"
  fi
  if [[ ${ADGUARD_WAS_ACTIVE} -eq 1 && ${INSTALL_COMPLETE} -eq 0 ]]; then
    systemctl start AdGuardHome.service 2>/dev/null || true
  fi
  if [[ ${TELEMETRY_WAS_ACTIVE:-0} -eq 1 && ${INSTALL_COMPLETE} -eq 0 ]]; then
    systemctl start home-gateway-telemetry.service 2>/dev/null || true
  fi
  if [[ ${HOME_GATEWAY_WAS_ACTIVE} -eq 1 && ${INSTALL_COMPLETE} -eq 0 && ${INTEGRATION_TRANSACTION_STARTED} -eq 1 ]]; then
    systemctl start home-gateway.service 2>/dev/null || true
  fi
  if [[ ${INSTALL_COMPLETE} -eq 0 && ${SINGBOX_RUNTIME_MAY_HAVE_CHANGED} -eq 1 ]]; then
    if [[ ${SINGBOX_WAS_ACTIVE} -eq 1 ]]; then
      systemctl restart sing-box.service 2>/dev/null || true
    else
      systemctl stop sing-box.service 2>/dev/null || true
    fi
  fi
}
trap cleanup EXIT
trap 'exit 130' INT
trap 'exit 143' TERM

systemctl is-enabled --quiet AdGuardHome.service 2>/dev/null && ADGUARD_WAS_ENABLED=1
systemctl is-active --quiet AdGuardHome.service 2>/dev/null && ADGUARD_WAS_ACTIVE=1

if [[ -L "${ENV_PATH}" || ! -f "${ENV_PATH}" ]]; then
  echo "缺少安全的 ${ENV_PATH}；请先完成核心安装。" >&2
  exit 1
fi
env_owner="$(stat -c '%u' "${ENV_PATH}")"
env_group="$(stat -c '%g' "${ENV_PATH}")"
env_mode_text="$(stat -c '%a' "${ENV_PATH}")"
env_links="$(stat -c '%h' "${ENV_PATH}")"
env_size="$(stat -c '%s' "${ENV_PATH}")"
env_mode="$((8#${env_mode_text}))"
gateway_gid="$(getent group home-gateway 2>/dev/null | cut -d: -f3 || true)"
if [[ "${env_owner}" != "0" || "${env_links}" != "1" || "${env_size}" -gt 1048576 || $((env_mode & 8#037)) -ne 0 ]] || \
   { ((env_mode & 8#040)) && [[ -z "${gateway_gid}" || "${env_group}" != "${gateway_gid}" ]]; }; then
  echo "${ENV_PATH} 的属主或权限不安全。" >&2
  exit 1
fi
ENV_UID="${env_owner}"
ENV_GID="${env_group}"
ENV_MODE="${env_mode_text}"
if [[ -e "${ADGUARD_CREDENTIALS_PATH}" || -L "${ADGUARD_CREDENTIALS_PATH}" ]]; then
  if [[ -L "${ADGUARD_CREDENTIALS_PATH}" || ! -f "${ADGUARD_CREDENTIALS_PATH}" ]] || \
     [[ "$(stat -c '%u' "${ADGUARD_CREDENTIALS_PATH}")" != "0" ]] || \
     [[ "$(stat -c '%a' "${ADGUARD_CREDENTIALS_PATH}")" != "600" ]] || \
     [[ "$(stat -c '%s' "${ADGUARD_CREDENTIALS_PATH}")" -gt 65536 ]]; then
    echo "${ADGUARD_CREDENTIALS_PATH} 的类型、属主、权限或大小不安全。" >&2
    exit 1
  fi
fi

read_env_value() {
  local key="$1" path="${2:-${ENV_PATH}}"
  /usr/bin/python3 - "${path}" "${key}" <<'PY'
import re
import shlex
import sys
from pathlib import Path

pattern = re.compile(rf"^[ \t]*{re.escape(sys.argv[2])}[ \t]*=(.*)$")
for line in Path(sys.argv[1]).read_text(encoding="utf-8", errors="strict").splitlines():
    match = pattern.match(line)
    if not match:
        continue
    lexer = shlex.shlex(match.group(1), posix=True)
    lexer.whitespace_split = True
    lexer.commenters = ""
    parts = list(lexer)
    value = " ".join(parts)
    if len(value) > 65536 or any(ord(char) < 32 for char in value):
        raise SystemExit("invalid environment value")
    print(value, end="")
    raise SystemExit(0)
raise SystemExit(3)
PY
}

resolve_setting() {
  local key="$1" default="$2" existing
  if [[ -v "${key}" ]]; then
    printf '%s' "${!key}"
  elif existing="$(read_env_value "${key}")"; then
    printf '%s' "${existing}"
  else
    printf '%s' "${default}"
  fi
}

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

LAN_INTERFACE="${HG_LAN_INTERFACE:-$(ip -4 route show default | awk 'NR==1 {print $5}')}"
if [[ ! "${LAN_INTERFACE}" =~ ^[A-Za-z0-9_.:-]{1,32}$ || ! -e "/sys/class/net/${LAN_INTERFACE}" ]]; then
  echo "无法识别安全的家庭 LAN 网卡。" >&2
  exit 1
fi
LAN_ADDRESS="$(ip -4 -o address show dev "${LAN_INTERFACE}" scope global | awk 'NR==1 {print $4}')"
if [[ -z "${LAN_ADDRESS}" ]]; then
  echo "无法识别家庭网卡 IPv4 地址。" >&2
  exit 1
fi
LAN_CIDR="$(/usr/bin/python3 - "${LAN_ADDRESS}" "${HG_LAN_CIDR:-}" <<'PY'
import ipaddress
import sys

interface = ipaddress.ip_interface(sys.argv[1])
network = ipaddress.ip_network(sys.argv[2], strict=False) if sys.argv[2] else interface.network
if network.version != 4 or network.prefixlen < 16 or interface.ip not in network:
    raise SystemExit("LAN CIDR 必须包含当前 LAN IPv4，且前缀不能宽于 /16")
private_ranges = tuple(map(ipaddress.ip_network, ("10.0.0.0/8", "172.16.0.0/12", "192.168.0.0/16")))
if not any(network.subnet_of(private) for private in private_ranges):
    raise SystemExit("LAN CIDR 必须完全位于 RFC1918 私有网段")
print(network)
PY
)"
LAN_IP="${LAN_ADDRESS%/*}"
LISTEN_PORT="$(resolve_setting HG_LISTEN_PORT 8088)"
STATE_PATH="$(resolve_setting HG_STATE_PATH /var/lib/home-gateway/config.json)"
SINGBOX_CONFIG="$(resolve_setting HG_SINGBOX_CONFIG /etc/sing-box/config.json)"
STATE_PATH="$(/usr/bin/python3 - "${STATE_PATH}" <<'PY'
import os
import sys
from pathlib import Path

candidate = Path(os.path.normpath(sys.argv[1]))
base = Path("/var/lib/home-gateway")
if not candidate.is_absolute() or candidate.parent != base:
    raise SystemExit("HG_STATE_PATH 必须是 /var/lib/home-gateway 下的直接文件")
if any(path.is_symlink() for path in (base, candidate)):
    raise SystemExit("HG_STATE_PATH 不能包含符号链接")
print(candidate)
PY
)"
if [[ "${SINGBOX_CONFIG}" != "/etc/sing-box/config.json" || -L /etc/sing-box || -L "${SINGBOX_CONFIG}" ]]; then
  echo "HG_SINGBOX_CONFIG 当前只允许安全的 /etc/sing-box/config.json。" >&2
  exit 1
fi
if [[ ! -f "${STATE_PATH}" || -L "${STATE_PATH}" ]]; then
  echo "缺少安全的 Home Gateway 状态文件：${STATE_PATH}" >&2
  exit 1
fi
STATE_MIXED_PORT="$(/usr/bin/python3 - "${STATE_PATH}" "$(id -u home-gateway)" <<'PY'
import json
import os
import stat
import sys

path = sys.argv[1]
expected_uid = int(sys.argv[2])
flags = os.O_RDONLY | getattr(os, "O_CLOEXEC", 0) | getattr(os, "O_NOFOLLOW", 0)
descriptor = os.open(path, flags)
try:
    metadata = os.fstat(descriptor)
    current = os.lstat(path)
    if not stat.S_ISREG(metadata.st_mode) or metadata.st_nlink != 1 \
            or metadata.st_uid != expected_uid or metadata.st_mode & 0o077 \
            or not 0 < metadata.st_size <= 8 * 1024 * 1024 \
            or current.st_dev != metadata.st_dev or current.st_ino != metadata.st_ino:
        raise SystemExit("Home Gateway 状态文件的类型、属主、权限、链接数或大小不安全")
    payload = b""
    while len(payload) <= 8 * 1024 * 1024:
        chunk = os.read(descriptor, 1024 * 1024)
        if not chunk:
            break
        payload += chunk
    if len(payload) > 8 * 1024 * 1024:
        raise SystemExit("Home Gateway 状态文件过大")
finally:
    os.close(descriptor)
try:
    value = json.loads(payload.decode("utf-8", errors="strict"))
    port = value["gateway"]["mixed_port"]
except (KeyError, TypeError, ValueError, UnicodeError, json.JSONDecodeError) as exc:
    raise SystemExit("Home Gateway 状态文件内容无效") from exc
if isinstance(port, bool) or not isinstance(port, int) or not 1024 <= port <= 65535:
    raise SystemExit("Home Gateway mixed 端口无效")
print(port)
PY
)"
ADGUARD_WEB_PORT="${HG_ADGUARD_WEB_PORT:-3000}"
MIXED_PORT="${HG_MIXED_PORT:-${STATE_MIXED_PORT}}"
for port_value in "${LISTEN_PORT}" "${ADGUARD_WEB_PORT}" "${MIXED_PORT}"; do
  if [[ ! "${port_value}" =~ ^[0-9]+$ ]] || ((port_value < 1024 || port_value > 65535)); then
    echo "管理端口、AdGuard Web 端口和 mixed 端口必须在 1024–65535 之间。" >&2
    exit 1
  fi
done

PROXY_CONFIGURED="$(runuser -u home-gateway -- /usr/bin/python3 - "${STATE_PATH}" <<'PY'
import json
import sys

with open(sys.argv[1], encoding="utf-8") as stream:
    config = json.load(stream)
proxy = config.get("proxy") if isinstance(config, dict) else None
placeholder = (
    isinstance(proxy, dict)
    and proxy.get("type") == "socks"
    and proxy.get("server") == "127.0.0.1"
    and int(proxy.get("server_port", 0)) == 1080
    and not any(proxy.get(key) for key in ("password", "username", "uuid", "token"))
)
print("0" if placeholder else "1")
PY
)"
if [[ "${HG_ASSUME_PROXY_CONFIGURED:-0}" == "1" ]]; then
  PROXY_CONFIGURED=1
fi
if [[ "${PROXY_CONFIGURED}" == "1" ]]; then
  ADGUARD_UPSTREAM=127.0.0.1:5353
  ADGUARD_HTTP_PROXY="http://127.0.0.1:${MIXED_PORT}"
else
  ADGUARD_UPSTREAM=https://dns.alidns.com/dns-query
  ADGUARD_HTTP_PROXY=""
  echo "检测到默认占位代理：增强包会使用直连加密 DNS，不会启用透明路由；配置节点后可再次运行增强安装。" >&2
fi

TEMP_DIR="$(mktemp -d /tmp/home-gateway-adguard.XXXXXX)"
chmod 0700 "${TEMP_DIR}"
ENV_BACKUP="${TEMP_DIR}/home-gateway.env.before"
install -o root -g root -m 0600 "${ENV_PATH}" "${ENV_BACKUP}"
if [[ -f "${ADGUARD_CREDENTIALS_PATH}" ]]; then
  ADGUARD_CREDENTIALS_EXISTED=1
  ADGUARD_CREDENTIALS_BACKUP="${TEMP_DIR}/adguardhome-home-gateway.env.before"
  install -o root -g root -m 0600 "${ADGUARD_CREDENTIALS_PATH}" "${ADGUARD_CREDENTIALS_BACKUP}"
fi
install -d -o root -g root -m 0700 "${SYSTEM_STATE_DIR}"
for recovery_file in "${ADGUARD_UNIT_BACKUP_PERSISTENT}" "${ADGUARD_UNIT_STATE_PERSISTENT}"; do
  if [[ -e "${recovery_file}" || -L "${recovery_file}" ]]; then
    if [[ -L "${recovery_file}" || ! -f "${recovery_file}" ]] || \
       [[ "$(stat -c '%u' "${recovery_file}")" != "0" ]] || \
       (( (8#$(stat -c '%a' "${recovery_file}") & 8#022) != 0 )) || \
       [[ "$(stat -c '%h' "${recovery_file}")" != "1" ]] || \
       [[ "$(stat -c '%s' "${recovery_file}")" -gt 1048576 ]]; then
      echo "AdGuard 恢复文件的类型、属主、权限、链接数或大小不安全：${recovery_file}" >&2
      exit 1
    fi
  fi
done
if [[ -e /etc/systemd/system/AdGuardHome.service || -L /etc/systemd/system/AdGuardHome.service ]]; then
  if [[ -L /etc/systemd/system/AdGuardHome.service || ! -f /etc/systemd/system/AdGuardHome.service ]]; then
    echo "现有 AdGuardHome.service 必须是普通文件，不能是符号链接。" >&2
    exit 1
  fi
  unit_owner="$(stat -c '%u' /etc/systemd/system/AdGuardHome.service)"
  unit_mode="$((8#$(stat -c '%a' /etc/systemd/system/AdGuardHome.service)))"
  if [[ "${unit_owner}" != "0" || $((unit_mode & 8#022)) -ne 0 ]]; then
    echo "现有 AdGuardHome.service 的属主或权限不安全。" >&2
    exit 1
  fi
  ADGUARD_UNIT_EXISTED=1
  ADGUARD_UNIT_UID="${unit_owner}"
  ADGUARD_UNIT_GID="$(stat -c '%g' /etc/systemd/system/AdGuardHome.service)"
  ADGUARD_UNIT_MODE="$(stat -c '%a' /etc/systemd/system/AdGuardHome.service)"
  ADGUARD_UNIT_BACKUP="${TEMP_DIR}/AdGuardHome.service.before"
  install -o root -g root -m 0600 /etc/systemd/system/AdGuardHome.service "${ADGUARD_UNIT_BACKUP}"
  if ! grep -Fq '# Managed by Home Gateway' /etc/systemd/system/AdGuardHome.service && \
     [[ -e "${ADGUARD_UNIT_BACKUP_PERSISTENT}" ]]; then
    echo "当前 AdGuardHome.service 已被管理员替换，但更早的恢复备份仍存在；为避免丢失新 unit，已拒绝覆盖。请先人工处理恢复文件。" >&2
    exit 1
  fi
  if ! grep -Fq '# Managed by Home Gateway' /etc/systemd/system/AdGuardHome.service; then
    if [[ -e "${ADGUARD_UNIT_STATE_PERSISTENT}" || -L "${ADGUARD_UNIT_STATE_PERSISTENT}" ]]; then
      echo "发现没有对应 unit 备份的 AdGuard 状态文件；为避免覆盖恢复证据，已中止。" >&2
      exit 1
    fi
    install -o root -g root -m 0600 /etc/systemd/system/AdGuardHome.service "${ADGUARD_UNIT_BACKUP_PERSISTENT}"
    ADGUARD_PERSISTENT_BACKUP_CREATED=1
    unit_state_temp="$(mktemp "${SYSTEM_STATE_DIR}/.AdGuardHome.service.state.XXXXXX")"
    original_config_present=0
    original_config_uid=0
    original_config_gid=0
    original_config_mode=000
    original_opt_present=0
    original_opt_uid=0
    original_opt_gid=0
    original_opt_mode=000
    original_data_present=0
    original_data_uid=0
    original_data_gid=0
    original_data_mode=000
    if [[ -f "${ADGUARD_CONFIG}" && ! -L "${ADGUARD_CONFIG}" ]]; then
      original_config_present=1
      original_config_uid="$(stat -c '%u' "${ADGUARD_CONFIG}")"
      original_config_gid="$(stat -c '%g' "${ADGUARD_CONFIG}")"
      original_config_mode="$(stat -c '%a' "${ADGUARD_CONFIG}")"
    fi
    if [[ -d /opt/AdGuardHome && ! -L /opt/AdGuardHome ]]; then
      original_opt_present=1
      original_opt_uid="$(stat -c '%u' /opt/AdGuardHome)"
      original_opt_gid="$(stat -c '%g' /opt/AdGuardHome)"
      original_opt_mode="$(stat -c '%a' /opt/AdGuardHome)"
    fi
    if [[ -d "${ADGUARD_DATA}" && ! -L "${ADGUARD_DATA}" ]]; then
      original_data_present=1
      original_data_uid="$(stat -c '%u' "${ADGUARD_DATA}")"
      original_data_gid="$(stat -c '%g' "${ADGUARD_DATA}")"
      original_data_mode="$(stat -c '%a' "${ADGUARD_DATA}")"
    fi
    {
      printf 'version=2\n'
      printf 'uid=%s\n' "${ADGUARD_UNIT_UID}"
      printf 'gid=%s\n' "${ADGUARD_UNIT_GID}"
      printf 'mode=%s\n' "${ADGUARD_UNIT_MODE}"
      if [[ ${ADGUARD_WAS_ENABLED} -eq 1 ]]; then
        printf 'enabled=1\n'
      else
        printf 'enabled=0\n'
      fi
      if [[ ${ADGUARD_WAS_ACTIVE} -eq 1 ]]; then
        printf 'active=1\n'
      else
        printf 'active=0\n'
      fi
      printf 'config_present=%s\n' "${original_config_present}"
      printf 'config_uid=%s\n' "${original_config_uid}"
      printf 'config_gid=%s\n' "${original_config_gid}"
      printf 'config_mode=%s\n' "${original_config_mode}"
      printf 'opt_present=%s\n' "${original_opt_present}"
      printf 'opt_uid=%s\n' "${original_opt_uid}"
      printf 'opt_gid=%s\n' "${original_opt_gid}"
      printf 'opt_mode=%s\n' "${original_opt_mode}"
      printf 'data_present=%s\n' "${original_data_present}"
      printf 'data_uid=%s\n' "${original_data_uid}"
      printf 'data_gid=%s\n' "${original_data_gid}"
      printf 'data_mode=%s\n' "${original_data_mode}"
    } >"${unit_state_temp}"
    chown root:root "${unit_state_temp}"
    chmod 0600 "${unit_state_temp}"
    ADGUARD_PERSISTENT_STATE_CREATED=1
    mv -fT -- "${unit_state_temp}" "${ADGUARD_UNIT_STATE_PERSISTENT}"
  fi
fi

TELEMETRY_WAS_ACTIVE=0
systemctl is-active --quiet home-gateway-telemetry.service 2>/dev/null && TELEMETRY_WAS_ACTIVE=1
systemctl is-enabled --quiet home-gateway-telemetry.service 2>/dev/null && TELEMETRY_WAS_ENABLED=1
systemctl is-active --quiet home-gateway.service 2>/dev/null && HOME_GATEWAY_WAS_ACTIVE=1
systemctl is-active --quiet sing-box.service 2>/dev/null && SINGBOX_WAS_ACTIVE=1
INTEGRATION_TRANSACTION_STARTED=1
systemctl stop home-gateway-telemetry.service home-gateway.service 2>/dev/null || true
for stopped_unit in home-gateway-telemetry.service home-gateway.service; do
  if systemctl is-active --quiet "${stopped_unit}" 2>/dev/null; then
    echo "无法停止 ${stopped_unit}；为避免与网页配置并发写入，增强安装已中止。" >&2
    exit 1
  fi
done
gateway_uid="$(id -u home-gateway)"
/usr/bin/pkill -TERM -u "${gateway_uid}" 2>/dev/null || true
sleep 1
/usr/bin/pkill -KILL -u "${gateway_uid}" 2>/dev/null || true
if /usr/bin/pgrep -u "${gateway_uid}" >/dev/null 2>&1; then
  echo "home-gateway 账户仍有残留进程；为避免配置并发写入，增强安装已中止。" >&2
  exit 1
fi

INTEGRATION_MANAGED_PATHS=(
  /opt/home-gateway/tools/telemetry_collector.py
  /opt/home-gateway/tools/apply_current_config.py
  /opt/home-gateway/tools/adguard_config.py
  /usr/local/libexec/home-gateway-ufw
  /etc/systemd/system/home-gateway-telemetry.service
  /etc/home-gateway-telemetry.env
  /etc/home-gateway-routing.env
  /var/lib/home-gateway-telemetry
  "${SINGBOX_CONFIG}"
)
install -d -m 0700 "${TEMP_DIR}/integration-backup"
for managed_path in "${INTEGRATION_MANAGED_PATHS[@]}"; do
  if [[ -L "${managed_path}" ]]; then
    echo "增强安装受管路径不能是符号链接：${managed_path}" >&2
    exit 1
  fi
  if [[ -e "${managed_path}" ]]; then
    if [[ "${managed_path}" == "/var/lib/home-gateway-telemetry" ]]; then
      if [[ ! -d "${managed_path}" ]] || \
         find "${managed_path}" -xdev \! -type d \! -type f -print -quit | grep -q . || \
         [[ "$(du -sb "${managed_path}" | awk '{print $1}')" -gt 67108864 ]]; then
        echo "遥测状态目录包含特殊文件或超过 64 MiB，已拒绝自动备份。" >&2
        exit 1
      fi
    elif [[ ! -f "${managed_path}" ]]; then
      echo "增强安装受管路径必须是普通文件：${managed_path}" >&2
      exit 1
    fi
    backup_target="${TEMP_DIR}/integration-backup/root${managed_path}"
    mkdir -p -- "$(dirname -- "${backup_target}")"
    cp -a -- "${managed_path}" "${backup_target}"
  fi
done
INTEGRATION_BACKUP_READY=1

echo "[1/6] 安装家庭网络采集服务"
install -d -m 0755 /opt/home-gateway/tools /run/home-gateway
install -d -o root -g root -m 0700 /var/lib/home-gateway-telemetry
install -m 0755 "${SOURCE_DIR}/tools/telemetry_collector.py" /opt/home-gateway/tools/telemetry_collector.py
install -m 0755 "${SOURCE_DIR}/tools/apply_current_config.py" /opt/home-gateway/tools/apply_current_config.py
install -m 0755 "${SOURCE_DIR}/scripts/adguard_config.py" /opt/home-gateway/tools/adguard_config.py
install -m 0755 "${SOURCE_DIR}/scripts/home-gateway-ufw.py" /usr/local/libexec/home-gateway-ufw
install -m 0644 "${SOURCE_DIR}/systemd/home-gateway-telemetry.service" /etc/systemd/system/home-gateway-telemetry.service
TELEMETRY_ENV_TEMP="$(mktemp /etc/.home-gateway-telemetry.env.XXXXXX)"
{
  printf 'HG_MANAGED_BY=home-gateway-v1\n'
  write_env_line HG_LAN_INTERFACE "${LAN_INTERFACE}"
  write_env_line HG_LAN_CIDR "${LAN_CIDR}"
  write_env_line HG_LAN_IP "${LAN_IP}"
} >"${TELEMETRY_ENV_TEMP}"
chown root:root "${TELEMETRY_ENV_TEMP}"
chmod 0600 "${TELEMETRY_ENV_TEMP}"
mv -fT -- "${TELEMETRY_ENV_TEMP}" /etc/home-gateway-telemetry.env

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

echo "[2/6] 检查 Tailscale 安全远程访问"
if command -v tailscale >/dev/null 2>&1; then
  if tailscale status >/dev/null 2>&1; then
    echo "已检测到 Tailscale；安装器不会修改 accept-dns 或覆盖现有 advertise-routes。"
    echo "仅远程访问 8088 不需要发布家庭子网路由。"
  else
    echo "Tailscale 尚未登录；其余集成仍会继续安装。" >&2
  fi
else
  echo "未找到 Tailscale，跳过远程访问防火墙配置。"
fi

echo "[3/6] 安装并校验 AdGuard Home ${ADGUARD_VERSION}"
if [[ -d /opt/AdGuardHome && ! -L /opt/AdGuardHome ]]; then
  ADGUARD_OPT_DIR_EXISTED=1
  ADGUARD_OPT_DIR_UID="$(stat -c '%u' /opt/AdGuardHome)"
  ADGUARD_OPT_DIR_GID="$(stat -c '%g' /opt/AdGuardHome)"
  ADGUARD_OPT_DIR_MODE="$(stat -c '%a' /opt/AdGuardHome)"
fi
if [[ -d "${ADGUARD_DATA}" && ! -L "${ADGUARD_DATA}" ]]; then
  ADGUARD_DATA_DIR_EXISTED=1
  ADGUARD_DATA_DIR_UID="$(stat -c '%u' "${ADGUARD_DATA}")"
  ADGUARD_DATA_DIR_GID="$(stat -c '%g' "${ADGUARD_DATA}")"
  ADGUARD_DATA_DIR_MODE="$(stat -c '%a' "${ADGUARD_DATA}")"
fi
ADGUARD_INSTALL_TOUCHED=1
if ! getent group adguardhome >/dev/null; then
  groupadd --system adguardhome
  ADGUARD_GROUP_CREATED=1
fi
if ! id -u adguardhome >/dev/null 2>&1; then
  useradd --system --gid adguardhome --home-dir "${ADGUARD_DATA}" --shell /usr/sbin/nologin adguardhome
  ADGUARD_USER_CREATED=1
fi
/usr/bin/python3 - "${ADGUARD_DATA}" <<'PY'
import grp
import pathlib
import pwd
import sys

users = pwd.getpwall()
groups = grp.getgrall()
group = grp.getgrnam("adguardhome")
account = pwd.getpwnam("adguardhome")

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
if not 0 < group.gr_gid < gid_min or sum(item.gr_gid == group.gr_gid for item in groups) != 1 \
        or set(group.gr_mem) - {"adguardhome"} \
        or {item.pw_name for item in users if item.pw_gid == group.gr_gid} - {"adguardhome"}:
    raise SystemExit("既有 adguardhome 组包含冲突 GID 或未授权成员")
if not 0 < account.pw_uid < uid_min or sum(item.pw_uid == account.pw_uid for item in users) != 1 \
        or account.pw_gid != group.gr_gid or account.pw_dir != sys.argv[1] \
        or pathlib.PurePosixPath(account.pw_shell).name not in {"nologin", "false"}:
    raise SystemExit("既有 adguardhome 账户不是预期的独占 nologin 系统身份")
PY
ADGUARD_UID="$(id -u adguardhome)"
if [[ ${ADGUARD_DATA_DIR_EXISTED} -eq 1 ]]; then
  /usr/bin/python3 - "${ADGUARD_DATA}" "${ADGUARD_CONFIG}" "${ADGUARD_UID}" <<'PY'
import os
import stat
import sys

root, config, expected_uid = os.path.abspath(sys.argv[1]), os.path.abspath(sys.argv[2]), int(sys.argv[3])
entries = 0
total = 0
for current_root, directories, files in os.walk(root, topdown=True, followlinks=False):
    for name in [*directories, *files]:
        path = os.path.join(current_root, name)
        metadata = os.lstat(path)
        entries += 1
        if entries > 100_000:
            raise SystemExit("现有 AdGuard 数据目录条目过多，拒绝自动接管")
        if stat.S_ISLNK(metadata.st_mode) or not (stat.S_ISDIR(metadata.st_mode) or stat.S_ISREG(metadata.st_mode)):
            raise SystemExit("现有 AdGuard 数据目录含链接或特殊文件，拒绝自动接管")
        if metadata.st_mode & 0o022:
            raise SystemExit("现有 AdGuard 数据含可被组或其他用户写入的路径")
        total += metadata.st_size if stat.S_ISREG(metadata.st_mode) else 0
        if total > 1024 * 1024 * 1024:
            raise SystemExit("现有 AdGuard 数据超过 1 GiB，拒绝自动扫描接管")
        if metadata.st_uid != expected_uid and not (path == config and metadata.st_uid == 0):
            raise SystemExit("现有 AdGuard 数据不是 adguardhome 所有；请先按原部署方式迁移，安装器不会递归改权")
PY
fi
if systemctl is-active --quiet AdGuardHome.service; then
  ADGUARD_WAS_ACTIVE=1
  systemctl stop AdGuardHome.service
fi
/usr/bin/pkill -TERM -u "${ADGUARD_UID}" 2>/dev/null || true
sleep 1
/usr/bin/pkill -KILL -u "${ADGUARD_UID}" 2>/dev/null || true
if /usr/bin/pgrep -u "${ADGUARD_UID}" >/dev/null 2>&1; then
  echo "adguardhome 账户仍有残留进程；为避免数据目录竞态，增强安装已中止。" >&2
  exit 1
fi
for managed_dir in /opt/AdGuardHome "${ADGUARD_DATA}"; do
  if [[ -L "${managed_dir}" || ( -e "${managed_dir}" && ! -d "${managed_dir}" ) ]]; then
    echo "AdGuard Home 受管路径必须是目录且不能是符号链接：${managed_dir}" >&2
    exit 1
  fi
  if [[ -d "${managed_dir}" ]]; then
    directory_owner="$(stat -c '%u' "${managed_dir}")"
    directory_mode="$((8#$(stat -c '%a' "${managed_dir}")))"
    if [[ "${directory_owner}" != "0" && "${directory_owner}" != "${ADGUARD_UID}" ]] || \
       ((directory_mode & 8#022)); then
      echo "AdGuard Home 受管目录的属主或权限不安全：${managed_dir}" >&2
      exit 1
    fi
  fi
done
for managed_file in "${ADGUARD_CONFIG}" "${LEGACY_ADGUARD_CONFIG}"; do
  if [[ -L "${managed_file}" || ( -e "${managed_file}" && ! -f "${managed_file}" ) ]]; then
    echo "AdGuard Home 配置路径必须是普通文件且不能是符号链接：${managed_file}" >&2
    exit 1
  fi
  if [[ -f "${managed_file}" ]]; then
    config_owner="$(stat -c '%u' "${managed_file}")"
    config_mode="$((8#$(stat -c '%a' "${managed_file}")))"
    config_links="$(stat -c '%h' "${managed_file}")"
    config_size="$(stat -c '%s' "${managed_file}")"
    if [[ "${config_owner}" != "0" && "${config_owner}" != "${ADGUARD_UID}" ]] || \
       ((config_mode & 8#022)) || [[ "${config_links}" != "1" || "${config_size}" -gt 16777216 ]]; then
      echo "AdGuard Home 配置的属主、权限、链接数或大小不安全：${managed_file}" >&2
      exit 1
    fi
  fi
done
if [[ -f "${ADGUARD_CONFIG}" ]]; then
  ADGUARD_CONFIG_EXISTED=1
  ADGUARD_CONFIG_BACKUP="${TEMP_DIR}/AdGuardHome.yaml.before"
  ADGUARD_CONFIG_METADATA="$(/usr/bin/python3 - "${ADGUARD_CONFIG}" "${ADGUARD_CONFIG_BACKUP}" <<'PY'
import os
import stat
import sys

source, destination = sys.argv[1:]
flags = os.O_RDONLY | getattr(os, "O_CLOEXEC", 0) | getattr(os, "O_NOFOLLOW", 0)
descriptor = os.open(source, flags)
try:
    metadata = os.fstat(descriptor)
    current = os.lstat(source)
    if not stat.S_ISREG(metadata.st_mode) or metadata.st_nlink != 1 or metadata.st_size > 16 * 1024 * 1024 \
            or current.st_dev != metadata.st_dev or current.st_ino != metadata.st_ino:
        raise SystemExit("现有 AdGuard 配置类型、链接数或大小不安全")
    payload = b""
    while len(payload) <= 16 * 1024 * 1024:
        chunk = os.read(descriptor, 1024 * 1024)
        if not chunk:
            break
        payload += chunk
    if len(payload) > 16 * 1024 * 1024:
        raise SystemExit("现有 AdGuard 配置过大")
finally:
    os.close(descriptor)
target = os.open(destination, os.O_WRONLY | os.O_CREAT | os.O_EXCL, 0o600)
try:
    view = memoryview(payload)
    while view:
        written = os.write(target, view)
        if written <= 0:
            raise OSError("无法备份 AdGuard 配置")
        view = view[written:]
    os.fsync(target)
finally:
    os.close(target)
print(f"{metadata.st_uid}:{metadata.st_gid}:{metadata.st_mode & 0o777:o}")
PY
  )"
  if [[ ! "${ADGUARD_CONFIG_METADATA}" =~ ^([0-9]+):([0-9]+):([0-7]{3,4})$ ]]; then
    echo "无法安全记录 AdGuard 配置元数据。" >&2
    exit 1
  fi
  ADGUARD_CONFIG_UID="${BASH_REMATCH[1]}"
  ADGUARD_CONFIG_GID="${BASH_REMATCH[2]}"
  ADGUARD_CONFIG_MODE="${BASH_REMATCH[3]}"
fi
if [[ -e "${ADGUARD_MANAGED_MARKER}" || -L "${ADGUARD_MANAGED_MARKER}" ]]; then
  if [[ -L "${ADGUARD_MANAGED_MARKER}" || ! -f "${ADGUARD_MANAGED_MARKER}" ]] || \
     [[ "$(stat -c '%u' "${ADGUARD_MANAGED_MARKER}")" != "0" ]] || \
     (( (8#$(stat -c '%a' "${ADGUARD_MANAGED_MARKER}") & 8#022) != 0 )) || \
     ! grep -Fxq 'home-gateway-adguard-config-v1' "${ADGUARD_MANAGED_MARKER}"; then
    echo "AdGuard 管理标记不安全，已拒绝修改配置。" >&2
    exit 1
  fi
  ADGUARD_CONFIG_MANAGED=1
fi
case "$(uname -m)" in
  x86_64|amd64)
    ADGUARD_ARCH=amd64
    ADGUARD_SHA256=9d77af61881fbcef04ba50d53fa80af16ce8dd9b02fdb4faea154b741d08c72b
    ;;
  aarch64|arm64)
    ADGUARD_ARCH=arm64
    ADGUARD_SHA256=e095d38e67cd72e0190fbe5f23177c0bdafd35ba83cf387b8147cd70d842b9d2
    ;;
  *)
    echo "当前 CPU 架构不在 AdGuard Home 安全安装白名单中：$(uname -m)" >&2
    exit 1
    ;;
esac
INSTALL_ADGUARD_BINARY=1
SAFE_EXISTING_BINARY=0
if [[ -x "${ADGUARD_BIN}" && ! -L "${ADGUARD_BIN}" && ! -L /opt/AdGuardHome ]]; then
  binary_owner="$(stat -c '%u' "${ADGUARD_BIN}")"
  binary_mode="$((8#$(stat -c '%a' "${ADGUARD_BIN}")))"
  directory_owner="$(stat -c '%u' /opt/AdGuardHome)"
  directory_mode="$((8#$(stat -c '%a' /opt/AdGuardHome)))"
  if [[ "${binary_owner}" == "0" && "${directory_owner}" == "0" && \
        $((binary_mode & 8#022)) -eq 0 && $((directory_mode & 8#022)) -eq 0 ]]; then
    SAFE_EXISTING_BINARY=1
  fi
fi
if [[ ${SAFE_EXISTING_BINARY} -eq 1 ]]; then
  existing_version_output="$(timeout 5 "${ADGUARD_BIN}" --version 2>/dev/null || true)"
  version_decision="$(/usr/bin/python3 - "${ADGUARD_VERSION}" "${existing_version_output}" <<'PY'
import re
import sys

target = tuple(map(int, sys.argv[1].split(".")))
match = re.search(r"(?<!\d)v?(\d+)\.(\d+)\.(\d+)(?!\d)", sys.argv[2])
if not match:
    print("unknown")
else:
    current = tuple(map(int, match.groups()))
    print("keep" if current > target else "replace")
PY
)"
  if [[ "${version_decision}" == "keep" ]]; then
    INSTALL_ADGUARD_BINARY=0
    echo "检测到比内置版本更新的 AdGuard Home，保留现有二进制，避免降级。"
  elif [[ "${version_decision}" == "unknown" && -s "${ADGUARD_CONFIG}" ]]; then
    echo "无法识别现有 AdGuard Home 版本；为保护已有配置，已拒绝覆盖。" >&2
    exit 1
  fi
elif [[ -e "${ADGUARD_BIN}" || -L "${ADGUARD_BIN}" ]]; then
  echo "现有 AdGuard Home 二进制不满足 root 所有、不可写、可执行且非链接要求；已拒绝备份、执行或覆盖它。" >&2
  exit 1
fi
install -d -o root -g root -m 0755 /opt/AdGuardHome
install -d -o adguardhome -g adguardhome -m 0750 "${ADGUARD_DATA}"
if [[ ${INSTALL_ADGUARD_BINARY} -eq 1 ]]; then
  archive="${TEMP_DIR}/AdGuardHome.tar.gz"
  extract_dir="${TEMP_DIR}/extract"
  install -d -m 0700 "${extract_dir}"
  curl --proto '=https' --proto-redir '=https' --tlsv1.2 -fL --retry 3 --connect-timeout 15 \
    -o "${archive}" \
    "https://github.com/AdguardTeam/AdGuardHome/releases/download/v${ADGUARD_VERSION}/AdGuardHome_linux_${ADGUARD_ARCH}.tar.gz"
  printf '%s  %s\n' "${ADGUARD_SHA256}" "${archive}" | sha256sum -c -
  extracted_binary="${extract_dir}/AdGuardHome"
  /usr/bin/python3 - "${archive}" "${extracted_binary}" <<'PY'
import os
import sys
import tarfile
from pathlib import PurePosixPath

archive_path, destination = sys.argv[1:]
try:
    with tarfile.open(archive_path, mode="r:gz") as bundle:
        members = bundle.getmembers()
        if not members or len(members) > 256:
            raise ValueError("unexpected member count")
        candidates = []
        total_regular_size = 0
        for member in members:
            name = member.name
            path = PurePosixPath(name)
            if not name or name.startswith("/") or "\\" in name or ".." in path.parts:
                raise ValueError("unsafe member path")
            if member.issym() or member.islnk() or member.isdev() or member.isfifo():
                raise ValueError("unsafe member type")
            if member.isfile():
                if member.size < 0 or member.size > 128 * 1024 * 1024:
                    raise ValueError("unsafe member size")
                total_regular_size += member.size
                if total_regular_size > 256 * 1024 * 1024:
                    raise ValueError("archive is too large")
                if path.name == "AdGuardHome":
                    candidates.append(member)
            elif not member.isdir():
                raise ValueError("unsupported member type")
        if len(candidates) != 1 or candidates[0].size < 1024 * 1024:
            raise ValueError("missing unique AdGuardHome binary")

        source = bundle.extractfile(candidates[0])
        if source is None:
            raise ValueError("cannot read AdGuardHome binary")
        flags = os.O_WRONLY | os.O_CREAT | os.O_EXCL | getattr(os, "O_CLOEXEC", 0)
        descriptor = os.open(destination, flags, 0o700)
        written = 0
        try:
            while True:
                chunk = source.read(1024 * 1024)
                if not chunk:
                    break
                view = memoryview(chunk)
                while view:
                    count = os.write(descriptor, view)
                    if count <= 0:
                        raise OSError("short write")
                    written += count
                    view = view[count:]
            os.fsync(descriptor)
        except BaseException:
            os.close(descriptor)
            descriptor = -1
            os.unlink(destination)
            raise
        finally:
            if descriptor >= 0:
                os.close(descriptor)
            source.close()
        if written != candidates[0].size:
            os.unlink(destination)
            raise ValueError("truncated AdGuardHome binary")
except (OSError, tarfile.TarError, ValueError) as exc:
    raise SystemExit(f"AdGuard Home 发布包结构不安全：{exc}") from exc
PY
  if [[ -L "${extracted_binary}" || ! -f "${extracted_binary}" ]]; then
    echo "AdGuard Home 发布包结构不安全。" >&2
    exit 1
  fi
  if [[ -f "${ADGUARD_BIN}" && ! -L "${ADGUARD_BIN}" ]]; then
    ADGUARD_BINARY_BACKUP="${TEMP_DIR}/AdGuardHome.previous"
    ADGUARD_BINARY_UID="$(stat -c '%u' "${ADGUARD_BIN}")"
    ADGUARD_BINARY_GID="$(stat -c '%g' "${ADGUARD_BIN}")"
    ADGUARD_BINARY_MODE="$(stat -c '%a' "${ADGUARD_BIN}")"
    install -o root -g root -m 0700 "${ADGUARD_BIN}" "${ADGUARD_BINARY_BACKUP}"
  elif [[ -L "${ADGUARD_BIN}" ]]; then
    echo "现有 AdGuard Home 二进制不能是符号链接。" >&2
    exit 1
  fi
  ADGUARD_NEW_BINARY="$(mktemp /opt/AdGuardHome/.AdGuardHome.new.XXXXXX)"
  install -o root -g root -m 0755 "${extracted_binary}" "${ADGUARD_NEW_BINARY}"
  installed_version="$(timeout 5 "${ADGUARD_NEW_BINARY}" --version 2>/dev/null || true)"
  if ! /usr/bin/python3 - "${ADGUARD_VERSION}" "${installed_version}" <<'PY'
import re
import sys

match = re.search(r"(?<!\d)v?(\d+)\.(\d+)\.(\d+)(?!\d)", sys.argv[2])
raise SystemExit(0 if match and ".".join(match.groups()) == sys.argv[1] else 1)
PY
  then
    echo "校验后的 AdGuard Home 二进制版本与目标版本不一致。" >&2
    exit 1
  fi
  ADGUARD_BINARY_REPLACED=1
  mv -fT -- "${ADGUARD_NEW_BINARY}" "${ADGUARD_BIN}"
  ADGUARD_NEW_BINARY=""
fi

if [[ ! -s "${ADGUARD_CONFIG}" && -s "${LEGACY_ADGUARD_CONFIG}" ]]; then
  /usr/bin/python3 - "${LEGACY_ADGUARD_CONFIG}" "${ADGUARD_CONFIG}" \
    "$(id -u adguardhome)" "$(id -g adguardhome)" <<'PY'
import os
import stat
import sys

source, destination, owner, group = sys.argv[1], sys.argv[2], int(sys.argv[3]), int(sys.argv[4])
limit = 16 * 1024 * 1024
read_flags = os.O_RDONLY | getattr(os, "O_CLOEXEC", 0) | getattr(os, "O_NOFOLLOW", 0) \
    | getattr(os, "O_NONBLOCK", 0)
source_fd = os.open(source, read_flags)
try:
    before = os.fstat(source_fd)
    current = os.lstat(source)
    if not stat.S_ISREG(before.st_mode) or before.st_nlink != 1 \
            or not 0 < before.st_size <= limit \
            or before.st_uid not in {0, owner} or before.st_mode & 0o022 \
            or (current.st_dev, current.st_ino) != (before.st_dev, before.st_ino):
        raise SystemExit("旧版 AdGuard 配置的类型、属主、权限、链接数或大小不安全")
    signature = (
        before.st_dev, before.st_ino, before.st_mode, before.st_uid, before.st_gid,
        before.st_nlink, before.st_size, before.st_mtime_ns, before.st_ctime_ns,
    )
    payload = bytearray()
    while len(payload) < before.st_size:
        chunk = os.read(source_fd, min(1024 * 1024, before.st_size - len(payload)))
        if not chunk:
            raise SystemExit("读取旧版 AdGuard 配置时文件被截断")
        payload.extend(chunk)
    if os.read(source_fd, 1):
        raise SystemExit("读取旧版 AdGuard 配置时文件大小发生变化")
    after = os.fstat(source_fd)
    after_signature = (
        after.st_dev, after.st_ino, after.st_mode, after.st_uid, after.st_gid,
        after.st_nlink, after.st_size, after.st_mtime_ns, after.st_ctime_ns,
    )
    if after_signature != signature:
        raise SystemExit("读取旧版 AdGuard 配置时文件发生变化")
finally:
    os.close(source_fd)

if os.path.lexists(destination):
    destination_check = os.open(destination, read_flags)
    try:
        existing = os.fstat(destination_check)
        current = os.lstat(destination)
        if not stat.S_ISREG(existing.st_mode) or existing.st_nlink != 1 or existing.st_size != 0 \
                or existing.st_uid not in {0, owner} or existing.st_mode & 0o022 \
                or (current.st_dev, current.st_ino) != (existing.st_dev, existing.st_ino):
            raise SystemExit("现有 AdGuard 配置占位文件不安全")
    finally:
        os.close(destination_check)
    os.unlink(destination)

create_flags = os.O_WRONLY | os.O_CREAT | os.O_EXCL | getattr(os, "O_CLOEXEC", 0) \
    | getattr(os, "O_NOFOLLOW", 0)
destination_fd = os.open(destination, create_flags, 0o600)
try:
    view = memoryview(payload)
    while view:
        written = os.write(destination_fd, view)
        if written <= 0:
            raise OSError("无法迁移旧版 AdGuard 配置")
        view = view[written:]
    os.fchown(destination_fd, owner, group)
    os.fchmod(destination_fd, 0o600)
    os.fsync(destination_fd)
    installed = os.fstat(destination_fd)
    current = os.lstat(destination)
    if not stat.S_ISREG(installed.st_mode) or installed.st_nlink != 1 \
            or installed.st_size != len(payload) \
            or (installed.st_uid, installed.st_gid, installed.st_mode & 0o777) != (owner, group, 0o600) \
            or (current.st_dev, current.st_ino) != (installed.st_dev, installed.st_ino):
        raise SystemExit("迁移后的 AdGuard 配置未通过安全校验")
finally:
    os.close(destination_fd)
PY
  if [[ ( -e /opt/AdGuardHome/data || -L /opt/AdGuardHome/data ) && \
        ! -e "${ADGUARD_DATA}/data" && ! -L "${ADGUARD_DATA}/data" ]]; then
    ADGUARD_DATA_MIGRATION_STAGING=".home-gateway-data-migration.$(/usr/bin/python3 -c \
      'import secrets; print(secrets.token_hex(16))')"
    ADGUARD_DATA_MIGRATION_STATE="${TEMP_DIR}/adguard-data-migration.state"
    ADGUARD_DATA_MIGRATION_STARTED=1
    /usr/bin/python3 - /opt/AdGuardHome/data "${ADGUARD_DATA}" \
      "${ADGUARD_DATA_MIGRATION_STAGING}" "${ADGUARD_DATA_MIGRATION_STATE}" \
      "$(id -u adguardhome)" "$(id -g adguardhome)" <<'PY'
import ctypes
import errno
import os
import stat
import sys

source_path, parent_path, staging, state_path, owner, group = sys.argv[1:]
owner, group = int(owner), int(group)
allowed_owners = {0, owner}
entry_limit = 100_000
size_limit = 1024 * 1024 * 1024
depth_limit = 32
entries = 0
total_size = 0
read_flags = os.O_RDONLY | getattr(os, "O_CLOEXEC", 0) | getattr(os, "O_NOFOLLOW", 0) \
    | getattr(os, "O_NONBLOCK", 0)
directory_flags = read_flags | getattr(os, "O_DIRECTORY", 0)

def signature(metadata):
    return (
        metadata.st_dev, metadata.st_ino, metadata.st_mode, metadata.st_uid, metadata.st_gid,
        metadata.st_nlink, metadata.st_size, metadata.st_mtime_ns, metadata.st_ctime_ns,
    )

def write_all(descriptor, payload):
    view = memoryview(payload)
    while view:
        written = os.write(descriptor, view)
        if written <= 0:
            raise OSError("无法写入 AdGuard 数据迁移状态")
        view = view[written:]

def write_state(path, payload, exclusive=True):
    flags = os.O_WRONLY | os.O_CREAT | getattr(os, "O_CLOEXEC", 0) | getattr(os, "O_NOFOLLOW", 0)
    flags |= os.O_EXCL if exclusive else os.O_TRUNC
    descriptor = os.open(path, flags, 0o600)
    try:
        write_all(descriptor, payload)
        os.fchmod(descriptor, 0o600)
        os.fsync(descriptor)
    finally:
        os.close(descriptor)

def validate_common(metadata, filesystem):
    if metadata.st_dev != filesystem:
        raise SystemExit("旧版 AdGuard 数据含跨设备条目，拒绝迁移")
    if metadata.st_uid not in allowed_owners or metadata.st_mode & 0o022:
        raise SystemExit("旧版 AdGuard 数据含不安全属主或可写权限，拒绝迁移")

def copy_tree(source_fd, destination_fd, filesystem, depth=0):
    global entries, total_size
    directory_before = os.fstat(source_fd)
    validate_common(directory_before, filesystem)
    if not stat.S_ISDIR(directory_before.st_mode):
        raise SystemExit("旧版 AdGuard 数据源不是普通目录")
    with os.scandir(source_fd) as iterator:
        for item in iterator:
            name = item.name
            item_depth = depth + 1
            if item_depth > depth_limit:
                raise SystemExit("旧版 AdGuard 数据目录层级超过 32 层，拒绝迁移")
            metadata = os.stat(name, dir_fd=source_fd, follow_symlinks=False)
            validate_common(metadata, filesystem)
            entries += 1
            if entries > entry_limit:
                raise SystemExit("旧版 AdGuard 数据条目超过 100000 个，拒绝迁移")
            if stat.S_ISDIR(metadata.st_mode):
                child_source = os.open(name, directory_flags, dir_fd=source_fd)
                try:
                    if signature(os.fstat(child_source)) != signature(metadata):
                        raise SystemExit("旧版 AdGuard 数据目录在打开时发生变化")
                    os.mkdir(name, 0o700, dir_fd=destination_fd)
                    child_destination = os.open(name, directory_flags, dir_fd=destination_fd)
                    try:
                        copy_tree(child_source, child_destination, filesystem, item_depth)
                        os.fchown(child_destination, owner, group)
                        os.fchmod(child_destination, 0o750)
                        os.fsync(child_destination)
                    finally:
                        os.close(child_destination)
                finally:
                    os.close(child_source)
                if signature(os.stat(name, dir_fd=source_fd, follow_symlinks=False)) != signature(metadata):
                    raise SystemExit("旧版 AdGuard 数据目录在复制时发生变化")
            elif stat.S_ISREG(metadata.st_mode):
                if metadata.st_nlink != 1:
                    raise SystemExit("旧版 AdGuard 数据含硬链接，拒绝迁移")
                total_size += metadata.st_size
                if total_size > size_limit:
                    raise SystemExit("旧版 AdGuard 数据超过 1 GiB，拒绝迁移")
                child_source = os.open(name, read_flags, dir_fd=source_fd)
                try:
                    opened = os.fstat(child_source)
                    if signature(opened) != signature(metadata) or not stat.S_ISREG(opened.st_mode) \
                            or opened.st_nlink != 1:
                        raise SystemExit("旧版 AdGuard 数据文件在打开时发生变化")
                    create_flags = os.O_WRONLY | os.O_CREAT | os.O_EXCL \
                        | getattr(os, "O_CLOEXEC", 0) | getattr(os, "O_NOFOLLOW", 0)
                    child_destination = os.open(name, create_flags, 0o600, dir_fd=destination_fd)
                    try:
                        remaining = opened.st_size
                        while remaining:
                            chunk = os.read(child_source, min(1024 * 1024, remaining))
                            if not chunk:
                                raise SystemExit("旧版 AdGuard 数据文件在读取时被截断")
                            write_all(child_destination, chunk)
                            remaining -= len(chunk)
                        if os.read(child_source, 1):
                            raise SystemExit("旧版 AdGuard 数据文件大小在复制时发生变化")
                        if signature(os.fstat(child_source)) != signature(opened):
                            raise SystemExit("旧版 AdGuard 数据文件在复制时发生变化")
                        os.fchown(child_destination, owner, group)
                        os.fchmod(child_destination, 0o600)
                        os.fsync(child_destination)
                        installed = os.fstat(child_destination)
                        if not stat.S_ISREG(installed.st_mode) or installed.st_nlink != 1 \
                                or installed.st_size != opened.st_size \
                                or (installed.st_uid, installed.st_gid, installed.st_mode & 0o777) \
                                != (owner, group, 0o600):
                            raise SystemExit("迁移后的 AdGuard 数据文件校验失败")
                    finally:
                        os.close(child_destination)
                finally:
                    os.close(child_source)
                if signature(os.stat(name, dir_fd=source_fd, follow_symlinks=False)) != signature(metadata):
                    raise SystemExit("旧版 AdGuard 数据文件路径在复制时发生变化")
            else:
                raise SystemExit("旧版 AdGuard 数据含符号链接或特殊文件，拒绝迁移")
    if signature(os.fstat(source_fd)) != signature(directory_before):
        raise SystemExit("旧版 AdGuard 数据目录在扫描时发生变化")

write_state(state_path, f"PENDING {staging}\n".encode("ascii"))
source_fd = os.open(source_path, directory_flags)
parent_fd = os.open(parent_path, directory_flags)
try:
    source_metadata = os.fstat(source_fd)
    source_current = os.lstat(source_path)
    if not stat.S_ISDIR(source_metadata.st_mode) \
            or signature(source_metadata)[:2] != (source_current.st_dev, source_current.st_ino):
        raise SystemExit("旧版 AdGuard 数据源在打开时发生变化")
    validate_common(source_metadata, source_metadata.st_dev)
    parent_metadata = os.fstat(parent_fd)
    parent_current = os.lstat(parent_path)
    if not stat.S_ISDIR(parent_metadata.st_mode) or parent_metadata.st_uid not in allowed_owners \
            or parent_metadata.st_mode & 0o022 \
            or (parent_current.st_dev, parent_current.st_ino) != (parent_metadata.st_dev, parent_metadata.st_ino):
        raise SystemExit("AdGuard 数据迁移目标父目录不安全")
    try:
        os.stat("data", dir_fd=parent_fd, follow_symlinks=False)
    except FileNotFoundError:
        pass
    else:
        raise SystemExit("AdGuard 数据迁移目标已存在")
    os.mkdir(staging, 0o700, dir_fd=parent_fd)
    staging_fd = os.open(staging, directory_flags, dir_fd=parent_fd)
    try:
        staging_metadata = os.fstat(staging_fd)
        ready_path = state_path + ".ready"
        write_state(
            ready_path,
            f"READY {staging} {staging_metadata.st_dev} {staging_metadata.st_ino}\n".encode("ascii"),
        )
        os.replace(ready_path, state_path)
        state_directory = os.open(os.path.dirname(state_path), directory_flags)
        try:
            os.fsync(state_directory)
        finally:
            os.close(state_directory)
        copy_tree(source_fd, staging_fd, source_metadata.st_dev)
        os.fchown(staging_fd, owner, group)
        os.fchmod(staging_fd, 0o750)
        os.fsync(staging_fd)
    finally:
        os.close(staging_fd)
    source_current = os.lstat(source_path)
    if signature(os.fstat(source_fd)) != signature(source_metadata) \
            or (source_current.st_dev, source_current.st_ino) != (source_metadata.st_dev, source_metadata.st_ino):
        raise SystemExit("旧版 AdGuard 数据源在迁移时发生变化")
    libc = ctypes.CDLL(None, use_errno=True)
    renameat2 = getattr(libc, "renameat2", None)
    if renameat2 is None:
        raise SystemExit("当前系统缺少安全的 renameat2，拒绝非原子 AdGuard 数据迁移")
    renameat2.argtypes = [ctypes.c_int, ctypes.c_char_p, ctypes.c_int, ctypes.c_char_p, ctypes.c_uint]
    renameat2.restype = ctypes.c_int
    if renameat2(parent_fd, staging.encode("ascii"), parent_fd, b"data", 1) != 0:
        error = ctypes.get_errno()
        if error == errno.EEXIST:
            raise SystemExit("AdGuard 数据迁移目标在提交时已存在")
        raise OSError(error, os.strerror(error))
    os.fsync(parent_fd)
    installed = os.stat("data", dir_fd=parent_fd, follow_symlinks=False)
    if (installed.st_dev, installed.st_ino) != (staging_metadata.st_dev, staging_metadata.st_ino) \
            or not stat.S_ISDIR(installed.st_mode) \
            or (installed.st_uid, installed.st_gid, installed.st_mode & 0o777) != (owner, group, 0o750):
        raise SystemExit("迁移后的 AdGuard 数据目录校验失败")
finally:
    os.close(parent_fd)
    os.close(source_fd)
PY
    ADGUARD_DATA_MIGRATION_CREATED=1
  fi
fi

configure_managed_adguard() {
  runuser -u adguardhome -- /usr/bin/python3 /opt/home-gateway/tools/adguard_config.py configure \
    --path "${ADGUARD_CONFIG}" --lan-ip "${LAN_IP}" --upstream "${ADGUARD_UPSTREAM}" \
    --http-proxy "${ADGUARD_HTTP_PROXY}"
}

ADGUARD_USER=""
ADGUARD_PASSWORD=""
if [[ ! -s "${ADGUARD_CONFIG}" ]]; then
  ADGUARD_CONFIG_MANAGED=1
  ADGUARD_USER="homegateway"
  ADGUARD_PASSWORD="$(tr -dc 'A-Za-z0-9' </dev/urandom | head -c 28 || true)"
  if [[ ${#ADGUARD_PASSWORD} -ne 28 ]]; then
    echo "无法生成 AdGuard Home 管理凭据。" >&2
    exit 1
  fi
  if ss -H -ltn "sport = :${ADGUARD_WEB_PORT}" 2>/dev/null | grep -q .; then
    echo "AdGuard 初始化端口 ${ADGUARD_WEB_PORT} 已被其他进程占用。" >&2
    exit 1
  fi
  SETUP_UNIT="home-gateway-adguard-setup-$(printf '%x' "$$")"
  /usr/bin/systemd-run --quiet --service-type=exec --unit="${SETUP_UNIT}" \
    --property=User=adguardhome --property=Group=adguardhome \
    --property=WorkingDirectory="${ADGUARD_DATA}" \
    --property=AmbientCapabilities=CAP_NET_BIND_SERVICE \
    --property=CapabilityBoundingSet=CAP_NET_BIND_SERVICE \
    --property=NoNewPrivileges=yes --property=PrivateTmp=yes \
    --property=ProtectHome=yes --property=ProtectSystem=strict \
    --property=IPAddressDeny=any --property=IPAddressAllow=localhost \
    --property='RestrictAddressFamilies=AF_INET AF_INET6 AF_UNIX' \
    --property=ReadWritePaths="${ADGUARD_DATA}" --property=RuntimeMaxSec=60 \
    -- "${ADGUARD_BIN}" -w "${ADGUARD_DATA}" -c "${ADGUARD_CONFIG}" \
    --web-addr "127.0.0.1:${ADGUARD_WEB_PORT}" --no-check-update
  setup_ready=0
  for _ in $(seq 1 30); do
    if curl --noproxy '*' -fsS --connect-timeout 1 --max-time 2 \
      "http://127.0.0.1:${ADGUARD_WEB_PORT}/control/install/get_addresses" >/dev/null 2>&1; then
      setup_ready=1
      break
    fi
    sleep 0.5
  done
  if [[ ${setup_ready} -ne 1 ]]; then
    echo "AdGuard Home 初始化接口未就绪。" >&2
    exit 1
  fi
  payload_file="${TEMP_DIR}/configure.json"
  printf '{"web":{"ip":"127.0.0.1","port":%s},"dns":{"ip":"127.0.0.1","port":53,"autofix":false},"username":"%s","password":"%s"}\n' \
    "${ADGUARD_WEB_PORT}" "${ADGUARD_USER}" "${ADGUARD_PASSWORD}" >"${payload_file}"
  chmod 0600 "${payload_file}"
  curl --noproxy '*' -fsS --connect-timeout 5 --max-time 15 -X POST \
    -H 'Content-Type: application/json' --data-binary "@${payload_file}" \
    "http://127.0.0.1:${ADGUARD_WEB_PORT}/control/install/configure" >/dev/null
  sleep 1
  systemctl stop "${SETUP_UNIT}.service" >/dev/null 2>&1 || true
  systemctl reset-failed "${SETUP_UNIT}.service" >/dev/null 2>&1 || true
  SETUP_UNIT=""
  configure_managed_adguard
else
  echo "检测到现有 AdGuard Home 配置，将保留用户名、过滤规则和历史统计。"
  ADGUARD_USER="$(read_env_value HG_ADGUARD_API_USER 2>/dev/null || read_env_value HG_ADGUARD_API_USER "${ADGUARD_CREDENTIALS_PATH}" 2>/dev/null || true)"
  ADGUARD_PASSWORD="$(read_env_value HG_ADGUARD_API_PASSWORD 2>/dev/null || read_env_value HG_ADGUARD_API_PASSWORD "${ADGUARD_CREDENTIALS_PATH}" 2>/dev/null || true)"
  if [[ -z "${ADGUARD_USER}" || -z "${ADGUARD_PASSWORD}" ]]; then
    echo "现有 AdGuard 未保存 8088 统计凭据；DNS 过滤继续工作，但统计卡会提示接口不可用。" >&2
  fi
  if [[ ${ADGUARD_CONFIG_MANAGED} -eq 1 ]]; then
    configure_managed_adguard
  fi
fi
/usr/bin/python3 - "${ADGUARD_CONFIG}" "$(id -u adguardhome)" "$(id -g adguardhome)" <<'PY'
import os
import stat
import sys

flags = os.O_RDONLY | getattr(os, "O_CLOEXEC", 0) | getattr(os, "O_NOFOLLOW", 0)
descriptor = os.open(sys.argv[1], flags)
try:
    metadata = os.fstat(descriptor)
    if not stat.S_ISREG(metadata.st_mode) or metadata.st_nlink != 1:
        raise SystemExit("AdGuard 配置不是安全的普通文件")
    os.fchown(descriptor, int(sys.argv[2]), int(sys.argv[3]))
    os.fchmod(descriptor, 0o600)
finally:
    os.close(descriptor)
PY
chmod 0750 "${ADGUARD_DATA}"

/usr/bin/python3 /opt/home-gateway/tools/adguard_config.py validate \
  --path "${ADGUARD_CONFIG}" --web-port "${ADGUARD_WEB_PORT}" --lan-ip "${LAN_IP}"

echo "[4/6] 连接 AdGuard 与智能 DNS 分流"
ENV_UPDATE_TEMP="$(mktemp /etc/.home-gateway.env.XXXXXX)"
grep -Ev '^[[:space:]]*(HG_INITIAL_PASSWORD|HG_ADGUARD_DNS|HG_ADGUARD_API_URL|HG_ADGUARD_API_USER|HG_ADGUARD_API_PASSWORD|HG_TELEMETRY_PATH|HG_TAILSCALE_LAN_ROUTE)[[:space:]]*=' \
  "${ENV_PATH}" >"${ENV_UPDATE_TEMP}" || [[ $? -eq 1 ]]
write_env_line HG_ADGUARD_DNS 127.0.0.1:53 >>"${ENV_UPDATE_TEMP}"
write_env_line HG_ADGUARD_API_URL "http://127.0.0.1:${ADGUARD_WEB_PORT}" >>"${ENV_UPDATE_TEMP}"
[[ -n "${ADGUARD_USER}" ]] && write_env_line HG_ADGUARD_API_USER "${ADGUARD_USER}" >>"${ENV_UPDATE_TEMP}"
[[ -n "${ADGUARD_PASSWORD}" ]] && write_env_line HG_ADGUARD_API_PASSWORD "${ADGUARD_PASSWORD}" >>"${ENV_UPDATE_TEMP}"
write_env_line HG_TELEMETRY_PATH /run/home-gateway/telemetry.json >>"${ENV_UPDATE_TEMP}"
write_env_line HG_TAILSCALE_LAN_ROUTE "${LAN_CIDR}" >>"${ENV_UPDATE_TEMP}"
chown root:home-gateway "${ENV_UPDATE_TEMP}"
chmod 0640 "${ENV_UPDATE_TEMP}"
mv -fT -- "${ENV_UPDATE_TEMP}" "${ENV_PATH}"

ADGUARD_UNIT_TEMP="$(mktemp /etc/systemd/system/.AdGuardHome.service.XXXXXX)"
install -o root -g root -m 0644 "${SOURCE_DIR}/systemd/AdGuardHome.service" "${ADGUARD_UNIT_TEMP}"
ADGUARD_UNIT_CHANGED=1
mv -fT -- "${ADGUARD_UNIT_TEMP}" /etc/systemd/system/AdGuardHome.service
systemctl daemon-reload
SINGBOX_RUNTIME_MAY_HAVE_CHANGED=1
if [[ ${PROXY_CONFIGURED} -eq 1 ]]; then
  runuser -u home-gateway -- env HG_ADGUARD_DNS=127.0.0.1:53 PYTHONPATH=/opt/home-gateway \
    /usr/bin/python3 /opt/home-gateway/tools/apply_current_config.py \
      --state "${STATE_PATH}" --sing-box "${SINGBOX_CONFIG}"
else
  echo "已跳过占位代理的 sing-box 应用；保存真实节点后再启用透明路由。"
fi
systemctl enable --now AdGuardHome.service
sleep 1
/usr/bin/python3 - <<'PY'
import os
import random
import socket
import struct

transaction = random.SystemRandom().randrange(1, 65536)
name = b"".join(bytes((len(label),)) + label for label in b"www.baidu.com".split(b".")) + b"\0"
query = struct.pack("!HHHHHH", transaction, 0x0100, 1, 0, 0, 0) + name + struct.pack("!HH", 1, 1)
with socket.socket(socket.AF_INET, socket.SOCK_DGRAM) as client:
    client.settimeout(5)
    client.sendto(query, ("127.0.0.1", 53))
    response, peer = client.recvfrom(4096)
if peer[0] != "127.0.0.1" or len(response) < 12:
    raise SystemExit("AdGuard DNS 验证响应无效")
reply_id, flags, _questions, answers, _authority, _additional = struct.unpack("!HHHHHH", response[:12])
if reply_id != transaction or not flags & 0x8000 or flags & 0x000F or answers < 1:
    raise SystemExit("AdGuard DNS 没有返回可用解析结果")
PY
echo "[5/6] 启动实时设备与流量统计"
systemctl enable home-gateway-telemetry.service >/dev/null
if [[ -L /run/home-gateway/telemetry.json || -f /run/home-gateway/telemetry.json ]]; then
  rm -f -- /run/home-gateway/telemetry.json
elif [[ -e /run/home-gateway/telemetry.json ]]; then
  echo "遥测运行时状态路径不是普通文件，已拒绝覆盖。" >&2
  exit 1
fi
systemctl restart home-gateway-telemetry.service
systemctl restart home-gateway.service

echo "[6/6] 验证集成状态"
systemctl is-active --quiet AdGuardHome.service
systemctl is-active --quiet home-gateway.service
telemetry_ready=0
telemetry_stable=0
for _ in $(seq 1 30); do
  if systemctl is-active --quiet home-gateway-telemetry.service && \
     [[ "$(systemctl show home-gateway-telemetry.service --property=SubState --value)" == "running" ]] && \
     /usr/bin/python3 - /run/home-gateway/telemetry.json <<'PY' >/dev/null 2>&1
import json
import os
import stat
import sys
import time

flags = os.O_RDONLY | getattr(os, "O_CLOEXEC", 0) | getattr(os, "O_NOFOLLOW", 0)
descriptor = os.open(sys.argv[1], flags)
try:
    metadata = os.fstat(descriptor)
    if not stat.S_ISREG(metadata.st_mode) or metadata.st_nlink != 1 \
            or metadata.st_uid != 0 or metadata.st_mode & 0o027 \
            or not 0 < metadata.st_size <= 2 * 1024 * 1024:
        raise SystemExit(1)
    chunks = []
    remaining = metadata.st_size
    while remaining:
        chunk = os.read(descriptor, min(remaining, 1024 * 1024))
        if not chunk:
            raise SystemExit(1)
        chunks.append(chunk)
        remaining -= len(chunk)
    if os.read(descriptor, 1):
        raise SystemExit(1)
finally:
    os.close(descriptor)
value = json.loads(b"".join(chunks).decode("utf-8"))
updated_at = value.get("updated_at") if isinstance(value, dict) else None
devices = value.get("devices") if isinstance(value, dict) else None
if type(updated_at) is not int or abs(int(time.time()) - updated_at) > 15 \
        or not isinstance(devices, list) or len(devices) > 64:
    raise SystemExit(1)
PY
  then
    telemetry_stable=$((telemetry_stable + 1))
    if [[ ${telemetry_stable} -ge 3 ]]; then
      telemetry_ready=1
      break
    fi
  else
    telemetry_stable=0
  fi
  sleep 0.5
done
if [[ ${telemetry_ready} -ne 1 ]]; then
  echo "实时设备与流量统计服务未能稳定启动或生成新鲜状态。" >&2
  exit 1
fi
home_gateway_ready=0
for _ in $(seq 1 30); do
  if curl --noproxy '*' -fsS --connect-timeout 1 --max-time 2 \
    "http://127.0.0.1:${LISTEN_PORT}/" >/dev/null 2>&1; then
    home_gateway_ready=1
    break
  fi
  sleep 0.5
done
if [[ ${home_gateway_ready} -ne 1 ]]; then
  echo "栖流管理服务在重启后未能及时通过本机 HTTP 健康检查。" >&2
  exit 1
fi
if [[ ${ADGUARD_CONFIG_MANAGED} -eq 1 && ! -e "${ADGUARD_MANAGED_MARKER}" ]]; then
  marker_temp="$(mktemp "${SYSTEM_STATE_DIR}/.adguard-config-managed.XXXXXX")"
  printf 'home-gateway-adguard-config-v1\n' >"${marker_temp}"
  chown root:root "${marker_temp}"
  chmod 0600 "${marker_temp}"
  ADGUARD_MARKER_CREATED=1
  mv -fT -- "${marker_temp}" "${ADGUARD_MANAGED_MARKER}"
fi
if [[ -n "${ADGUARD_USER}" && -n "${ADGUARD_PASSWORD}" ]]; then
  credentials_temp="$(mktemp /etc/.adguardhome-home-gateway.env.XXXXXX)"
  write_env_line HG_ADGUARD_API_USER "${ADGUARD_USER}" >"${credentials_temp}"
  write_env_line HG_ADGUARD_API_PASSWORD "${ADGUARD_PASSWORD}" >>"${credentials_temp}"
  chown root:root "${credentials_temp}"
  chmod 0600 "${credentials_temp}"
  ADGUARD_CREDENTIALS_CHANGED=1
  mv -fT -- "${credentials_temp}" "${ADGUARD_CREDENTIALS_PATH}"
fi
UFW_INTEGRATION_ARGS=(--adguard)
command -v tailscale >/dev/null 2>&1 && UFW_INTEGRATION_ARGS+=(--tailscale)
if ! /usr/bin/python3 /usr/local/libexec/home-gateway-ufw reconcile \
  --interface "${LAN_INTERFACE}" --cidr "${LAN_CIDR}" --admin-port "${LISTEN_PORT}" \
  "${UFW_INTEGRATION_ARGS[@]}"; then
  echo "UFW 规则对账失败；服务已安全运行，但局域网访问可能被防火墙阻止，请检查 ufw status。" >&2
fi
INSTALL_COMPLETE=1
echo "家庭网络集成完成：http://${LAN_IP}:${LISTEN_PORT}/#network"
TAILSCALE_IP=""
if command -v tailscale >/dev/null 2>&1; then
  TAILSCALE_IP="$(tailscale ip -4 2>/dev/null | awk 'NR==1 {print $1}' || true)"
fi
[[ -n "${TAILSCALE_IP}" ]] && echo "远程地址：http://${TAILSCALE_IP}:${LISTEN_PORT}"
echo "如确需访问整个家庭子网，请先检查现有 Tailscale 路由，再由管理员手动合并 ${LAN_CIDR}。"
