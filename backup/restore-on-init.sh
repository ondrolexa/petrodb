#!/bin/sh
set -eu

# Runs via the official postgres image's /docker-entrypoint-initdb.d/
# mechanism - only executed once, when the data directory is being
# initialized for the first time. Never runs against an already-existing
# database, so this can't clobber live data on a normal restart.
#
# Environment:
#   RESTORE_ON_INIT  true (default) / false - set false to start empty.
#   RESTORE_DUMP     optional explicit dump (absolute path, or relative to
#                    /dumps). Default: newest petrodb_*.dump across all tiers.

DUMPS_DIR="/dumps"
MARKER="${PGDATA:-/var/lib/postgresql/data}/RESTORE_FAILED"

log() {
    echo "restore-on-init: $*"
}

case "$(echo "${RESTORE_ON_INIT:-true}" | tr '[:upper:]' '[:lower:]')" in
    false|0|no|off)
        log "RESTORE_ON_INIT=${RESTORE_ON_INIT} - skipping restore, starting with an empty database."
        exit 0
        ;;
esac

fail() {
    log "ERROR: $*"
    {
        echo "Restore failed at $(date -Iseconds)"
        echo "Dump: ${DUMP:-<none>}"
        echo "Reason: $*"
    } > "$MARKER" 2>/dev/null || true
    cat >&2 <<EOF
restore-on-init: ============================================================
restore-on-init: Database restore FAILED. The data directory has been marked
restore-on-init: with RESTORE_FAILED, so the petrodb healthcheck will stay
restore-on-init: unhealthy and petroapi / petrodb-backup will not start
restore-on-init: (protecting your existing dumps from being overwritten).
restore-on-init:
restore-on-init: To recover:
restore-on-init:   1. Fix the cause (see errors above), or set RESTORE_DUMP
restore-on-init:      to a different dump file.
restore-on-init:   2. docker compose down
restore-on-init:   3. Empty the data directory: rm -rf ./postgres-data/*
restore-on-init:   4. docker compose up -d
restore-on-init: ============================================================
EOF
    exit 1
}

if [ -n "${RESTORE_DUMP:-}" ]; then
    case "$RESTORE_DUMP" in
        /*) DUMP="$RESTORE_DUMP" ;;
        *)  DUMP="$DUMPS_DIR/$RESTORE_DUMP" ;;
    esac
    [ -f "$DUMP" ] || fail "RESTORE_DUMP file not found: $DUMP"
else
    # Newest dump across all retention tiers, ordered by the timestamp in the
    # filename (petrodb_YYYYmmdd_HHMMSS.dump). In-progress ".petrodb_*.tmp"
    # files don't match the pattern.
    DUMP=$(
        for dir in recent last_week last_month last_year; do
            for f in "$DUMPS_DIR/$dir"/petrodb_*.dump; do
                [ -f "$f" ] && echo "$(basename "$f") $f"
            done
        done | sort | tail -n1 | cut -d' ' -f2-
    )

    if [ -z "$DUMP" ]; then
        log "no backup found under $DUMPS_DIR/{recent,last_week,last_month,last_year} - starting with an empty database."
        exit 0
    fi
fi

log "restoring database '$POSTGRES_DB' from backup: $DUMP"
# Single transaction + exit-on-error: any failure rolls everything back, so
# we never end up with a half-restored database.
if ! pg_restore -U "$POSTGRES_USER" -d "$POSTGRES_DB" \
        --no-owner --no-privileges \
        --single-transaction --exit-on-error \
        "$DUMP"; then
    fail "pg_restore exited with an error"
fi
log "restore complete."
