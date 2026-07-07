#!/usr/bin/env bash
set -euo pipefail

# Friendly entry point for GitHub users.
#
# Local package:
#   sudo bash install.sh
#   sudo bash install.sh --with-integrations
#
# Raw GitHub bootstrap:
#   curl -fsSL https://raw.githubusercontent.com/chongpeng-tech/home-gateway/main/install.sh | sudo bash
#
# If you publish under another repository name, either edit DEFAULT_GITHUB_REPO
# below before release, or run with HG_GITHUB_REPO=owner/repo.

DEFAULT_GITHUB_REPO="chongpeng-tech/home-gateway"
DEFAULT_GITHUB_REF="main"

ORIGINAL_ARGS=("$@")
BOOTSTRAP_REPO="${HG_GITHUB_REPO:-${DEFAULT_GITHUB_REPO}}"
BOOTSTRAP_REF="${HG_GITHUB_REF:-${DEFAULT_GITHUB_REF}}"
BOOTSTRAP_URL="${HG_RELEASE_URL:-}"

for ((i = 0; i < ${#ORIGINAL_ARGS[@]}; i++)); do
  arg="${ORIGINAL_ARGS[$i]}"
  next_index=$((i + 1))
  case "${arg}" in
    --github-repo|--repo)
      if ((next_index < ${#ORIGINAL_ARGS[@]})); then
        BOOTSTRAP_REPO="${ORIGINAL_ARGS[$next_index]}"
      fi
      ;;
    --github-ref|--ref)
      if ((next_index < ${#ORIGINAL_ARGS[@]})); then
        BOOTSTRAP_REF="${ORIGINAL_ARGS[$next_index]}"
      fi
      ;;
    --release-url)
      if ((next_index < ${#ORIGINAL_ARGS[@]})); then
        BOOTSTRAP_URL="${ORIGINAL_ARGS[$next_index]}"
      fi
      ;;
  esac
done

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
  --repo owner/name     通过 curl | bash 安装时使用的 GitHub 仓库
  --ref main            通过 curl | bash 安装时使用的 Git 分支或标签
  --release-url URL     通过 curl | bash 安装时直接下载指定 tar.gz

常用环境变量：
  HG_ADMIN_PASSWORD     指定初始管理密码；不填则自动生成
  HG_LISTEN_PORT        管理台端口，默认 8088
  HG_MAX_WORKERS        Web 工作线程，J4125 推荐 12

说明：
  脚本不会提供代理节点或订阅。请只使用你合法取得且有权使用的网络服务。
EOF
}

find_local_source() {
  local script_path="${BASH_SOURCE[0]:-$0}"
  local dir
  dir="$(cd "$(dirname "${script_path}")" >/dev/null 2>&1 && pwd -P || true)"
  if [[ -n "${dir}" && -f "${dir}/scripts/install.sh" ]]; then
    printf '%s\n' "${dir}"
    return 0
  fi
  return 1
}

bootstrap_from_github() {
  command -v curl >/dev/null 2>&1 || die "curl 未安装，无法从 GitHub 下载发布包。"
  command -v tar >/dev/null 2>&1 || die "tar 未安装，无法解压发布包。"

  local url="${BOOTSTRAP_URL}"
  if [[ -z "${url}" ]]; then
    [[ "${BOOTSTRAP_REPO}" == */* ]] || die "--repo 需要形如 owner/repo。"
    url="https://github.com/${BOOTSTRAP_REPO}/archive/refs/heads/${BOOTSTRAP_REF}.tar.gz"
  fi

  local temp_dir archive candidate source_dir
  temp_dir="$(mktemp -d)"
  archive="${temp_dir}/home-gateway.tar.gz"
  trap 'rm -rf "${temp_dir}"' EXIT

  echo "正在从 GitHub 下载栖流 Home Gateway：${url}"
  curl -fsSL --retry 3 --connect-timeout 15 "${url}" -o "${archive}"
  tar -xzf "${archive}" -C "${temp_dir}"

  source_dir=""
  for candidate in "${temp_dir}"/*; do
    if [[ -f "${candidate}/scripts/install.sh" ]]; then
      source_dir="${candidate}"
      break
    fi
  done
  [[ -n "${source_dir}" ]] || die "下载包里没有找到 scripts/install.sh。"
  exec bash "${source_dir}/install.sh" "${ORIGINAL_ARGS[@]}"
}

SOURCE_DIR="$(find_local_source || true)"
if [[ -z "${SOURCE_DIR}" ]]; then
  bootstrap_from_github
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
    --github-repo|--repo|--github-ref|--ref|--release-url)
      shift
      [[ $# -gt 0 ]] || die "选项缺少参数。"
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
