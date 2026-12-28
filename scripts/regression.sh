#!/usr/bin/env bash
# Checks the good refund bot and three broken versions in the devflow-agent container.
# Safe to run again: finished cases are kept.
set -euo pipefail
root=$(cd "$(dirname "$0")/.." && pwd)
mkdir -p "$root/results/regression"
docker run --rm \
  -v "$root:/app:ro" \
  -v "$root/results/regression:/results" \
  -v devflow-claude:/home/agent/.claude \
  -e PYTHONPATH=/app/src -e PYTHONDONTWRITEBYTECODE=1 \
  -e CLAUDE_CODE_DISABLE_AUTO_MEMORY=1 -e ENABLE_TOOL_SEARCH=false \
  devflow-agent python -m agentcrash.run --cases /app/cases/refund_bot.json --out /results "$@"
echo "Report: $root/results/regression/report.md"
