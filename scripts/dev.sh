#!/usr/bin/env bash
# Usage:
#   dev.sh up            build and start everything, then open http://localhost:8000/docs
#   dev.sh user <name>   add a user (asks for a password)
#   dev.sh logs          show what the worker is doing
#   dev.sh down          stop everything, keep the data
set -euo pipefail
cd "$(dirname "$0")/.."

random() { python3 -c 'import secrets; print(secrets.token_hex(32))'; }

case "${1:-}" in
  up)
    if [ ! -f .env ]; then
      (umask 077; printf 'POSTGRES_PASSWORD=%s\nAGENTCRASH_JWT_SECRET=%s\n' \
        "$(random)" "$(random)" > .env)
      echo "Created .env with new random secrets"
    fi
    docker build -t agentcrash-dev -f docker/dev.Dockerfile .
    docker compose up -d
    echo "API: http://localhost:8000/docs"
    ;;
  user) docker compose run --rm --no-deps api python -m agentcrash.server.admin user "${2:?name}" ;;
  logs) docker compose logs -f --tail 50 worker ;;
  down) docker compose down ;;
  *) sed -n '2,6p' "$0"; exit 1 ;;
esac
