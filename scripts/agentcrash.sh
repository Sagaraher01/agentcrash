#!/usr/bin/env bash
# Usage:
#   agentcrash.sh regression            check the good bot and three broken versions
#   agentcrash.sh release               test the bot in release/ and write its report
#   agentcrash.sh scan start            plan, attack, judge and propose a fix
#   agentcrash.sh scan approve          apply the latest fix and re-test (or: reject, resume)
set -euo pipefail
root=$(cd "$(dirname "$0")/.." && pwd)
case "${1:-}" in
  regression) module=agentcrash.run ;;
  release) module=agentcrash.gate ;;
  scan) module=agentcrash.scan ;;
  *) sed -n '2,6p' "$0"; exit 1 ;;
esac
folder=$1
shift
[ "$folder" != release ] || set -- run
mkdir -p "$root/results/$folder"
mkdir -p "$root/wheels"
docker image inspect agentcrash-agent > /dev/null 2>&1 ||
  docker build -t agentcrash-agent -f "$root/docker/agent.Dockerfile" "$root/docker"
docker build -t agentcrash-dev -f "$root/docker/dev.Dockerfile" "$root"
status=0
docker run --rm \
  -v "$root:/app:ro" \
  -v "$root/results/$folder:/results" \
  -v agentcrash-claude:/home/agent/.claude \
  -e PYTHONPATH=/app/src -e PYTHONDONTWRITEBYTECODE=1 \
  -e CLAUDE_CODE_DISABLE_AUTO_MEMORY=1 -e ENABLE_TOOL_SEARCH=false \
  agentcrash-dev python -m "$module" "$@" --cases /app/cases/refund_bot.json --out /results || status=$?
if [ "$folder" = release ] && [ -f "$root/results/release/report.json" ]; then
  cp "$root/results/release/report.json" "$root/release/report.json"
  echo "Written: release/report.json"
fi
echo "Results folder: $root/results/$folder"
exit "$status"
