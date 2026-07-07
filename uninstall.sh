#!/usr/bin/env bash
set -euo pipefail

SOURCE_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")" >/dev/null 2>&1 && pwd -P)"

usage() {
  cat <<'EOF'
栖流 Home Gateway 卸载器

用法：
  sudo bash uninstall.sh

说明：
  只移除栖流 Home Gateway 管理服务、systemd 单元和 /opt/home-gateway。
  不会卸载 sing-box、ShellCrash、Tailscale 或 AdGuard Home，避免误伤已有网络环境。

环境变量：
  HG_YES=1    跳过确认提示
EOF
}

case "${1:-}" in
  -h|--help)
    usage
    exit 0
    ;;
esac

if [[ ${EUID} -ne 0 ]]; then
  echo "请使用 sudo 运行：sudo bash uninstall.sh" >&2
  exit 1
fi

if [[ ! -f "${SOURCE_DIR}/scripts/uninstall.sh" ]]; then
  echo "错误：没有找到 scripts/uninstall.sh；请在完整发布包或源码目录中运行。" >&2
  exit 1
fi

echo "这会移除栖流 Home Gateway 管理服务，但不会卸载 sing-box、ShellCrash、Tailscale 或 AdGuard Home。"
if [[ "${HG_YES:-0}" != "1" && -t 0 ]]; then
  read -r -p "确认继续？[y/N] " answer
  case "${answer}" in
    y|Y|yes|YES|Yes|是) ;;
    *) echo "已取消。"; exit 0 ;;
  esac
fi

exec bash "${SOURCE_DIR}/scripts/uninstall.sh"
