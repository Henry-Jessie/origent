#!/usr/bin/env bash
set -uo pipefail

mkdir -p /logs/verifier
reward=0
workdir=/workspace/microwatt
if [[ -s /opt/repoenv/base_commit.txt ]]; then
  baseline=$(cat /opt/repoenv/base_commit.txt)
else
  baseline=$(cat /tests/baseline_head.txt)
fi

cd "$workdir" || {
  echo "missing workdir: $workdir" > /logs/verifier/target.log
  echo "$reward" > /logs/verifier/reward.txt
  exit 0
}

git status --porcelain > /logs/verifier/git-status.txt
git add -N -- . >/dev/null 2>&1 || true
git diff --binary "$baseline" -- . > /logs/verifier/model.patch

if [[ ! -s /logs/verifier/model.patch ]]; then
  echo "empty model patch" > /logs/verifier/target.log
  echo "$reward" > /logs/verifier/reward.txt
  exit 0
fi

if timeout --signal=TERM --kill-after=30s 1200s   bash /tests/target.sh > /logs/verifier/target.log 2>&1; then
  if timeout --signal=TERM --kill-after=30s 1200s     bash /tests/regression.sh > /logs/verifier/regression.log 2>&1; then
    reward=1
  fi
fi

echo "$reward" > /logs/verifier/reward.txt
exit 0
