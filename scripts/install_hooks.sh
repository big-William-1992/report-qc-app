#!/usr/bin/env bash
# 启用仓库内版本化的 git 钩子（.githooks/）。
#   ./scripts/install_hooks.sh     # 启用
#   git config --unset core.hooksPath   # 关闭
set -euo pipefail
cd "$(dirname "$0")/.."

chmod +x .githooks/* 2>/dev/null || true
git config core.hooksPath .githooks
echo "已启用 .githooks（pre-push：ruff + 静默吞异常基线 + bundle 同步）"
echo "关闭：git config --unset core.hooksPath"
