#!/usr/bin/env bash
# Safely reset the LOCAL development database: drops the compose volume and re-runs migrations.
# Refuses to run unless APP_ENV is development (or unset).
set -euo pipefail
if [[ "${APP_ENV:-development}" != "development" ]]; then
  echo "Refusing: APP_ENV=${APP_ENV} (only 'development' may be reset)." >&2
  exit 1
fi
cd "$(dirname "$0")/../.."
read -r -p "This deletes ALL local KVL AI CALL database data (volume kvl_pgdata). Type 'reset' to continue: " ans
[[ "$ans" == "reset" ]] || { echo "Aborted."; exit 1; }
docker compose stop postgres api migrate || true
docker compose rm -f postgres migrate || true
docker volume rm kvl-ai-call_kvl_pgdata || true
docker compose up -d postgres
docker compose run --rm migrate
echo "Local database reset and migrated."
