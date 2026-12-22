#!/usr/bin/env bash
# ai: claude-sonnet-5-5 | 2026-12-22
# Runs ON THE SERVER (cron). Dumps the Neon Postgres database to a compressed file on the
# host, checks the dump can be read back, and deletes dumps older than KEEP_DAYS.
#
# pg_dump must be at least as new as the server (Neon runs 18; Ubuntu 24.04 ships 16), so it
# runs from a pinned postgres:18 image instead of a host install. Connection details are read
# from the app's .env and passed to the container by variable NAME, so the password never
# appears on a command line or in `ps`. The DIRECT host is used: PgBouncer's transaction
# pooling is not safe for pg_dump.
#
# usage: backup.sh
# env:   ENV_FILE (default <repo>/.env)   BACKUP_DIR (default ~/backups/costcoprices)
#        KEEP_DAYS (default 14)
set -euo pipefail
umask 077

# Pinned by digest (INFRASTRUCTURE_STANDARDS: image provenance). Bump deliberately.
PG_IMAGE="postgres:18@sha256:5bf055c7e002b432aea71501b03b09c53097f68e4456a87529efb48637fae579"

script_dir="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
env_file="${ENV_FILE:-$script_dir/../.env}"
backup_dir="${BACKUP_DIR:-$HOME/backups/costcoprices}"
keep_days="${KEEP_DAYS:-14}"

[ -r "$env_file" ] || { echo "ERROR: cannot read $env_file" >&2; exit 1; }

# Read one KEY from the env file without sourcing it (values are not shell-parsed).
env_value() { grep -E "^$1=" "$env_file" | tail -n 1 | cut -d= -f2-; }

PGHOST="$(env_value POSTGRES_HOST | sed -E 's/-pooler(\.)/\1/')"
PGPORT="$(env_value POSTGRES_PORT)"; PGPORT="${PGPORT:-5432}"
PGDATABASE="$(env_value POSTGRES_DB)"
PGUSER="$(env_value POSTGRES_USER)"
PGPASSWORD="$(env_value POSTGRES_PASSWORD)"
PGSSLMODE="$(env_value POSTGRES_SSLMODE)"; PGSSLMODE="${PGSSLMODE:-require}"
for name in PGHOST PGDATABASE PGUSER PGPASSWORD; do
  [ -n "${!name}" ] || { echo "ERROR: POSTGRES_* values missing in $env_file ($name)" >&2; exit 1; }
done
export PGHOST PGPORT PGDATABASE PGUSER PGPASSWORD PGSSLMODE

mkdir -p "$backup_dir"
file="costco_prices-$(date -u +%Y%m%dT%H%M%SZ).dump"
tmp="$backup_dir/.$file.partial"
trap 'rm -f "$tmp"' EXIT

# --user keeps the file owned by the invoking user instead of root.
docker run --rm --user "$(id -u):$(id -g)" \
  -e PGHOST -e PGPORT -e PGDATABASE -e PGUSER -e PGPASSWORD -e PGSSLMODE \
  -v "$backup_dir":/out "$PG_IMAGE" \
  pg_dump --format=custom --no-owner --no-privileges --file="/out/.$file.partial"

# A dump that cannot be listed is not a backup. --list reads the archive's table of contents.
docker run --rm -i "$PG_IMAGE" pg_restore --list < "$tmp" > /dev/null \
  || { echo "ERROR: dump failed verification, discarding it" >&2; exit 1; }

# pg_dump ran inside a container, which does not inherit this script's umask, so restrict the
# finished file (and the directory, in case it pre-existed with looser permissions) explicitly.
chmod 600 "$tmp"
chmod 700 "$backup_dir"
mv "$tmp" "$backup_dir/$file"
find "$backup_dir" -name 'costco_prices-*.dump' -mtime +"$keep_days" -delete

echo "backup ok: $backup_dir/$file"
