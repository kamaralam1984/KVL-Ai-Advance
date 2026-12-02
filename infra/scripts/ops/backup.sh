#!/usr/bin/env bash
# KVL AI CALL — encrypted PostgreSQL backup (Phase 20, ADR-2001; docs/operations/backup-dr.md).
#
#   BACKUP_ENCRYPTION_KEY_FILE=/secure/backup.key infra/scripts/ops/backup.sh
#
# * pg_dump (custom format) from the compose `postgres` service, streamed — never via a shell arg.
# * Encrypted with AES-256-CBC + PBKDF2 (200k iterations) using a key FILE (not an env value,
#   so it never appears in `ps`). Integrity: SHA-256 recorded in backup_runs.
# * Files are created with umask 077. Copy the .enc file off-host (separate credentials).
# * --allow-unencrypted is for local development only and is recorded as such.
set -euo pipefail
umask 077
cd "$(dirname "$0")/../../.."

DB_USER="${POSTGRES_USER:-kvl}"
DB_NAME="${POSTGRES_DB:-kvl_ai_call}"
BACKUP_DIR="${BACKUP_DIR:-var/backups}"
KEY_FILE="${BACKUP_ENCRYPTION_KEY_FILE:-}"
ALLOW_PLAIN=0
[[ "${1:-}" == "--allow-unencrypted" ]] && ALLOW_PLAIN=1

if [[ -z "$KEY_FILE" && $ALLOW_PLAIN -eq 0 ]]; then
  echo "BACKUP_ENCRYPTION_KEY_FILE is required (or pass --allow-unencrypted for local dev)." >&2
  exit 2
fi
if [[ -n "$KEY_FILE" && ! -r "$KEY_FILE" ]]; then
  echo "Key file not readable: $KEY_FILE" >&2
  exit 2
fi

psql_owner() { docker compose exec -T postgres psql -U "$DB_USER" -d "$DB_NAME" -v ON_ERROR_STOP=1 -tAq "$@"; }

mkdir -p "$BACKUP_DIR"
STAMP="$(date -u +%Y%m%dT%H%M%SZ)"
RUN_ID="$(psql_owner -c "INSERT INTO backup_runs (id, kind, status, started_at, source, encrypted) VALUES (gen_random_uuid(), 'postgres', 'running', now(), 'script', $([[ -n "$KEY_FILE" ]] && echo true || echo false)) RETURNING id")"
RUN_ID="$(echo "$RUN_ID" | head -1 | tr -d '[:space:]')"

fail() {
  local msg="${1:-backup failed}"
  psql_owner -c "UPDATE backup_runs SET status = 'failed', finished_at = now(), error = left('${msg//\'/}', 300) WHERE id = '$RUN_ID'" >/dev/null || true
  echo "FAILED: $msg" >&2
  exit 1
}
trap 'fail "unexpected error on line $LINENO"' ERR

RAW="$BACKUP_DIR/kvl-$STAMP.dump"
if [[ -n "$KEY_FILE" ]]; then
  OUT="$RAW.enc"
  docker compose exec -T postgres pg_dump -U "$DB_USER" -d "$DB_NAME" -Fc --no-owner \
    | openssl enc -aes-256-cbc -pbkdf2 -iter 200000 -salt -pass "file:$KEY_FILE" -out "$OUT"
else
  OUT="$RAW"
  docker compose exec -T postgres pg_dump -U "$DB_USER" -d "$DB_NAME" -Fc --no-owner > "$OUT"
fi
[[ -s "$OUT" ]] || fail "empty backup file"

SHA="$(sha256sum "$OUT" | cut -d' ' -f1)"
SIZE="$(stat -c %s "$OUT")"
psql_owner -c "UPDATE backup_runs SET status = 'succeeded', finished_at = now(), sha256 = '$SHA', size_bytes = $SIZE, location = '$(basename "$OUT")' WHERE id = '$RUN_ID'" >/dev/null
trap - ERR
echo "OK backup_run=$RUN_ID file=$OUT size=$SIZE sha256=$SHA"
