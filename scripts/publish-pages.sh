#!/usr/bin/env bash
# 一键构建官网静态产物并发布至公开开源仓 liangrong-nexus 的 gh-pages 分支
# 依赖：Node.js >= 20、Git、GitHub CLI (gh，已登录 yuxuan6426 或目标发布账号)
# 用法（Git Bash）：./scripts/publish-pages.sh [TARGET_REPO_URL] [TARGET_BRANCH]

set -euo pipefail

SCRIPT_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
ROOT_DIR="$(cd "$SCRIPT_DIR/.." && pwd)"
WEBSITE_DIR="$ROOT_DIR/website"
TARGET_REPO="${1:-https://github.com/yuxuan6426/liangrong-nexus.git}"
TARGET_BRANCH="${2:-gh-pages}"
STAGE_DIR="$(mktemp -d)"

cleanup() {
  rm -rf "$STAGE_DIR"
}
trap cleanup EXIT

echo "[1/3] 安装官网依赖并执行生产构建..."
cd "$WEBSITE_DIR"
npm.cmd ci --no-audit --no-fund 2>/dev/null || npm.cmd install --no-audit --no-fund
npm.cmd run build

echo "[2/3] 装配静态站点产物..."
cp -r "$WEBSITE_DIR/dist/"* "$STAGE_DIR/"
touch "$STAGE_DIR/.nojekyll"

echo "[3/3] 推送至目标公开仓 ${TARGET_BRANCH} 分支: $TARGET_REPO"
cd "$STAGE_DIR"
git init -b "$TARGET_BRANCH"
git add -A
git commit -m "chore(pages): 发布量融智枢 v2.3.0 官网静态产物"
git remote add origin "$TARGET_REPO"
git push -u origin "$TARGET_BRANCH" --force

echo "发布完成。请在目标仓库确认 GitHub Pages 源已指向 ${TARGET_BRANCH} 分支根目录 (/)。"
