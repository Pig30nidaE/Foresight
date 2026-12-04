#!/usr/bin/env bash
set -euo pipefail

ROOT_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")/.." && pwd)"
ENV_FILE="${ENV_FILE:-deploy/oracle/.env.oracle}"
COMPOSE_FILE="${COMPOSE_FILE:-docker-compose.oracle.yml}"

cd "$ROOT_DIR"

if ! command -v docker >/dev/null 2>&1; then
  echo "Docker is not installed. Install Docker Engine and the compose plugin first." >&2
  exit 1
fi

if ! docker compose version >/dev/null 2>&1; then
  echo "Docker Compose plugin is not available. Install docker-compose-plugin first." >&2
  exit 1
fi

if [ ! -f "$ENV_FILE" ]; then
  cp deploy/oracle/.env.oracle.template "$ENV_FILE"
  echo "Created $ENV_FILE from template." >&2
  echo "Edit it with real domain, CORS origin, Postgres password, and JWT secret, then rerun." >&2
  exit 1
fi

ORACLE_ENV_FILE="$ENV_FILE" docker compose --env-file "$ENV_FILE" -f "$COMPOSE_FILE" up -d --build
ORACLE_ENV_FILE="$ENV_FILE" docker compose --env-file "$ENV_FILE" -f "$COMPOSE_FILE" ps
