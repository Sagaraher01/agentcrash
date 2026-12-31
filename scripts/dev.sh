#!/usr/bin/env bash
# Usage:
#   dev.sh up            build and start everything, then open http://localhost:8000
#   dev.sh login         sign in to Claude Code, which stands in for Bedrock (once)
#   dev.sh update        load changed code and update the database
#   dev.sh user <name>   add a reviewer (asks for a password)
#   dev.sh member <name> add a member, who can test but not approve
#   dev.sh logs          show what the worker is doing
#   dev.sh bot <name>    run examples/<name>.py as a bot at http://my-bot:9000
#   dev.sh down          stop everything, keep the data
set -euo pipefail
cd "$(dirname "$0")/.."

random() { python3 -c 'import secrets; print(secrets.token_hex(32))'; }

agent_image() {
  docker image inspect agentcrash-agent > /dev/null 2>&1 ||
    docker build -t agentcrash-agent -f docker/agent.Dockerfile docker
}

case "${1:-}" in
  login)
    agent_image
    docker run --rm -it -v agentcrash-claude:/home/agent/.claude agentcrash-agent claude
    ;;
  up)
    if [ ! -f .env ]; then
      (umask 077; printf 'POSTGRES_PASSWORD=%s\nAGENTCRASH_JWT_SECRET=%s\n' \
        "$(random)" "$(random)" > .env)
      echo "Created .env with new random secrets"
    fi
    mkdir -p wheels
    docker volume create agentcrash-claude > /dev/null
    agent_image
    docker build -t agentcrash-dev -f docker/dev.Dockerfile .
    docker compose up -d
    docker compose restart api worker  # Load changed code.
    echo "Open http://localhost:8000"
    ;;
  update)
    docker compose run --rm setup
    docker compose restart api worker
    echo "Open http://localhost:8000"
    ;;
  user) docker compose run --rm --no-deps api python -m agentcrash.server.admin user "${2:?name}" ;;
  member) docker compose run --rm --no-deps api python -m agentcrash.server.admin user "${2:?name}" --role member ;;
  logs) docker compose logs -f --tail 50 worker ;;
  bot)
    docker run --rm -it --name my-bot --network agentcrash_default -v "$PWD/examples:/bot:ro" \
      -w /bot agentcrash-dev uvicorn "${2:?name of a file in examples, without .py}:app" \
      --host 0.0.0.0 --port 9000
    ;;
  down) docker compose down ;;
  *) sed -n '2,10p' "$0"; exit 1 ;;
esac
