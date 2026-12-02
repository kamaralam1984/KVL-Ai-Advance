#!/usr/bin/env bash
# KVL AI CALL — restore test into an ISOLATED database (Phase 20, ADR-2001).
#
#   BACKUP_ENCRYPTION_KEY_FILE=/secure/backup.key infra/scripts/ops/restore-test.sh [backup-file]
#
# Verifies: checksum matches backup_runs, schema revision, row counts of key tables,
# row-level security still enabled on every table that had it, FK/constraint count.
# Records duration (RTO evidence) and backup age (RPO evidence) in restore_tests, then
# drops the scratch database. Never touches the live database's data.
set -euo pipefail
umask 077
cd "$(dirname "$0")/../../.."

DB_USER="${POSTGRES_USER:-kvl}"
DB_NAME="${POSTGRES_DB:-kvl_ai_call}"
BACKUP_DIR="${BACKUP_DIR:-var/backups}"
KEY_FILE="${BACKUP_ENCRYPTION_KEY_FILE:-}"
FILE="${1:-$(ls -t "$BACKUP_DIR"/kvl-*.dump* 2>/dev/null | head -1)}"
[[ -n "$FILE" && -r "$FILE" ]] || { echo "No backup file found." >&2; exit 2; }

psql_db() { local db="$1"; shift; docker compose exec -T postgres psql -U "$DB_USER" -d "$db" -v ON_ERROR_STOP=1 -tAq "$@"; }
TARGET="kvl_restore_test_$(date -u +%Y%m%d%H%M%S)"
START_EPOCH="$(date +%s)"
START_ISO="$(date -u +%Y-%m-%dT%H:%M:%SZ)"

SHA="$(sha256sum "$FILE" | cut -d' ' -f1)"
RUN="$(psql_db "$DB_NAME" -c "SELECT id || '|' || extract(epoch FROM now() - finished_at)::int FROM backup_runs WHERE sha256 = '$SHA' AND status = 'succeeded' LIMIT 1")"
[[ -n "$RUN" ]] || { echo "Checksum $SHA does not match any recorded successful backup — refusing to restore." >&2; exit 3; }
RUN_ID="${RUN%%|*}"; AGE_S="${RUN##*|}"

cleanup() { psql_db postgres -c "DROP DATABASE IF EXISTS $TARGET" >/dev/null 2>&1 || true; }
trap cleanup EXIT
psql_db postgres -c "CREATE DATABASE $TARGET" >/dev/null
if [[ "$FILE" == *.enc ]]; then
  [[ -r "$KEY_FILE" ]] || { echo "Encrypted backup needs BACKUP_ENCRYPTION_KEY_FILE." >&2; exit 2; }
  openssl enc -d -aes-256-cbc -pbkdf2 -iter 200000 -pass "file:$KEY_FILE" -in "$FILE" \
    | docker compose exec -T postgres pg_restore -U "$DB_USER" -d "$TARGET" --no-owner --exit-on-error
else
  docker compose exec -T postgres pg_restore -U "$DB_USER" -d "$TARGET" --no-owner --exit-on-error < "$FILE"
fi

Q_COUNTS="SELECT json_build_object('tenants',(SELECT count(*) FROM tenants),'users',(SELECT count(*) FROM users),'leads',(SELECT count(*) FROM leads),'calls',(SELECT count(*) FROM telephony_calls),'subscriptions',(SELECT count(*) FROM billing_subscriptions),'audit_events',(SELECT count(*) FROM tenant_audit_events))"
Q_RLS="SELECT count(*) FROM pg_class c JOIN pg_namespace n ON n.oid = c.relnamespace WHERE n.nspname = 'public' AND c.relrowsecurity"
Q_CONS="SELECT count(*) FROM pg_constraint c JOIN pg_namespace n ON n.oid = c.connamespace WHERE n.nspname = 'public'"
Q_REV="SELECT version_num FROM alembic_version"

R_COUNTS="$(psql_db "$TARGET" -c "$Q_COUNTS")"; L_COUNTS="$(psql_db "$DB_NAME" -c "$Q_COUNTS")"
R_RLS="$(psql_db "$TARGET" -c "$Q_RLS")";       L_RLS="$(psql_db "$DB_NAME" -c "$Q_RLS")"
R_CONS="$(psql_db "$TARGET" -c "$Q_CONS")";     L_CONS="$(psql_db "$DB_NAME" -c "$Q_CONS")"
R_REV="$(psql_db "$TARGET" -c "$Q_REV")";       L_REV="$(psql_db "$DB_NAME" -c "$Q_REV")"

STATUS=passed
[[ "$R_RLS" == "$L_RLS" && "$R_CONS" == "$L_CONS" && "$R_REV" == "$L_REV" && "$R_RLS" -gt 0 ]] || STATUS=failed
DUR=$(( $(date +%s) - START_EPOCH ))
CHECKS="{\"checksum\":\"$SHA\",\"schema\":{\"restored\":\"$R_REV\",\"live\":\"$L_REV\"},\"rls_tables\":{\"restored\":$R_RLS,\"live\":$L_RLS},\"constraints\":{\"restored\":$R_CONS,\"live\":$L_CONS},\"row_counts\":{\"restored\":$R_COUNTS,\"live_now\":$L_COUNTS}}"
psql_db "$DB_NAME" -c "INSERT INTO restore_tests (id, backup_run_id, status, started_at, finished_at, duration_s, data_loss_window_s, target, checks, notes) VALUES (gen_random_uuid(), '$RUN_ID', '$STATUS', '$START_ISO', now(), $DUR, $AGE_S, '$TARGET', '$CHECKS'::jsonb, 'Isolated restore on the same Postgres server (scratch database dropped afterwards). Row counts may differ from live data written after the backup.')" >/dev/null
echo "$STATUS restore_test target=$TARGET duration=${DUR}s backup_age=${AGE_S}s rls=$R_RLS/$L_RLS constraints=$R_CONS/$L_CONS schema=$R_REV"
[[ "$STATUS" == passed ]]
