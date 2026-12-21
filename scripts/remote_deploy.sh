#!/usr/bin/env bash
# ai: claude-sonnet-5-5 | 2026-12-20
# Runs ON THE SERVER. deploy.ps1 pipes this file to `ssh <server> bash -s -- <args>`;
# it can also be run directly for testing.
#
# usage: remote_deploy.sh <app_dir> <branch> <expected_version> <allow_same_version: 0|1>
#
# Exit codes: 0 deployed and verified | 1 deploy failed verification | 2 server not
# set up (missing dir or .env) | 3 refused: this version is already running.
set -euo pipefail

if [ "$#" -ne 4 ]; then
    echo "usage: $0 <app_dir> <branch> <expected_version> <allow_same_version 0|1>" >&2
    exit 64
fi
app_dir="${1/#\~/$HOME}"
branch="$2"
expected_version="$3"
allow_same="$4"
# HEALTH_URL is only overridden when testing this script on a machine where 8765 is taken.
health_url="${HEALTH_URL:-http://127.0.0.1:8765/api/health}"

# Prints the version the running container reports, or nothing if it isn't answering
# (first deploy, container down, or a build from before /api/health reported a version).
running_version() {
    curl -fsS -m 5 "$health_url" 2>/dev/null \
        | python3 -c "import json,sys; print(json.load(sys.stdin).get('version',''))" 2>/dev/null \
        || true
}

[ -d "$app_dir/.git" ] || { echo "ERROR: $app_dir is not a git checkout. See docs/SERVER_RUNBOOK.md." >&2; exit 2; }
cd "$app_dir"
[ -f .env ] || { echo "ERROR: $app_dir/.env is missing (needs ANTHROPIC_API_KEY and APP_ACCESS_TOKEN)." >&2; exit 2; }

previous_sha="$(git rev-parse --short HEAD)"
previous_version="$(running_version)"
echo "[remote] before: commit $previous_sha, running version '${previous_version:-none}'"

# The version is the only cheap, visible proof a new build took effect, so refuse to
# redeploy the same one unless explicitly allowed (COMMON_CODING_STANDARDS: bump first).
if [ -n "$previous_version" ] && [ "$previous_version" = "$expected_version" ] && [ "$allow_same" != "1" ]; then
    echo "ERROR: version $expected_version is already running. Bump the version in backend/pyproject.toml," >&2
    echo "       commit and push, or pass -AllowSameVersion to redeploy it anyway." >&2
    exit 3
fi

git fetch --quiet origin
git checkout --quiet "$branch"
git merge --ff-only --quiet "origin/$branch"
echo "[remote] now at commit $(git rev-parse --short HEAD) on $branch"

docker compose up -d --build

echo "[remote] waiting for version $expected_version to answer on $health_url ..."
for _ in $(seq 1 45); do
    if [ "$(running_version)" = "$expected_version" ]; then
        docker image prune -f >/dev/null
        echo "[remote] OK: version $expected_version is live (commit $(git rev-parse --short HEAD))."
        exit 0
    fi
    sleep 2
done

echo "ERROR: version $expected_version did not come up within 90s. Recent logs:" >&2
docker compose logs --tail 40 >&2 || true
echo "To roll back:  cd $app_dir && git checkout $previous_sha && docker compose up -d --build" >&2
exit 1
