#!/usr/bin/env bash
# ai: claude-sonnet-5-5 | 2026-12-20
# Runs ON THE SERVER (cron). Takes a consistent SQLite backup from the running
# container, copies it to the host, and deletes host backups older than KEEP_DAYS.
#
# usage: backup.sh [container_name]        (default: costcoprices)
# env:   BACKUP_DIR (default ~/backups/costcoprices)   KEEP_DAYS (default 14)
set -euo pipefail
umask 077

container="${1:-costcoprices}"
backup_dir="${BACKUP_DIR:-$HOME/backups/costcoprices}"
keep_days="${KEEP_DAYS:-14}"
script_dir="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"

mkdir -p "$backup_dir"
in_container="$(docker exec -i "$container" python - < "$script_dir/backup_db.py" | tail -n 1)"
[ -n "$in_container" ] || { echo "ERROR: backup produced no output" >&2; exit 1; }

docker cp "$container:$in_container" "$backup_dir/"
docker exec "$container" rm -f "$in_container"
find "$backup_dir" -name 'costco_prices-*.db' -mtime +"$keep_days" -delete

echo "backup ok: $backup_dir/$(basename "$in_container")"
