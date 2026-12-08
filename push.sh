#!/bin/bash
# 一鍵推送到 GitHub
# 用法: ./push.sh <你的 GitHub Token>
# Token 產生: GitHub → Settings → Developer settings → Personal access tokens → Tokens (classic) → Generate new token → 勾 repo

set -e
TOKEN="$1"
REPO="cah25/tos-tool"
BRANCH="main"

if [ -z "$TOKEN" ]; then
  echo "用法: ./push.sh <你的 GitHub Token>"
  echo ""
  echo "Token 取得方式:"
  echo "  GitHub → Settings → Developer settings → Personal access tokens"
  echo "  → Tokens (classic) → Generate new token → 勾選 repo"
  exit 1
fi

cd "$(dirname "$0")"

echo "推送 $REPO ($BRANCH) ..."
git push "https://cah25:${TOKEN}@github.com/${REPO}.git" "$BRANCH" 2>&1 | grep -v "^remote:.*${TOKEN}" || true

echo ""
echo "完成。打開 https://github.com/${REPO}/actions 看執行結果"
