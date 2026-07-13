#!/usr/bin/env bash
set -euo pipefail
umask 077
PATH=/usr/sbin:/usr/bin:/sbin:/bin
LC_ALL=C
export PATH LC_ALL

# Friendly entry point for GitHub users.
#
# Local package:
#   sudo bash install.sh
#   sudo bash install.sh --with-integrations
#
# Do not pipe a mutable branch directly into sudo.  Download a versioned
# Release archive plus its .sha256 file, verify it, then run this local file.
#
die() {
  echo "错误：$*" >&2
  exit 1
}

usage() {
  cat <<'EOF'
栖流 Home Gateway 一键安装器

用法：
  sudo bash install.sh
  sudo bash install.sh --with-integrations

选项：
  --core-only           只安装 8088 管理台和 sing-box 智能分流
  --with-integrations   额外安装/修复 Tailscale、AdGuard Home、设备流量统计
  -y, --yes             不询问确认；默认只安装核心功能
常用环境变量：
  HG_ADMIN_PASSWORD     指定初始管理密码；不填则自动生成
  HG_LISTEN_PORT        管理台端口，默认 8088
  HG_MAX_WORKERS        Web 工作线程，J4125 推荐 12

说明：
  脚本不会提供代理节点或订阅。请只使用你合法取得且有权使用的网络服务。
EOF
}

find_local_source() {
  local script_path="${BASH_SOURCE[0]:-}"
  local dir
  # Require the complete, locally verified Release package.  A lone script
  # from stdin or another directory is intentionally insufficient.
  [[ -n "${script_path}" && -f "${script_path}" ]] || return 1
  if ! dir="$(cd "$(dirname "${script_path}")" >/dev/null 2>&1 && pwd -P)"; then
    dir=""
  fi
  if [[ -n "${dir}" && -f "${dir}/scripts/install.sh" && ! -L "${dir}/scripts/install.sh" ]]; then
    printf '%s\n' "${dir}"
    return 0
  fi
  return 1
}

SOURCE_DIR="$(find_local_source || true)"
if [[ -z "${SOURCE_DIR}" ]]; then
  die "请先下载同版本 Release 包与 .sha256，校验并解压完整目录后再运行 install.sh。"
fi

WITH_INTEGRATIONS="${HG_INSTALL_INTEGRATIONS:-0}"
ASSUME_YES="${HG_YES:-${HG_NONINTERACTIVE:-0}}"

while [[ $# -gt 0 ]]; do
  case "$1" in
    --core-only)
      WITH_INTEGRATIONS=0
      ;;
    --with-integrations|--full)
      WITH_INTEGRATIONS=1
      ;;
    -y|--yes)
      ASSUME_YES=1
      ;;
    -h|--help)
      usage
      exit 0
      ;;
    *)
      die "未知选项：$1。运行 sudo bash install.sh --help 查看帮助。"
      ;;
  esac
  shift
done

if [[ ${EUID} -ne 0 ]]; then
  die "请使用 sudo 运行：sudo bash install.sh"
fi

echo "== 栖流 Home Gateway 安装器 =="
echo "安装源：${SOURCE_DIR}"
echo

bash "${SOURCE_DIR}/scripts/install.sh"

if [[ "${WITH_INTEGRATIONS}" != "1" && "${ASSUME_YES}" != "1" && -t 0 ]]; then
  echo
  echo "可选增强包：Tailscale 远程回家、AdGuard Home、设备在线与流量统计。"
  read -r -p "现在一起安装增强包吗？[y/N] " answer
  case "${answer}" in
    y|Y|yes|YES|Yes|是)
      WITH_INTEGRATIONS=1
      ;;
  esac
fi

if [[ "${WITH_INTEGRATIONS}" == "1" ]]; then
  echo
  echo "== 安装家庭网络增强包 =="
  bash "${SOURCE_DIR}/scripts/install-integrations.sh"
else
  echo
  echo "已跳过增强包。以后需要时可运行："
  echo "  cd ${SOURCE_DIR} && sudo bash install.sh --with-integrations"
fi

echo
echo "全部完成。下一步：在 iPad 浏览器打开上方显示的 8088 管理地址。"
