#!/usr/bin/env bash
# 把 jobs/*/result.json 的變更 commit 回 main（衝突時 rebase 重試）
set -u
MSG="${1:-result}"
git config user.name "twinfo-reels-bot"
git config user.email "41898282+github-actions[bot]@users.noreply.github.com"
git add jobs/*/result.json 2>/dev/null || true
if git diff --cached --quiet; then echo "result.json 沒有變更"; exit 0; fi
git commit -q -m "$MSG [skip ci]"
for i in 1 2 3 4 5; do
  if git push -q origin HEAD:main; then echo "已 commit result.json"; exit 0; fi
  sleep $((i*3)); git pull -q --rebase origin main || true
done
echo "::error::result.json 推送失敗"; exit 1
