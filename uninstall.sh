#!/usr/bin/env bash
set -euo pipefail
umask 077
PATH=/usr/sbin:/usr/bin:/sbin:/bin
export PATH

SOURCE_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")" >/dev/null 2>&1 && pwd -P)"

usage() {
  cat <<'EOF'
栖流 Home Gateway 卸载器

用法：
  sudo bash uninstall.sh
  sudo bash uninstall.sh --purge

说明：
  默认移除栖流 Home Gateway 服务、规则和程序，保留登录及代理配置，方便重装。
  --purge 还会删除 /etc/home-gateway.env、/var/lib/home-gateway 和环境备份。
  不会卸载 sing-box、ShellCrash、Tailscale 或 AdGuard Home，避免误伤已有网络环境。

环境变量：
  HG_YES=1    跳过确认提示
EOF
}

MODE="${1:-}"
case "${MODE}" in
  "") ;;
  --purge) ;;
  -h|--help)
    usage
    exit 0
    ;;
  *)
    usage >&2
    exit 2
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

if [[ "${MODE}" == "--purge" ]]; then
  echo "这会移除栖流 Home Gateway，并永久删除栖流自身保存的登录和面板配置。"
else
  echo "这会移除栖流 Home Gateway 服务并撤销网络规则，但保留配置以便重装。"
fi
echo "sing-box、ShellCrash、Tailscale 和 AdGuard Home 不会被卸载。"
if [[ "${HG_YES:-0}" != "1" && -t 0 ]]; then
  read -r -p "确认继续？[y/N] " answer
  case "${answer}" in
    y|Y|yes|YES|Yes|是) ;;
    *) echo "已取消。"; exit 0 ;;
  esac
fi

exec bash "${SOURCE_DIR}/scripts/uninstall.sh" "${MODE}"
