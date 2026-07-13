#!/usr/bin/env bash
set -euo pipefail

cat >&2 <<'EOF'
旧版 v2rayA 增强安装器已停用。

原因：它依赖的上游 APT 签名密钥和 vendored 前端依赖已经不满足本项目当前的安全发布标准，且首次管理员初始化存在可被抢注的暴露窗口。继续以 root 自动安装会给家庭网关带来不必要的供应链风险。

请改用当前受支持的主版本：
  sudo bash install.sh --with-integrations

历史源码仍保留在 enhanced/ 与 upstream/，仅用于许可证和差异审计，不应部署到生产网络。
EOF

exit 2
