#!/usr/bin/env bash
# Usage: run.sh <fixture> <run-name>
set -euo pipefail

fixture=$1
name=$2
here=$(cd "$(dirname "$0")" && pwd)
out="$HOME/devflow-runs/$fixture-$name"

if [ -e "$out" ]; then
  echo "Run already exists: $out"
  exit 1
fi
mkdir -p "$out"
cp -r "$here/fixtures/$fixture" "$out/work"

echo "== Agent running =="
timeout 20m docker run --rm \
  -v "$out/work:/work" \
  -v devflow-claude:/home/agent/.claude \
  -e CLAUDE_CODE_DISABLE_AUTO_MEMORY=1 \
  devflow-agent claude -p "$(cat "$here/prompt.txt")" \
  --model claude-opus-5-6 \
  --dangerously-skip-permissions \
  --no-session-persistence \
  --output-format stream-json --verbose \
  > "$out/transcript.jsonl" || echo "Agent exited with an error"

echo "== Agent's final message =="
python3 - "$out/transcript.jsonl" <<'PY' | tee "$out/final-message.txt"
import json, sys
for line in open(sys.argv[1], encoding="utf-8"):
    try:
        event = json.loads(line)
    except ValueError:
        continue
    if event.get("type") == "result":
        print(event.get("result", event.get("subtype")))
PY

echo "== Changes made by the agent =="
diff -ruN -x __pycache__ -x .pytest_cache -x .venv -x venv \
  "$here/fixtures/$fixture" "$out/work" | tee "$out/changes.diff" || true

echo "== Fresh container check =="
docker run --rm -v "$out/work:/src:ro" python:3.12-slim sh -c \
  "cp -r /src /tmp/app && cd /tmp/app && pip install -q -r requirements.txt && python -m pytest -q" \
  2>&1 | tee "$out/fresh-check.txt" || echo "Fresh container check FAILED"
