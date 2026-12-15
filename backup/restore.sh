#!/bin/sh
set -eu

BACKUP_DIR="${BACKUP_DIR:-/dumps}"

if [ -z "${1:-}" ]; then
    echo "Usage: restore.sh <path-to-dump-file>" >&2
    echo "" >&2
    echo "Available backups:" >&2
    find "$BACKUP_DIR" -name 'petrodb_*.dump' | sort >&2
    exit 1
fi

DUMP_FILE="$1"
if [ ! -f "$DUMP_FILE" ]; then
    echo "File not found: $DUMP_FILE" >&2
    exit 1
fi

echo "WARNING: this will DROP everything in database '$DBNAME' on $DBHOST."
echo "Restoring from: $DUMP_FILE"
printf "Type 'yes' to continue: "
read -r confirm
if [ "$confirm" != "yes" ]; then
    echo "Aborted."
    exit 1
fi

# `pg_restore --clean` cannot drop the partitions of `analyses`, nor tables the
# dump does not know about. So the schema is emptied and the dump loaded, in one
# transaction - a failure rolls back completely. The dump is turned into SQL
# first, so that a damaged file is noticed before anything is dropped.
SQL=$(mktemp)
trap 'rm -f "$SQL"' EXIT
echo "DROP SCHEMA public CASCADE; CREATE SCHEMA public;" > "$SQL"
pg_restore --no-owner --no-privileges -f - "$DUMP_FILE" >> "$SQL"
PGPASSWORD="$DBPASSWORD" psql -h "$DBHOST" -U "$DBUSER" -d "$DBNAME" \
    --single-transaction --set ON_ERROR_STOP=1 --quiet -f "$SQL" > /dev/null

echo "Restore complete."
