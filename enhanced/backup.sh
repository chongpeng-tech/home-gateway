#!/usr/bin/env bash
set -euo pipefail

if [[ ${EUID} -ne 0 ]]; then
  echo "请使用 sudo 运行备份。" >&2
  exit 1
fi

OUTPUT="${1:-${PWD}/home-gateway-v2raya-$(date +%Y%m%d-%H%M%S).tar.gz}"
FILES=()
for path in \
  etc/v2raya \
  etc/default/v2raya \
  etc/default/home-gateway-v2raya \
  etc/systemd/system/v2raya.service.d \
  etc/sysctl.d/90-home-gateway-v2raya.conf; do
  [[ -e "/${path}" ]] && FILES+=("${path}")
done
if ((${#FILES[@]} == 0)); then
  echo "没有找到可备份的 v2rayA 配置。" >&2
  exit 1
fi

WAS_ACTIVE=0
if systemctl is-active --quiet v2raya.service; then
  WAS_ACTIVE=1
  systemctl stop v2raya.service
fi
restart_service() {
  if ((WAS_ACTIVE == 1)); then
    systemctl start v2raya.service || true
  fi
}
trap restart_service EXIT

tar -C / -czf "${OUTPUT}" "${FILES[@]}"
chmod 0600 "${OUTPUT}"
restart_service
trap - EXIT
echo "备份完成：${OUTPUT}"
