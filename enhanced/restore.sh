#!/usr/bin/env bash
set -euo pipefail

cat >&2 <<'EOF'
旧版 v2rayA 恢复工具已停用。

它对应的增强安装路径已经归档，不再满足当前的路径隔离、完整事务回滚和供应链标准。为避免以 root 向系统目录解包旧备份，本工具不会执行任何恢复操作。

请使用当前受支持的主版本：
  sudo bash install.sh --with-integrations

如确需提取历史备份，请先复制到隔离虚拟机，以普通用户逐文件检查，不要直接解压到 /。
EOF

exit 2
