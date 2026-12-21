# =============================================================================
# Copyright (c) 2026 ZombieTech LLC. All rights reserved.
#
# SPDX-License-Identifier: PolyForm-Strict-1.0.0
# See LICENSE in the project root for the full terms.
#
# Licensing inquiries: license@zombietech.biz
# =============================================================================
# ai: claude-sonnet-5-5 | 2026-12-20
"""Consistent online backup of the SQLite database. Runs INSIDE the app container.

Invoked by scripts/backup.sh as `docker exec -i costcoprices python - < backup_db.py`.
Uses SQLite's backup API, which is safe while the app is writing (copying the .db file
directly is not). The last line printed is the path of the new, integrity-checked backup.
"""
import sqlite3
import sys
from contextlib import closing
from datetime import UTC, datetime
from pathlib import Path

DB_PATH = Path("/data/costco_prices.db")
BACKUP_DIR = Path("/data/backups")


def main() -> int:
    BACKUP_DIR.mkdir(exist_ok=True)
    stamp = datetime.now(UTC).strftime("%Y%m%dT%H%M%SZ")
    target = BACKUP_DIR / f"costco_prices-{stamp}.db"

    with closing(sqlite3.connect(f"file:{DB_PATH}?mode=ro", uri=True)) as source, closing(
        sqlite3.connect(target)
    ) as destination:
        source.backup(destination)
        result = str(destination.execute("PRAGMA integrity_check").fetchone()[0])

    if result != "ok":
        target.unlink()
        print(f"integrity_check failed on the backup: {result}", file=sys.stderr)
        return 1
    print(target)
    return 0


if __name__ == "__main__":
    sys.exit(main())
