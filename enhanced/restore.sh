#!/usr/bin/env bash
set -euo pipefail

if [[ ${EUID} -ne 0 ]]; then
  echo "请使用 sudo 运行恢复。" >&2
  exit 1
fi
if [[ $# -ne 1 || ! -r "$1" ]]; then
  echo "用法：sudo home-gateway-restore /path/to/backup.tar.gz" >&2
  exit 1
fi

ARCHIVE="$(readlink -f "$1")"
while IFS= read -r entry; do
  case "${entry}" in
    etc/v2raya/*|etc/default/v2raya|etc/default/home-gateway-v2raya|etc/systemd/system/v2raya.service.d/*|etc/sysctl.d/90-home-gateway-v2raya.conf) ;;
    *)
      echo "拒绝恢复：压缩包含有非预期路径 ${entry}" >&2
      exit 1
      ;;
  esac
  if [[ "${entry}" == /* || "${entry}" == *../* ]]; then
    echo "拒绝恢复：压缩包路径不安全 ${entry}" >&2
    exit 1
  fi
done < <(tar -tzf "${ARCHIVE}" | sed '/\/$/d')

SAFETY_BACKUP="/root/v2raya-before-restore-$(date +%Y%m%d-%H%M%S).tar.gz"
if [[ -d /etc/v2raya ]]; then
  tar -C / -czf "${SAFETY_BACKUP}" etc/v2raya
  chmod 0600 "${SAFETY_BACKUP}"
fi

systemctl stop v2raya.service || true
tar -C / -xzf "${ARCHIVE}" --no-same-owner
systemctl daemon-reload
sysctl --system >/dev/null
systemctl enable --now v2raya.service
echo "恢复完成。恢复前配置备份：${SAFETY_BACKUP}"
